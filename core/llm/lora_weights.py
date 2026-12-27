"""Validate complete low-rank pairs before touching a CLIP patcher or PEFT model."""

import json
import math
import re
from dataclasses import dataclass

import torch
from safetensors.torch import load_file

_SUFFIX = re.compile(r"(.+)\.(?:(lora_A|lora_B|lora_down|lora_up)\.weight|(alpha))\Z")


@dataclass(frozen=True)
class Pair:
    down: torch.Tensor
    up: torch.Tensor
    alpha: float

    @property
    def shape(self):
        return self.up.shape[0], self.down.shape[1]

    @property
    def rank(self):
        return self.down.shape[0]


def _config(path):
    if path is None:
        return None
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("PEFT adapter_config.json is too large.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or data.get("peft_type") != "LORA"
        or data.get("bias", "none") != "none"
        or any(
            data.get(k)
            for k in (
                "use_dora",
                "lora_bias",
                "modules_to_save",
                "fan_in_fan_out",
                "target_parameters",
                "layer_replication",
                "alora_invocation_tokens",
                "trainable_token_indices",
                "use_qalora",
                "use_bdlora",
            )
        )
    ):
        raise ValueError("This PEFT configuration requires more than linear LoRA weights.")
    if not data.get("target_modules") or not isinstance(data["target_modules"], (str, list)):
        raise ValueError("Missing PEFT target_modules.")
    return data


def _parameter(config, pattern_key, default_key, name):
    from peft.utils.other import get_pattern_key

    pattern = config.get(pattern_key) or {}
    return pattern.get(get_pattern_key(pattern, name), config.get(default_key))


def _pairs(adapter):
    config = _config(adapter.config)
    groups = {}
    for key, tensor in load_file(str(adapter.weights), device="cpu").items():
        match = _SUFFIX.fullmatch(key)
        if not match:
            raise ValueError(f"Unsupported LoRA tensor {key}. No partial adapters are applied.")
        name, matrix, _ = match.groups()
        name = name.removeprefix("base_model.model.")
        part = {"lora_down": "lora_A", "lora_up": "lora_B"}.get(matrix, matrix or "alpha")
        group = groups.setdefault(name, {})
        if part in group:
            raise ValueError(f"Duplicate LoRA tensor for {name}.")
        group[part] = tensor
    adapter.check()
    if not groups:
        raise ValueError("The adapter has no LoRA weights.")
    pairs = {}
    for name, group in groups.items():
        a, b = group.get("lora_A"), group.get("lora_B")
        if (
            a is None
            or b is None
            or a.ndim != 2
            or b.ndim != 2
            or a.shape[0] != b.shape[1]
            or min(*a.shape, *b.shape) < 1
            or not a.is_floating_point()
            or not b.is_floating_point()
        ):
            raise ValueError(f"Invalid or incomplete LoRA pair for {name}.")
        rank = a.shape[0]
        if config is not None:
            targets = config["target_modules"]
            if targets != "all-linear" and not (
                re.fullmatch(targets, name)
                if isinstance(targets, str)
                else any(name == target or name.endswith("." + target) for target in targets)
            ):
                raise ValueError(f"Undeclared PEFT target {name}.")
            if _parameter(config, "rank_pattern", "r", name) != rank or "alpha" in group:
                raise ValueError(f"PEFT rank or alpha conflict for {name}.")
            alpha = _parameter(config, "alpha_pattern", "lora_alpha", name)
        else:
            alpha = group["alpha"].item() if "alpha" in group else rank
        if type(alpha) not in (float, int) or not math.isfinite(alpha):
            raise ValueError(f"Invalid LoRA alpha for {name}.")
        # Express rank-stabilized scaling in the same alpha/rank units for both backends.
        if config and config.get("use_rslora"):
            alpha *= math.sqrt(rank)
        pairs[name] = Pair(a, b, alpha)
    if config and isinstance(config["target_modules"], list):
        for target in config["target_modules"]:
            if not any(key == target or key.endswith("." + target) for key in pairs):
                raise ValueError(f"Missing PEFT target {target}.")
    return pairs


