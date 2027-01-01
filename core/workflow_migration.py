"""Explicit, stateless conversion of serialized ComfyUI documents.

No graph loading, file access or execution. Only inspect node contracts, never
search and replace in arbitrary strings (including prompts and KJ variable names).
"""

import json
import math
from copy import deepcopy

from .migration_catalog import (
    DIRECT, LEGACY, REMOVED, RVAGED_MARKERS, RVAGED_ROLES, RVAGED_SUPPORT, RVAGED_SWITCHES, SOCKETS,
)
from .migration_context import migrate_contexts
from .migration_links import Unresolved
from .migration_loader import migrate_loaders
from .migration_media import DIRECT_MEDIA, MEDIA_ROLES, migrate_media_loaders, migrate_media_prompt

SOURCE_SUFFIXES = (
    " [Eclipse]", " [Eclipse Nova]", " [Eclipse Advanced]", " [SML2]", " [SmartLLM Nova]",
    " [Smart Model Loader]", " [SmartLLM]", " [RvTools]", " // RvTools",
)
KARGIM = "Eclipse KSampler (Kargim) [Eclipse]"
KJ = {"SetNode", "GetNode"}
NATIVE = {
    "MarkdownNote", "PreviewAny", "PrimitiveFloat", "PrimitiveBoolean", "PrimitiveInt",
    "PrimitiveString", "CLIPTextEncode", "TextEncodeQwenImage21",
}
# Earlier packs used different suffixes. Only these additional spellings
# were checked against the corresponding saved contracts.
EARLIER = {
    **{f"{name} [Eclipse]": f"{name} [RvTools]" for name in (
        "Any Dual-Switch", "Any Multi-Switch", "Any Multi-Switch Lazy", "Any Multi-Switch Mixed",
        "Fast Mode Toggle", "Fast Mode Toggle Native", "Fast Mode Switcher", "Mode Relay",
        "Mute / Bypass Repeater", "Mode Bridge Set", "Mode Bridge Get", "Stop", "IF A Else B",
        "Any Passer", "Any Passer Purge", "SEGS Passer", "Image Passer", "VAE Passer", "Int Passer", "Model Passer",
        "Basic Pipe Passer", "Latent Passer", "Clip Passer", "Pipe Passer", "Conditioning Passer",
        "Mask Passer", "Audio Passer",
        "String Passer", "Add Filename Prefix", "String Multiline",
        "Generation Data", "Generation Data (Gated)", "Pipe IO Sampler Settings", "Get Last Image",
        "Join", "To Batch", "To List", "Show Any", "Show Any Stop", "Merge Strings", "Resolution Scale",
        "SEGS Preview Simple", "Loop Calculator Audio",
        "Seed", "None", "Conditioning Zero Out",
    )},
    **{f"{name} [Eclipse Nova]": f"{name} [RvTools]" for name in (
        "Video Run Gate", "IO Lyric Captions", "Video Timeline Select", "Preview Video", "Video Run Info",
        "Load Audio", "Loop End", "Save Video Data", "Decode and Append Timeline",
        "Transcribe Audio", "Scene Detector", "Scene Analysis Plan", "Scene Frame Sampler",
        "Scene Description Collector", "Upscale Video", "Loop Start", "Video Run Storage", "Load Video Run",
        "Video Part Seed", "Loop Control", "Video Loop Start", "Part Prompt Editor", "Video Timeline I/O",
        "Video Timeline Native Conditioning", "Video Timeline WAN Step", "Frame Timeline Loop Gate",
        "Trim Frame Timeline", "Apply Video Timeline Transitions", "Append Video Clip", "Video Guided Conditioning",
        "Video Guided Decode", "Video AIO Preprocessor", "Image Timeline Video", "IO Image Timeline",
        "System Audio Recorder", "Apply Reviewed Lyric Captions", "BiRefNet Background Removal", "Load Scene Analysis",
    )},
    "SetNode [Eclipse]": "SetNode",
    "GetNode [Eclipse]": "GetNode",
    "Split YuE2 [SmartLLM]": "Split YuE2 [RvTools]",
    "Split MiniMax Music 3 [SmartLLM]": "Split MiniMax Music 3 [RvTools]",
    "Text Encode MiniMax Music 3 [Smart Model Loader]": "Text Encode MiniMax Music 3 [RvTools]",
    "Qwen Image 2.1 Scheduler [Smart Model Loader]": "Qwen Image 2.1 Scheduler [RvTools]",
}
CURRENT = set(DIRECT.values()) | MEDIA_ROLES | {
    "Character Studio Inputs [RvTools]",
    "Character Studio (Pipe) [RvTools]",
    "Character Studio Outputs [RvTools]",
    "Video Timeline Creator Inputs [RvTools]",
    "Video Timeline Creator (Pipe) [RvTools]",
    "Video Timeline Creator Outputs [RvTools]",
    "Video Timeline Studio Inputs [RvTools]",
    "Video Timeline Studio (Pipe) [RvTools]",
    "Video Timeline Studio Outputs [RvTools]",
    "Workflow Migrator [RvTools]",
}
PROPERTIES = {
    "eclipseSyncChain": "rvtoolsSyncChain",
    "smartModelLoaderV2": "rvtoolsModels",
    "SmartLLMNova.panel": "RvTools.LM.panel",
    **{f"eclipse{name}V2": f"rvtools{name}" for name in (
        "Fx", "Operation", "Resize", "Resolution", "Sampler", "SmartFolder", "LyricCaptions",
    )},
    **{f"eclipse{name}": f"rvtools{name}" for name in (
        "ImageAdjustments", "ImageLoader", "ImageReview",
        "MediaTool", "Multiline", "PromptFiles", "PromptForge", "PromptStyler", "ReviewPreview",
        "SaveImages", "Seed", "SmartPrompt", "WildcardList", "LoadAudio", "MiniMaxH3", "SaveVideo",
        "Video", "VideoPanel", "VideoPreviewResult", "AudioTrim", "AudioSource", "ImageTimeline",
        "PromptReview", "PartPrompts", "ComparerImages", "SelectorSnapshot",
    )},
}
SCENE_WIDGETS = (
    "sampling", "samples_per_scene", "every_nth", "max_frames", "overlap", "sample_fps",
    "max_windows", "memory_mb", "cuts_per_second", "preserve_source_boundaries", "save_run",
)
OPERATIONS = {
    "Add Folder": ("add_folder", ("folder_name",)),
    "Add Filename Prefix": ("filename", ("file_name_prefix", "add_date_time", "date_time_format")),
    "Keep Calculator": ("keep_loop", ("total_frames", "context_length", "overlap_frames", "image_loop_count")),
    "Loop Calculator": ("video_loop", ("total_frames", "context_length", "overlap_frames")),
    "String from List": ("string_from_list", ("index",)),
    "String Multiline": ("", ("string",)),
    "Resolution Scale": ("resolution_scale", ("factor", "divisible_by")),
    "Loop Calculator Audio": ("audio_loop", ("duration", "fps", "context_length", "overlap_frames")),
}
PASS_INPUTS = {
    "Any": ("value", "*"), "Audio": ("audio", "AUDIO"), "Basic Pipe": ("pipe", "BASIC_PIPE"),
    "Clip": ("clip", "CLIP"), "Conditioning": ("conditioning", "CONDITIONING"),
    "ControlNet": ("control_net", "CONTROL_NET"), "Detailer Pipe": ("pipe", "DETAILER_PIPE"),
    "Float": ("flt", "FLOAT"), "Integer": ("int1", "INT"), "Latent": ("latent", "LATENT"),
    "Mask": ("mask", "MASK"), "Model": ("model", "MODEL"), "Pipe": ("pipe", "pipe"),
    "String": ("string", "STRING"), "Vae": ("vae", "VAE"),
}


