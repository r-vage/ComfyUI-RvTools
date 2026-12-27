"""Nunchaku FLUX identity conditioning for the RvTools model loader.

Adapted from ComfyUI-nunchaku/nodes/models/pulid.py (Apache-2.0)
https://github.com/mit-han-lab/ComfyUI-nunchaku
"""

import os

import folder_paths
from comfy_api.latest import io

from ...core import CATEGORY
from ...core.models.diffusion.nunchaku_pulid import apply_identity, load_pipeline

# Add missing roles without reordering configured extra roots or creating folders at startup.
for role in ("pulid", "insightface", "facexlib"):
    folder_paths.folder_names_and_paths.setdefault(
        role, ([os.path.join(folder_paths.models_dir, role)], folder_paths.supported_pt_extensions)
    )


class LoaderNunchakuPuLID(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        pulid_files = [
            name for name in folder_paths.get_filename_list("pulid") if name.lower().endswith(".safetensors")
        ]
        clip_files = [
            name
            for name in folder_paths.get_filename_list("text_encoders")
            if name.lower().endswith((".pt", ".pth", ".bin"))
        ]
        return io.Schema(
            node_id="Nunchaku PuLID Loader [RvTools]",
            display_name="Nunchaku PuLID Loader",
            category=CATEGORY.MAIN.value + CATEGORY.LOADER.value,
            description="Load a PuLID pipeline for Smart Model Loader Nunchaku FLUX models.",
            inputs=[
                io.Model.Input("model", tooltip="The nunchaku FLUX model."),
                io.Combo.Input(
                    "pulid_file",
                    options=pulid_files,
                    tooltip="Path to the PuLID model file.",
                ),
                io.Combo.Input(
                    "eva_clip_file",
                    options=clip_files,
                    tooltip="Trusted EVA CLIP checkpoint. Requires local permission for legacy model formats.",
                ),
                io.Combo.Input(
                    "insight_face_provider",
                    options=["CPU", "CUDA", "ROCm"],
                    default="CUDA",
                    tooltip=(
                        "InsightFace ONNX provider. CPU also bypasses cuDNN for PuLID face "
                        "preprocessing, which can recover from a mismatched CUDA/cuDNN installation."
                    ),
                ),
            ],
            outputs=[
                io.Model.Output("model"),
                io.Custom("PULID_PIPELINE").Output("pulid_pipeline"),
            ],
        )

    @classmethod
    def execute(cls, model, pulid_file, eva_clip_file, insight_face_provider):
        return io.NodeOutput(model, load_pipeline(model, pulid_file, eva_clip_file, insight_face_provider))


class ToolsNunchakuPuLIDApply(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Nunchaku PuLID Apply [RvTools]",
            display_name="Nunchaku PuLID Apply",
            category=CATEGORY.MAIN.value + CATEGORY.LOADER.value,
            description="Apply a PuLID identity embedding to a Smart Model Loader Nunchaku FLUX model.",
            inputs=[
                io.Model.Input("model", tooltip="The nunchaku FLUX model."),
                io.Custom("PULID_PIPELINE").Input(
                    "pulid_pipeline",
                    tooltip="PuLID pipeline from the Nunchaku PuLID Loader.",
                ),
                io.Image.Input("image", tooltip="Reference face image(s)."),
                io.Float.Input(
                    "weight",
                    default=1.0,
                    min=-1.0,
                    max=5.0,
                    step=0.05,
                    tooltip="Strength of the identity guidance.",
                ),
                io.Float.Input(
                    "start_at",
                    default=0.0,
                    min=0.0,
                    max=1.0,
                    step=0.001,
                    tooltip="Starting timestep for applying PuLID.",
                ),
                io.Float.Input(
                    "end_at",
                    default=1.0,
                    min=0.0,
                    max=1.0,
                    step=0.001,
                    tooltip="Ending timestep for applying PuLID.",
                ),
            ],
            outputs=[
                io.Model.Output("model"),
            ],
        )

    @classmethod
    def execute(cls, model, pulid_pipeline, image, weight, start_at, end_at):
        return io.NodeOutput(apply_identity(model, pulid_pipeline, image, weight, start_at, end_at))