def _hf_name(name, modules):
    if name.startswith("text_encoders.transformer."):
        tail = name.removeprefix("text_encoders.transformer.")
        if tail.startswith("model."):
            language = "model.language_model." + tail.removeprefix("model.")
            return language if language in modules else tail
        return "model." + tail
    return name


def _clip_key(name, mapping):
    if name in mapping:
        return mapping[name]
    if name.startswith("model.language_model."):
        name = "model." + name.removeprefix("model.language_model.")
    elif name.startswith("model.visual."):
        name = name.removeprefix("model.")
    return mapping.get("text_encoders.transformer." + name)


def _plan(adapter, resolve, shapes):
    pairs = _pairs(adapter)
    matched = {}
    errors = []
    for name, pair in pairs.items():
        target = resolve(name)
        if target in matched or shapes.get(target) != pair.shape:
            errors.append(name)
        else:
            matched[target] = pair
    if errors:
        raise ValueError(
            f"Incompatible LoRA {adapter.weights.name}: {len(matched)} of {len(pairs)} targets match. "
            f"Check the model and tensor dimensions ({errors[0]}). No partial application."
        )
    return matched


def patch_clip(clip, adapters):
    import comfy.lora

    model = clip.cond_stage_model
    mapping = comfy.lora.model_lora_keys_clip(model, {})
    shapes = {key: tuple(value.shape) for key, value in model.state_dict().items()}
    plans = [_plan(item, lambda name: _clip_key(name, mapping), shapes) for item in adapters]
    patched = clip.clone()
    for item, plan in zip(adapters, plans):
        weights = {}
        for key, pair in plan.items():
            weights[key + ".lora_A.weight"] = pair.down
            weights[key + ".lora_B.weight"] = pair.up
            weights[key + ".alpha"] = torch.tensor(pair.alpha)
        patches = comfy.lora.load_lora(weights, {key: key for key in plan})
        if set(patches) != set(plan) or set(patched.add_patches(patches, item.strength)) != set(plan):
            raise ValueError("ComfyUI could not apply the complete encoder LoRA.")
    return patched


def attach_peft(model, adapters):
    """Wrap one newly loaded model before compilation/cache publication. Never merge."""
    from peft import LoraConfig, get_peft_model

    # Packed quantized weights can have different physical dimensions.
    shapes = {
        key: (module.out_features, module.in_features)
        for key, module in model.named_modules()
        if hasattr(module, "in_features") and hasattr(module, "out_features")
    }
    plans = [_plan(item, lambda name: _hf_name(name, shapes), shapes) for item in adapters]
    wrapped = None
    names = []
    try:
        for index, (item, plan) in enumerate(zip(adapters, plans)):
            name = f"smartlm_{index}"
            names.append(name)
            first = next(iter(plan.values()))
            config = LoraConfig(
                inference_mode=True,
                init_lora_weights=False,
                r=first.rank,
                lora_alpha=first.alpha,
                target_modules="(?:" + "|".join(map(re.escape, plan)) + ")",
                rank_pattern={re.escape(k): p.rank for k, p in plan.items() if p.rank != first.rank},
                alpha_pattern={re.escape(k): p.alpha for k, p in plan.items() if p.alpha != first.alpha},
            )
            if wrapped is None:
                wrapped = get_peft_model(model, config, adapter_name=name, autocast_adapter_dtype=False)
            else:
                wrapped.add_adapter(name, config, autocast_adapter_dtype=False)
            with torch.no_grad():
                for key, pair in plan.items():
                    layer = model.get_submodule(key)
                    for param, source in ((layer.lora_A[name].weight, pair.down), (layer.lora_B[name].weight, pair.up)):
                        if param.is_meta or param.shape != source.shape:
                            raise ValueError(f"PEFT could not allocate LoRA target {key}.")
                        param.copy_(source)
                    layer.set_scale(name, item.strength)
        wrapped.base_model.set_adapter(names, inference_mode=True)
        return wrapped.eval()
    except BaseException:
        if wrapped is not None:
            wrapped.base_model.unload()
        raise