class Review(Unresolved):
    """Leave this node intact. A user must decide how to translate it."""


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


def _number(text):
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("Invalid JSON number.")
    return number


def _parse(text):
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_number, parse_float=_number)


def _encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _require(condition):
    if not condition:
        raise ValueError("Expected a ComfyUI workflow or API prompt with valid nodes and links.")


def _rename(mapping, old, new):
    if old not in mapping or old == new:
        return
    if new in mapping and mapping[new] != mapping[old]:
        raise Review(f"Conflicting values for {old} and {new}.")
    mapping[new] = mapping.pop(old)


def _configuration(value):
    if isinstance(value, str):
        try:
            value = _parse(value)
        except (ValueError, RecursionError):
            return None
    return value if isinstance(value, dict) else None


class SavedNode:
    """Edit a detached node, committing it only when the whole adapter succeeds."""

    def __init__(self, data, api):
        self.data = deepcopy(data)
        self.api = api
        self.key = "class_type" if api else "type"
        self.source = data[self.key]
        self.inputs = self.data.get("inputs", {} if api else [])
        self.outputs = self.data.get("outputs", [])
        self.values = self.inputs if api else self.data.get("widgets_values", [])
        self.named = {} if api else self.data.get("widgets_values_named", {})
        self.original_ports = [] if api else list(self.inputs)
        self.output_changes = {}
        self.pipe_links = set()
        self.note = ""
        _require(isinstance(self.values, (dict, list)) and isinstance(self.named, dict))

    @property
    def names(self):
        return set(self.inputs) if self.api else {p.get("name") for p in self.inputs}

    def linked(self, key):
        if self.api:
            return isinstance(self.inputs.get(key), list)
        return any(p.get("name") == key and p.get("link") is not None for p in self.inputs)

    def rename_port(self, old, new):
        if old == new or old not in self.names:
            return
        if new in self.names:
            raise Review(f"Both {old} and {new} are present.")
        if self.api:
            _rename(self.inputs, old, new)
        else:
            for port in self.inputs:
                if port.get("name") == old:
                    port["name"] = new
                    if isinstance(port.get("widget"), dict) and port["widget"].get("name") == old:
                        port["widget"]["name"] = new

    def reorder(self, names):
        if self.api:
            return
        order = {k: i for i, k in enumerate(names)}
        indexed = sorted(enumerate(self.inputs), key=lambda x: order.get(x[1].get("name"), len(order)))
        self.inputs[:] = [port for _, port in indexed]

    @property
    def slot_changes(self):
        # Track each saved port through reordering and removal of unused controls.
        current = {id(port): i for i, port in enumerate(self.inputs)}
        return {i: current[id(port)] for i, port in enumerate(self.original_ports)
                if id(port) in current and i != current[id(port)]}

    def trim_outputs(self, count):
        if self.api:
            return
        if any(port.get("links") for port in self.outputs[count:]):
            raise Review("A connected output has been retired. Check its downstream links.")
        del self.outputs[count:]

    def read(self, fields):
        if isinstance(self.values, list):
            if len(self.values) > len(fields):
                raise Review("Unexpected number of stored widgets.")
            result = dict(zip(fields, self.values))
        else:
            result = {k: self.values[k] for k in fields if k in self.values}
        for key in fields:
            if key in self.named:
                if key in result and self.named[key] != result[key]:
                    raise Review("Named and positional widget values disagree.")
                result[key] = self.named[key]
        return result

    def replace(self, fields, new):
        if isinstance(self.values, list):
            self.data["widgets_values"] = list(new.values())
        for mapping in (self.values, self.named):
            if isinstance(mapping, dict) and (mapping or mapping is self.values):
                for key in fields:
                    mapping.pop(key, None)
                mapping.update(new)

    def legacy_pipe(self):
        if self.api:
            return
        for port in self.inputs + self.outputs:
            if port.get("type") == "pipe":
                port["type"] = "PIPE"
                self.pipe_links.add(port.get("link"))
                self.pipe_links.update(port.get("links") or [])

    def finish(self, target):
        self.data[self.key] = target
        if self.api:
            return
        props = self.data.get("properties", {})
        _require(isinstance(props, dict))
        for old, new in PROPERTIES.items():
            _rename(props, old, new)
        # A workflow updated across several packs can carry several old palettes.
        # Prefer the source pack's colors and leave unrelated custom colors alone.
        prefix = {"Eclipse Advanced": "eclipseAdvanced", "SmartLLM Nova": "smartllmNova"}.get(
            self.source.rpartition("[")[-1].rstrip("]"), "eclipseNova"
        )
        for field in ("DesignTitle", "DesignBackground", "DesignRestore"):
            for key in (prefix + field, "eclipseNova" + field):
                if key in props and "rvtools" + field not in props:
                    _rename(props, key, "rvtools" + field)
        if props.get("Node name for S&R") == self.source:
            props["Node name for S&R"] = target
        if target in NATIVE:
            for key in ("cnr_id", "aux_id", "ver"):
                props.pop(key, None)
        elif target in KJ or "cnr_id" in props or "aux_id" in props:
            props.pop("cnr_id", None)
            props.pop("ver", None)
            props["aux_id"] = "kijai/ComfyUI-KJNodes" if target in KJ else "r-vage/ComfyUI-RvTools"


def _scene(node):
    if node.api:
        if node.linked("storage"):
            node.rename_port("storage", "run_storage")
        node.inputs.setdefault("storage", "disk")
        node.inputs.setdefault("image_assignment", "Per source clip")
        return
    if "storage" in node.names:
        if any(p.get("type") not in {"ECLIPSE_VIDEO_STORAGE", "RVTOOLS_VIDEO_STORAGE"}
               for p in node.inputs if p.get("name") == "storage"):
            raise Review("Check the storage socket and local frame cache.")
        node.rename_port("storage", "run_storage")
        node.reorder(("scene_plan", *SCENE_WIDGETS, "images", "run_storage", "settings"))
    if not node.values and not node.named:
        return
    old = node.read(SCENE_WIDGETS)
    if len(old) == 5 and node.source.endswith(" [Eclipse Nova]"):
        old.update(sample_fps=4.0, max_windows=0, memory_mb=0, cuts_per_second=-1,
                   preserve_source_boundaries=True, save_run=False)
    if isinstance(node.values, list) and len(old) != len(SCENE_WIDGETS):
        raise Review("Incomplete Scene Analysis Plan widgets.")
    fields = (*SCENE_WIDGETS[:5], "storage", *SCENE_WIDGETS[5:], "image_assignment")
    old.update(storage="disk", image_assignment="Per source clip")
    node.replace(SCENE_WIDGETS, {k: old[k] for k in fields if k in old})


def _loader_settings(node):
    # Only the versioned panel has stable field names across generations.
    # An empty widget list lets ComfyUI initialize its own current defaults.
    named = node.named.get("configuration")
    config = _configuration(named)
    if config is None and (isinstance(node.values, dict) or len(node.values) == 1):
        config = _configuration(node.read(("configuration",)).get("configuration"))
    if (not config or config.get("version") != 1 or config.get("kind") != "loader"
            or not isinstance(config.get("parameters"), dict)):
        if node.api:
            raise Review("Supply the current loader configuration in the API prompt.")
        node.data["widgets_values"] = []
        node.data["widgets_values_named"] = {}
        node.note = "Unrecognized widget layout. Check the new panel defaults, model and task."
        return
    if config["parameters"].get("image_handling") in ("legacy", ""):
        config["parameters"]["image_handling"] = "individual_images"
    original = named or (node.values[0] if isinstance(node.values, list) else node.values.get("configuration"))
    raw = original if isinstance(original, str) and _configuration(original) == config else _encode(config)
    if node.api:
        node.inputs["configuration"] = raw
    else:
        node.data["widgets_values"] = [raw]
        if node.named:
            node.data["widgets_values_named"] = {"configuration": raw}


def _loader(node):
    if (node.names - {"configuration", "pipe_opt"} or len(node.outputs) > 1 or node.linked("configuration")
            or any(_socket(p.get("type")) != "RVTOOLS_LM_SETTINGS" for p in node.inputs
                   if not node.api and p.get("link") is not None)
            or any(_socket(p.get("type")) != "RVTOOLS_LM_RESULT" for p in node.outputs if p.get("links"))):
        raise Review("Connect the old direct inputs through Smart LM Prompt Pipe and read results with Smart LM Output.")
    _loader_settings(node)


def _purge_passer(node):
    data = node.names - {"Purge_VRAM"}
    if len(data) != 1 or len(node.outputs) > 1:
        raise Review("Check the original passthrough sockets.")
    key = next(iter(data))
    enabled = node.read(("Purge_VRAM",)).get("Purge_VRAM")
    if type(enabled) is not bool and not node.linked("Purge_VRAM"):
        raise Review("Check the memory purge control.")
    node.rename_port(key, "input")
    if not node.api:
        node.reorder(("input", "Purge_VRAM"))
        for port in node.inputs:
            if port["name"] == "Purge_VRAM":
                port["widget"] = {"name": "Purge_VRAM"}
        if node.outputs:
            node.outputs[0]["name"] = "output"
    return "Any Passer Purge [RvTools]"


def _operation(node, role):
    kind, fields = OPERATIONS[role]
    if node.api and "configuration" in node.inputs:
        return False
    variables = node.inputs.get("input_variables") is not None if node.api else node.linked("input_variables")
    if variables or any(node.linked(k) for k in fields):
        raise Review("Check connected controls before moving values into the configuration panel.")
    values = node.read(fields)
    if set(values) != set(fields):
        raise Review("Incomplete legacy widget signature.")
    if role == "Add Filename Prefix":
        if node.api:
            node.inputs.pop("input_variables", None)
        else:
            node.inputs[:] = [p for p in node.inputs if p.get("name") != "input_variables"]
        node.rename_port("path", "path_opt")
    for key, value in values.items():
        numeric = {"factor", "duration", "fps"}
        integer = {"index", "total_frames", "context_length", "overlap_frames", "image_loop_count", "divisible_by"}
        expected = (int, float) if key in numeric else (int,) if key in integer else (str,)
        if type(value) not in expected:
            raise Review("Unexpected legacy widget type.")
    if kind:
        config = {"version": 1, "kind": kind, "parameters": values}
    else:
        config = {"version": 1, "text": values["string"], "as_list": False, "filter": False,
                  "preview": False, "stop": False}
    node.replace(fields, {"configuration": _encode(config)})
    return True


def _purge(node, fields):
    old = (*fields, "Purge_VRAM")
    values = node.read(old)
    purge = values.pop("Purge_VRAM", None)
    if node.linked("Purge_VRAM") or type(purge) is not bool:
        raise Review("The replacement has no purge control. Check Purge_VRAM first.")
    if purge:
        node.note = "The new node has no VRAM purge. Review memory use."
    if not node.api:
        node.inputs[:] = [p for p in node.inputs if p.get("name") != "Purge_VRAM"]
    node.replace(old, values)


def _switch_controls(node):
    if not node.api:
        for port in node.inputs:
            if port["name"] == "Input":
                port["widget"] = {"name": "Input"}
        node.reorder(("Input", "input1", "input2"))


def _switch_or_passer(node, role, target):
    dual = target == "Any Dual-Switch [RvTools]"
    multi = target == "Any Multi-Switch [RvTools]"
    if dual or multi:
        prefix = {"Audio Switch": "audio", "Pipe Switch": "pipe"}.get(role, "input")
        allowed = {f"{prefix}{i}" for i in range(1, 6 if multi else 3)}
        if node.names - allowed - {"Input", "Purge_VRAM"}:
            raise Review("Unexpected legacy switch inputs.")
        if not node.api and not node.names.intersection(allowed):
            raise Review("Missing numbered switch inputs.")
    else:
        name, kind = PASS_INPUTS[role.removeprefix("Pass ").removesuffix(" v2")]
        if node.names - {"Purge_VRAM"} != {name}:
            raise Review("Unexpected legacy passer inputs.")
        if not node.api and kind != "*" and any(
            p.get("type") not in (None, kind, "*") for p in node.inputs if p.get("name") == name
        ):
            raise Review(f"Expected a {kind} input.")
    if role.endswith(" v2") or role.startswith(("WAN ", "WAN_")):
        _purge(node, ("Input",) if dual else ())
    if role in ("Pass Pipe", "Pipe Switch"):
        node.legacy_pipe()
    if multi:
        for i in range(1, 6):
            node.rename_port(f"input{i}", f"any_{i}")
        node.replace((), {"inputcount": 5})
    elif dual:
        for i in (1, 2):
            for name in ("audio", "pipe"):
                node.rename_port(f"{name}{i}", f"input{i}")
        _switch_controls(node)
    else:
        for old in ("value", "int1", "flt", "string"):
            node.rename_port(old, "input")
    if not node.api and node.outputs:
        name = "*" if multi or dual else next((p["name"] for p in node.inputs if "name" in p), None)
        if name:
            node.outputs[0]["name"] = "output" if name == "input" else name


def _historical(node):
    source = node.source
    role = source.removesuffix(" [RvTools]")
    target = LEGACY[source]
    if role in ("Image Switch v2", "String Switch v2"):
        target = "Any Dual-Switch [RvTools]"
    if role == "Pass WAN_Model" and not node.api and node.names == {"model"} and not node.values:
        if len(node.outputs) == 1 and node.inputs[0].get("type") == node.outputs[0].get("type") == "WANVIDEOMODEL":
            return "WAN Model Passer [RvTools]"
    if source in CURRENT:
        # These 12 IDs also exist in the current pack. Require a legacy signature.
        if role == "Any Multi-Switch":
            if not node.names.intersection(f"input{i}" for i in range(1, 6)):
                return None
            if (node.values and not node.api) or "inputcount" in node.names:
                raise Review("Mixed switch signatures.")
        elif role == "Pipe 12CH Any":
            if node.api or not any(p.get("type") == "pipe" for p in node.inputs + node.outputs):
                return None
            node.legacy_pipe()
            return source
        elif role == "IF A Else B":
            if node.api or node.values or node.named or "boolean" not in node.names:
                return None
            if not node.linked("boolean"):
                raise Review("Choose the IF condition for this legacy node.")
            next(p for p in node.inputs if p["name"] == "boolean")["widget"] = {"name": "boolean"}
            node.replace((), {"boolean": False, "Purge_VRAM": False})
            return source
        elif role == "Merge Strings":
            if not any(k.startswith("any_") for k in node.names):
                return None
            raise Review("Check the original merge settings.")
        else:
            if "configuration" in node.named or (isinstance(node.values, dict) and "configuration" in node.values):
                return None
            if isinstance(node.values, list) and len(node.values) == 1:
                config = _configuration(node.values[0])
                if config and "version" in config:
                    if config.get("version") == 1:
                        if role in ("Load Image", "Save Images") and ("files" in config or "options" in config):
                            return None
                        if role == "String Multiline" and "text" in config:
                            return None
                        if role in OPERATIONS and config.get("kind") == OPERATIONS[role][0] and "parameters" in config:
                            return None
                    raise Review("Ambiguous JSON widget. Check the original panel or text.")
            if role in OPERATIONS:
                return source if _operation(node, role) else None
            raise Review("Check the older file and folder settings against the new panel.")
    if target and (role.startswith("Pass ") or target.startswith("Any ") and "Switch" in target):
        _switch_or_passer(node, role, target)
        return target
    raise Review(_manual(source, target))


def _manual(source, target):
    if source.startswith(("Character Reference ", "Character Sheet ", "Character Shot Planner ", "Shot Plan Slice ")):
        return "Rebuild references, dressed views and shot selections in Character Studio on a workflow copy."
    if source.startswith("Image Snapback "):
        return "Reconnect the edit, reference and optional mask to ComfyUI’s Ideogram 4.6 Snapback."
    if source.startswith(("Video Timeline ", "Video Source Guidance", "Video Transition to Next")):
        return "Transfer the timeline settings and connections to Video Timeline Creator and Smart Model Loader."
    if source.startswith("Text Encode Qwen Image 2.1 "):
        return "Use TextEncodeQwenImage21 and reconnect the positive, negative and dynamic image inputs."
    if source == "Smart Detection [SmartLLM Nova]":
        return "Use Smart Detection Prompt Pipe and Smart Detection (Pipe), then reconnect the required outputs."
    if target:
        return f"Review the sockets and settings manually. Possible replacement is {target}."
    return "No verified direct equivalent. Rewire manually or keep the original pack."


PRIMITIVES = {
    "Integer": ("PrimitiveInt", "INT", ("int", "_int")),
    "Integer Generate": ("PrimitiveInt", "INT", ("int", "_int")),
    "Boolean": ("PrimitiveBoolean", "BOOLEAN", ("boolean",)),
    "Float": ("PrimitiveFloat", "FLOAT", ("float", "_float")),
    "String": ("PrimitiveString", "STRING", ("string",)),
}


def _primitive(node, role):
    target, kind, aliases = PRIMITIVES[role]
    for alias in aliases:
        node.rename_port(alias, "value")
        for mapping in (node.named, node.values):
            if isinstance(mapping, dict):
                _rename(mapping, alias, "value")
    if node.names - {"value"} or len(node.outputs) > 1:
        raise Review("Unexpected primitive sockets.")
    fields = ("value", "control_after_generate") if kind == "INT" else ("value",)
    saved = node.read(fields)
    value = saved.get("value")
    if not node.linked("value") or not node.api and value is not None:
        valid = (
            kind == "BOOLEAN" and type(value) is bool
            or kind == "STRING" and isinstance(value, str)
            or kind == "INT" and type(value) is int and abs(value) <= 2**63 - 1
            or kind == "FLOAT" and type(value) in (float, int) and abs(value) <= 2**63 - 1 and float(value) == value
        )
        if not valid:
            raise Review(f"Check the saved {kind} value before replacing it with {target}.")
    if not node.api:
        for port in node.inputs + node.outputs:
            if port.get("type") not in (None, kind, "*"):
                raise Review(f"Expected a {kind} socket.")
            port.pop("localized_name", None)
            port["type"] = kind
        for port in node.inputs:
            port["widget"] = {"name": "value"}
        if node.outputs:
            node.outputs[0]["name"] = kind
        if kind == "INT":
            policy = saved.get("control_after_generate", "fixed")
            if policy not in ("fixed", "increment", "decrement", "randomize"):
                raise Review("Check the integer's after-generation setting.")
            saved = {"value": value if value is not None else 0, "control_after_generate": policy}
        node.replace(fields, saved)
    return target


def _native(node):
    if node.source == "Show Text [Eclipse]":
        node.rename_port("text", "source")
        if node.names != {"source"}:
            raise Review("Reconnect the text to Preview as Text.")
        return "PreviewAny"
    if node.source == "Markdown Note [Eclipse Nova]":
        if node.api or any(node.linked(k) for k in node.names):
            raise Review("Move this annotation into a MarkdownNote.")
        values = node.read(("configuration",))
        config = _configuration(values.get("configuration"))
        if config is not None and config.get("kind") == "note":
            text = config.get("parameters", {}).get("text")
        else:
            text = values.get("configuration") if "configuration" not in node.named else None
        if not isinstance(text, str):
            raise Review("Check the original Markdown annotation.")
        node.inputs.clear()
        node.replace(("configuration",), {"text": text})
        return "MarkdownNote"
    if node.source in {"Text Encode Qwen Image 2.1 [SML2]", "Text Encode Qwen Image 2.1 [Smart Model Loader]"}:
        # The predecessor delegated to this native node but split off image_1.
        if not {"clip", "vae", "positive", "negative"}.issubset(node.names):
            raise Review("Check the Qwen encoder's prompt and reference inputs.")
        node.rename_port("positive", "prompt")
        node.rename_port("negative", "negative_prompt")
        node.rename_port("image_1", "images.image_1")
        if not node.api:
            resolution = node.read(("resolution",)).get("resolution", 1024)
            node.replace(("resolution",), {"prompt": "", "negative_prompt": "", "resolution": resolution})
            images = tuple(f"images.image_{i}" for i in range(1, 17))
            node.reorder(("clip", "prompt", "negative_prompt", "resolution", "images", *images, "vae"))
            for port in node.inputs:
                if port["name"] in ("prompt", "negative_prompt"):
                    port["widget"] = {"name": port["name"]}
        return "TextEncodeQwenImage21"
    if node.source in {"CLIP Text Encode [SML2]", "CLIP Text Encode [Eclipse]"}:
        if node.names != {"clip", "text"} or not node.linked("text"):
            raise Review("Reconnect the prompt to CLIPTextEncode.")
        if not node.api:
            node.reorder(("text", "clip"))
            node.inputs[0]["widget"] = {"name": "text"}
            node.replace((), {"text": ""})
        return "CLIPTextEncode"
    return None


def _kargim(node):
    ports = ("pipe", "model", "vae", "positive", "negative", "latent", "image")
    widgets = ("allow_overwrite", "steps", "cfg", "sampler_name", "scheduler", "denoise",
               "tiled_decode", "tile_size", "preview_mode", "seed")
    if node.api:
        if not set(widgets).issubset(node.names):
            raise Review("Expected the ten native Kargim controls.")
        return
    if ([p.get("name") for p in node.inputs if p.get("name") not in widgets] != list(ports)
            or [p.get("name") for p in node.outputs] != list(ports)):
        raise Review("Expected the seven original Kargim sockets.")
    if isinstance(node.values, list) and len(node.values) == 13:
        # Older frontends serialized three seed action buttons after the real controls.
        if not all(v is None or isinstance(v, str) for v in node.values[10:]):
            raise Review("Unknown Kargim seed controls.")
        del node.values[10:]
        for key in list(node.named):
            if key not in widgets:
                del node.named[key]
    if len(node.read(widgets)) != len(widgets):
        raise Review("Expected ten stored Kargim controls.")
    node.reorder((*widgets, *ports))


def _seed(node):
    if any(node.linked(name) for name in node.names):
        raise Review("The current Seed panel has no wired seed or depth input.")
    if isinstance(node.values, list):
        values = node.values
        depth = values[0] if values and values[0] in ("32-bit", "64-bit") else None
        index = 1 if depth else 0
        if len(values) not in (index + 1, index + 4):
            raise Review("Unknown seed widget layout.")
        number = values[index]
    else:
        depth, number = node.values.get("bit_depth"), node.values.get("seed")
    bits = 32 if depth == "32-bit" else 64
    if type(number) is not int or number < -1 or number >= 2**bits:
        raise Review("Choose a starting seed and its queue policy in the Seed panel.")
    seed = {"policy": "random" if number == -1 else "fixed", "value": str(max(0, number))}
    config = {"version": 1, "bits": bits, "seed": seed}
    if not node.api:
        node.inputs.clear()
        node.named.clear()
    node.replace(("seed", "bit_depth"), {"configuration": _encode(config)})


def _retained(node, target):
    role = target.removesuffix(" [RvTools]")
    if role == "Any Dual-Switch":
        _switch_controls(node)
    elif role.endswith(" Passer") and node.source.endswith(" [Eclipse]") and "Purge_VRAM" in node.names:
        return _purge_passer(node)
    elif role == "Scene Analysis Plan":
        _scene(node)
    elif node.source == "Seed [Eclipse]":
        _seed(node)
    elif role == "Seed" and (node.values or node.named):
        config = _configuration(node.read(("configuration",)).get("configuration"))
        if not config or config.get("version") != 1 or "seed" not in config:
            raise Review("Check the original seed and its queue policy.")
    elif role in ("GetAllActiveNode", "GetFirstNode"):
        if isinstance(node.values, list) and node.values:
            node.values[0] = _socket(node.values[0])
        for mapping in (node.named, node.values):
            if isinstance(mapping, dict) and "type_filter" in mapping:
                mapping["type_filter"] = _socket(mapping["type_filter"])
    elif role == "Smart LM Loader":
        _loader(node)
    elif role == "KSampler (Kargim)":
        _kargim(node)
    elif role in ("String Multiline", "Wildcard Processor"):
        if len(node.outputs) == 2 and node.outputs[1].get("links") and not node.outputs[0].get("links"):
            config = _configuration(node.read(("configuration",)).get("configuration"))
            if not config or config.get("version") != 1 or node.outputs[1].get("type") != "STRING":
                raise Review("Select list output and reconnect the second socket.")
            config["as_list"] = True
            node.replace(("configuration",), {"configuration": _encode(config)})
            node.outputs[0]["links"] = node.outputs[1].get("links")
            node.outputs.pop()
            node.output_changes[1] = 0
        else:
            node.trim_outputs(1)
        if node.source == "String Multiline [Eclipse]":
            _operation(node, role)
            if not node.api:
                node.inputs[:] = [p for p in node.inputs if p.get("name") != "string"]
    elif role == "Add Filename Prefix" and ("add_date_time" in node.names or len(node.values) == 3):
        _operation(node, role)
        if not node.api:
            node.inputs[:] = [p for p in node.inputs if p.get("name") not in ("add_date_time", "date_time_format")]
    elif role == "Scene Detector":
        node.trim_outputs(1)
    elif node.source.endswith(" [Eclipse]") and role in ("Resolution Scale", "Loop Calculator Audio"):
        _operation(node, role)
    elif node.source == "Show Any Stop [Eclipse]":
        stop = node.read(("stop_review",)).get("stop_review")
        if type(stop) is not bool or node.linked("stop_review"):
            raise Review("Check the connected review control.")
        node.replace(("stop_review",), {"configuration": _encode({"version": 1, "stop": stop})})
        if not node.api:
            node.inputs[:] = [p for p in node.inputs if p.get("name") != "stop_review"]
    elif role == "LoRA Stack" and node.linked("lora_stack"):
        raise Review("The current LoRA Stack has no incoming stack socket.")
    elif role == "IO KSampler" and "model" in node.names:
        raise Review("Reconnect the old model and sampler outputs to the two-model layout.")
    elif role == "Smart LM Prompt Pipe" and any(node.linked(k) for k in ("scene_json", "task")):
        raise Review("Transfer the scene or task connection to the new Smart LM setup.")
    elif role == "Smart Model Loader Settings" and isinstance(node.values, list) and len(node.values) == 29:
        if "Refresh lists" not in node.named:
            raise Review("Check the old loader settings before adding the LCS controls.")
        node.values.pop()
        node.named.pop("Refresh lists")
    elif role in ("Split YuE2", "Split MiniMax Music 3") and node.source.endswith(" [SmartLLM]"):
        values = node.read(("song_json",))
        if node.api and node.linked("song_json"):
            return target
        if not isinstance(values.get("song_json"), str):
            raise Review("Check the song JSON input.")
        kind = "yue2" if role == "Split YuE2" else "music3"
        node.replace(("song_json",), {"configuration": _encode({"version": 1, "kind": kind, "parameters": values})})
    return target


def _unclaimed(data):
    props = data.get("properties") or {}
    return not any(props.get(k) for k in ("cnr_id", "aux_id"))


def _rvaged(nodes):
    matches = set()
    for data in nodes:
        role = data.get("type")
        signature = RVAGED_MARKERS.get(role) or RVAGED_SUPPORT.get(role)
        if signature and _unclaimed(data) and tuple(p.get("name") for p in data.get("outputs", [])) == signature:
            matches.add(role)
    return len(matches) >= 2 and bool(matches.intersection(RVAGED_MARKERS))


def _early(node, role, bare):
    if role in PRIMITIVES:
        if bare:
            _, kind, aliases = PRIMITIVES[role]
            if len(node.outputs) != 1 or node.outputs[0].get("name") != aliases[0] or node.outputs[0].get("type") != kind:
                return None
        return _primitive(node, role)
    if role in ("Add Folder", "String (Multiline)", "String Multiline"):
        name = "Add Folder" if role == "Add Folder" else "String Multiline"
        if node.names - ({"path", "folder_name"} if name == "Add Folder" else {"string"}):
            raise Review("Check the original control sockets.")
        if (role == "Add Folder" and node.names == {"path"} and node.linked("path")
                and isinstance(node.values, list) and len(node.values) == 2 and node.values[0] == ""):
            node.values.pop(0)  # Older converted path widgets left a blank placeholder.
        _operation(node, name)
        if not node.api:
            node.inputs[:] = [p for p in node.inputs if p["name"] == "path" or p.get("link") is not None]
        return name + " [RvTools]"
    if role.startswith("Pass "):
        name = {"Pass Images": "Image", "Pass Masks": "Mask"}.get(role, role[5:])
        if name in ("Image", "Mask"):
            key = name.lower()
            if node.names != {key} or len(node.outputs) != 1 or node.outputs[0].get("type") != name.upper():
                raise Review("Check the relay's input and output types.")
            if node.inputs[0].get("type") != name.upper() or node.values:
                raise Review("Check the relay's input and controls.")
            node.outputs[0]["name"] = key
            return name + " Passer [RvTools]"
        if role == "Pass Integer":
            node.rename_port("int", "int1")
        target = LEGACY.get(role + " [RvTools]")
        if target and name in PASS_INPUTS:
            _switch_or_passer(node, role, target)
            return target
    prefix = RVAGED_SWITCHES.get(role.removesuffix(" Switch"))
    if prefix and not node.api and role in RVAGED_ROLES:
        values = node.read(("Input",))
        if (node.names - {"Input"} != {prefix + "1", prefix + "2"} or len(node.outputs) != 1
                or type(values.get("Input")) is not int or values["Input"] not in (1, 2)):
            raise Review("Check the switch's selection and both inputs.")
        for i in ("1", "2"):
            node.rename_port(prefix + i, "input" + i)
        _switch_controls(node)
        node.outputs[0]["name"] = "*"
        return "Any Dual-Switch [RvTools]"
    raise Review(_manual(node.source, None))


def _list_converter(node, role):
    kind = "IMAGE" if role.startswith("Image") else "MASK"
    key = "images" if kind == "IMAGE" else "mask"
    if node.names != {key} or (not node.api and (
        node.values or len(node.outputs) != 1 or any(p.get("type") != kind for p in node.inputs + node.outputs)
    )):
        raise Review("Check the original batch and list sockets.")
    node.rename_port(key, "input")
    if node.outputs:
        node.outputs[0]["name"] = "MATCHTYPE"
    return "To List [RvTools]" if role.endswith(("List", "2List")) else "To Batch [RvTools]"


def _merge_strings(node, wires):
    # Old graphs only stored the delimiter. Passing it as inputcount makes
    # dynamic-input restoration remove even the first two connected sockets.
    values = node.read(("Delimiter",))
    delimiter = values.get("Delimiter", ", ")
    if not isinstance(delimiter, str) and not (node.api and node.linked("Delimiter")):
        raise Review("Check the saved separator.")
    count = 0
    for name in sorted(node.names - {"Delimiter"}):
        prefix, _, index = name.partition("_")
        if prefix not in ("any", "string") or not index.isdecimal() or not 1 <= int(index) <= 64:
            raise Review("Check the original merge controls.")
        count = max(count, int(index))
        node.rename_port(name, "string_" + index)
    if not count:
        raise Review("Missing numbered merge inputs.")
    if not node.api:
        for port in node.inputs:
            if port["name"] == "Delimiter":
                port["widget"] = {"name": "Delimiter"}
                continue
            if (port.get("type") not in (None, "*", "STRING")
                    or wires.get(port.get("link")) not in (None, "*", "STRING")):
                raise Review("Convert non-text inputs to strings before merging.")
            port["type"] = "STRING"
        node.reorder(("Delimiter", *(f"string_{i}" for i in range(1, count + 1))))
    node.replace(("Delimiter",), {"inputcount": count, "Delimiter": delimiter, "return_as_list": False})
    return "Merge Strings [RvTools]"


def _adapt(node, wires):
    source = node.source
    role = source.split(" [", 1)[0].removesuffix(" // RvTools")
    if source in ("Merge Strings [Eclipse]", "Merge Strings v2 [RvTools]", "Merge Strings (Large) [RvTools]",
                  "Merge Strings v2 (Large) [RvTools]", "Merge Strings [RvTools]") and "inputcount" not in node.names:
        if source != "Merge Strings [RvTools]" or any(k.startswith("any_") for k in node.names):
            return _merge_strings(node, wires)
    if source in ("Preview Image [Eclipse]", "Preview Image [RvTools]"):
        if (node.names - {"images", "Show_Images"} or "images" not in node.names or node.linked("Show_Images")
                or type(node.read(("Show_Images",)).get("Show_Images")) is not int):
            raise Review("Check the original preview inputs.")
        if not node.api:
            node.inputs[:] = [p for p in node.inputs if p["name"] == "images"]
            node.trim_outputs(1)
            if node.outputs:
                node.outputs[0]["name"] = "image | mask"
        node.note = "The preview now uses batch navigation."
        node.replace(("Show_Images",), {"configuration": _encode({"version": 1, "stop": False})})
        return "Image Preview [RvTools]"
    if role in ("ImageBatch2List", "Imagelist2Batch", "MaskBatch2List", "Masklist2Batch",
                "Imagebatch to List", "Imagelist to Batch", "Maskbatch to List", "Masklist to Batch"):
        return _list_converter(node, role)
    if source in RVAGED_ROLES or source.endswith(" // RvTools") or source == "Add Folder [Eclipse]":
        return _early(node, role, source in RVAGED_ROLES)
    if role in PRIMITIVES and source.endswith((" [RvTools]", " [Eclipse]", " [Eclipse Nova]", " // RvTools")):
        return _primitive(node, role)
    if source in DIRECT or source in EARLIER:
        return _retained(node, DIRECT.get(source) or EARLIER[source])
    if source in LEGACY:
        return _historical(node)
    if source == KARGIM:
        _kargim(node)
        return "KSampler (Kargim) [RvTools]"
    native = _native(node)
    if native:
        return native
    target = REMOVED.get(source)
    if source.endswith(" Purge [Eclipse]"):
        target = REMOVED.get(source.replace(" [Eclipse]", " [Eclipse Nova]"))
    if target in KJ:
        return target
    if source.endswith((" Purge [Eclipse Nova]", " Purge [Eclipse]")) and target:
        _purge(node, ("Input",) if "Dual" in source else ("inputcount",))
        return target
    raise Review(_manual(source, target))


def _socket(value):
    if isinstance(value, list):
        return [_socket(v) for v in value]
    if not isinstance(value, str):
        return value
    return ",".join(SOCKETS.get(part.strip(), part) for part in value.split(","))


def _ports(ports):
    _require(isinstance(ports, list) and all(isinstance(p, dict) for p in ports))
    for port in ports:
        if "type" in port:
            port["type"] = _socket(port["type"])


def _link_fields(link, legacy_group=False):
    if legacy_group:
        # Comfy.GroupNode uses node indices, a nullable external origin and
        # the source node ID (shared by several links) at position four.
        _require(isinstance(link, list) and len(link) >= 5)
        return (None, 0, 1, 2, 3, 5)
    if isinstance(link, dict):
        return ("id", "origin_id", "origin_slot", "target_id", "target_slot", "type")
    _require(isinstance(link, list) and len(link) >= 6)
    return (0, 1, 2, 3, 4, 5)


def _slot(value):
    # Some Comfy.GroupNode endpoints serialize slot indices as decimal text.
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) < 10:
        return int(value)
    _require(type(value) is int and value >= 0)
    return value


def _check_links(graph, links, path, issues):
    # Subgraph snapshots sometimes retain deleted links. ComfyUI discards
    # these on reload, so a file with them must not be updated in place.
    nodes = {n["id"]: n for n in graph["nodes"] if "id" in n}
    seen = set()
    broken = []
    for link in links:
        key, origin, out, target, slot, _ = _link_fields(link)
        link_id = link[key]
        _require(isinstance(link_id, (int, str)))
        bad = link_id in seen
        seen.add(link_id)
        for endpoint, index, field in ((target, slot, "inputs"), (origin, out, "outputs")):
            idx = _slot(link[index])
            node = nodes.get(link[endpoint])
            if not node:
                # -10 and -20 are the native subgraph interface IDs.
                if isinstance(link, dict) and link[endpoint] not in (-10, -20) and "state" in graph:
                    bad = True
                continue
            if field not in node:
                continue
            if idx >= len(node[field]):
                bad = True
                continue
            port = node[field][idx]
            if field == "inputs" and "link" in port and port["link"] != link_id:
                bad = True
            if field == "outputs" and "links" in port and link_id not in (port["links"] or []):
                bad = True
        if bad:
            broken.append(link_id)
    if broken:
        ids = ", ".join(map(str, broken[:8]))
        issues.append(f"{path} · {len(broken)} inconsistent links. Check link IDs {ids} before saving.")


def _direct_loader(data):
    node = SavedNode(data, False)
    node.finish("Smart LM Loader [RvTools]")
    _loader_settings(node)
    return node.data, node.note or "Kept the versioned panel."


def _converted_node(data, target):
    node = SavedNode(data, False)
    node.finish(target)
    return node.data


class _Conversion:
    def __init__(self):
        self.changes = []
        self.issues = []
        self.requires_kjnodes = False

    def node(self, data, label, api=False, early=False, wires=None):
        source = data["class_type" if api else "type"]
        # Expand direct media only after mode controls and other endpoints are converted.
        if source in DIRECT_MEDIA:
            return None
        if source in CURRENT and source not in LEGACY:
            return None
        if source not in DIRECT and not source.endswith(SOURCE_SUFFIXES) and not (
            early and source in RVAGED_ROLES and _unclaimed(data)
        ):
            return None
        node = SavedNode(data, api)
        try:
            target = _adapt(node, wires or {})
            if not target:
                return None
            node.finish(target)
        except Review as reason:
            self.issues.append(f"{label} · {source} — {reason}")
            return None
        data.update(node.data)
        self.requires_kjnodes |= target in KJ
        action = "updated settings and sockets" if target == source else target
        if node.note:
            action += ". " + node.note
        self.changes.append(f"{label} · {source} → {action}")
        return node

    def graph(self, graph, path="Workflow", legacy_group=False):
        _require(isinstance(graph, dict) and isinstance(graph.get("nodes"), list))
        before = len(self.changes)
        slots, output_slots = {}, {}
        pipe_links = set()
        early = _rvaged(graph["nodes"])
        if early:
            self.issues.append(f"{path} · Rvaged identified by socket layouts. Verify unbranded nodes in the converted copy.")
        handled = set() if legacy_group else migrate_contexts(graph, path, _converted_node, self.changes, self.issues, early)
        if path == "Workflow" and not legacy_group:
            handled.update(migrate_loaders(graph, _direct_loader, self.changes, self.issues))
        wires = {}
        if not legacy_group:
            for link in graph.get("links", []):
                key, _, _, _, _, kind = _link_fields(link)
                wires[link[key]] = link[kind] if not isinstance(link, dict) else link.get(kind)
        for index, data in enumerate(graph["nodes"]):
            _require(isinstance(data, dict) and isinstance(data.get("type"), str))
            for key in ("inputs", "outputs"):
                ports = data.get(key, [])
                _require(isinstance(ports, list) and all(isinstance(p, dict) for p in ports))
            ident = data.get("index", index) if legacy_group else data.get("id", "?")
            _require(isinstance(ident, (int, str)))
            if ident in handled:
                continue
            node = self.node(data, f"{path} #{ident}", early=early, wires=wires)
            if node:
                if changes := node.slot_changes:
                    slots[ident] = changes
                if node.output_changes:
                    output_slots[ident] = node.output_changes
                pipe_links.update(node.pipe_links)
        migrate_media_loaders(graph, path, _converted_node, self.changes, self.issues, legacy_group)
        definitions = graph.get("definitions") or {}
        extra = graph.get("extra") or {}
        _require(isinstance(definitions, dict) and isinstance(extra, dict))
        subgraphs = definitions.get("subgraphs", [])
        _require(isinstance(subgraphs, list))
        for i, sub in enumerate(subgraphs):
            self.graph(sub, f"{path} / subgraph {i + 1}")
        groups = extra.get("groupNodes") or {}
        _require(isinstance(groups, dict))
        for name, group in groups.items():
            self.graph(group, f"{path} / {name}", legacy_group=True)
        links = graph.get("links", [])
        _require(isinstance(links, list))
        if before == len(self.changes):
            if not legacy_group:
                _check_links(graph, links, path, self.issues)
            return
        try:
            _rename(extra, "eclipseSyncChains", "rvtoolsSyncChains")
        except Review as reason:
            self.issues.append(f"{path} · {reason}")
        for obj in [graph, *graph["nodes"]]:
            for key in ("inputs", "outputs"):
                _ports(obj.get(key, []))
        for link in links:
            key, origin, out, target, slot, kind = _link_fields(link, legacy_group)
            for mapping, endpoint, index in ((slots, target, slot), (output_slots, origin, out)):
                if link[endpoint] in mapping:
                    link[index] = mapping[link[endpoint]].get(_slot(link[index]), link[index])
            if (kind in link if isinstance(link, dict) else len(link) > kind):
                is_pipe = key is not None and link[key] in pipe_links and link[kind] == "pipe"
                link[kind] = "PIPE" if is_pipe else _socket(link[kind])
        if legacy_group:
            for entry in graph.get("external") or []:
                if isinstance(entry, list) and len(entry) >= 3:
                    if isinstance(entry[0], int) and entry[0] in output_slots:
                        entry[1] = output_slots[entry[0]].get(entry[1], entry[1])
                    entry[2] = _socket(entry[2])
        else:
            _check_links(graph, links, path, self.issues)

    def prompt(self, prompt):
        _require(isinstance(prompt, dict) and prompt)
        for key, data in prompt.items():
            _require(isinstance(data, dict) and isinstance(data.get("class_type"), str)
                     and isinstance(data.get("inputs"), dict))
            self.node(data, f"API #{key}", api=True)
        migrate_media_prompt(prompt, self.changes, self.issues)

    def document(self, data):
        _require(isinstance(data, dict))
        if "nodes" in data:
            self.graph(data)
        elif "prompt" in data or "workflow" in data:
            if "prompt" in data:
                self.prompt(data["prompt"])
            if "workflow" in data:
                self.graph(data["workflow"])
            extra = data.get("extra_data", {})
            if isinstance(extra, dict) and isinstance(extra.get("extra_pnginfo"), dict):
                if "workflow" in extra["extra_pnginfo"]:
                    self.graph(extra["extra_pnginfo"]["workflow"])
        else:
            self.prompt(data)


def migrate_workflow(workflow_json, *, scan_only=False):
    """Keep JSON as text across the browser boundary to preserve 64-bit seeds."""
    if not isinstance(workflow_json, str):
        raise ValueError("Expected workflow JSON text.")
    conversion = _Conversion()
    try:
        data = _parse(workflow_json.removeprefix("\ufeff"))
        conversion.document(data)
        result = {
            "changes": conversion.changes,
            "issues": conversion.issues,
            "requires_kjnodes": conversion.requires_kjnodes,
        }
        if not scan_only:
            text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n" if conversion.changes else workflow_json
            text.encode("utf-8")
            result["workflow_json"] = text
    except (RecursionError, KeyError, TypeError, IndexError, AttributeError, UnicodeError) as error:
        raise ValueError("Malformed or excessively nested workflow.") from error
    return result
