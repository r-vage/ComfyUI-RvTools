"""Optional ViTPose landmarks for SCAIL's NLF renderer."""
from bisect import bisect_right

import torch

from .reference_fit import fit_reference
from .video_guided_conditioning import _control_frames, _preprocessor
from .video_source_guidance import SCAIL


def _detector():
    import folder_paths
    from comfy import model_management as mm

    # The detection folder can omit ONNX from its file picker. Resolve only
    # the two filenames used by the SCAIL example through Comfy's registry.
    vitpose, yolo = "vitpose-l-wholebody.onnx", "yolov10m.onnx"
    if "detection" not in folder_paths.folder_names_and_paths or not all(
            folder_paths.get_full_path("detection", name) for name in (vitpose, yolo)):
        raise ValueError(f"SCAIL alignment needs {vitpose} and {yolo} in models/detection and WanAnimatePreprocess.")
    provider = "CUDAExecutionProvider" if mm.get_torch_device().type == "cuda" else "CPUExecutionProvider"
    return _preprocessor("OnnxDetectionModelLoader", vitpose_model=vitpose, yolo_model=yolo, onnx_device=provider)


def render_pose(frames, mode, reference):
    aligned = mode == "Align to reference"
    if aligned and reference is None:
        raise ValueError("Build the timeline with a starting picture on each shot before aligning SCAIL poses.")
    detector = _detector()

    def landmarks(images):
        return _preprocessor("PoseDetectionVitPoseToDWPose", vitpose_model=detector, images=images[..., :3].float().cpu())

    options = {"dw_poses": landmarks(frames)}
    if aligned:
        options["ref_dw_pose"] = landmarks(reference)
        for data in options.values():
            poses = data["poses"]
            if not poses or len(poses[0]["bodies"]["candidate"]) != 1 or not len(poses[0]["faces"]):
                raise ValueError("SCAIL alignment needs one visible performer and face in the reference and footage.")
    result = _control_frames("Pose", SCAIL, frames, pose_options=options)
    if len(result) != len(frames) or not torch.isfinite(result).all():
        raise ValueError("SCAIL could not render these poses. Check the performer or try NLF only.")
    return result


class PoseRenderer:
    """Keep the same camera anchor across processing batches of a shot."""

    def __init__(self, state, pictures, mode):
        self.mode = mode
        self.position = 0
        self.anchor = self.owner = None
        self.pictures = pictures
        self.state = state
        self.cuts = None
        if mode == "Align to reference" and (not state["shots"] or not pictures):
            raise ValueError("Build the timeline with starting pictures before preparing aligned poses.")

    def __call__(self, frames, timing):
        if self.mode != "Align to reference":
            return render_pose(frames, self.mode, None)
        if self.cuts is None:
            from .creator_planner import playback_duration, project
            from .video_source_guidance import GUIDED_FPS

            fps = GUIDED_FPS[SCAIL]
            edges = project(self.state["shots"], fps)
            step = playback_duration(self.state, timing.duration, edges[-1], fps) / edges[-1]
            times = timing.timestamps
            self.cuts = [max(0, bisect_right(times, edge * step) - 1) for edge in edges[1:-1]]
        width, height = self.state["scail_canvas"]
        first = self.position
        end = first + len(frames)
        results = []
        while self.position < end:
            owner = bisect_right(self.cuts, self.position)
            stop = min(end, self.cuts[owner]) if owner < len(self.cuts) else end
            chunk = frames[self.position - first:stop - first]
            if self.owner != owner:
                self.anchor, self.owner = chunk[:1].clone(), owner
            else:
                chunk = torch.cat((self.anchor, chunk))
            key = self.state["shots"][owner].get("image")
            ref = fit_reference(self.pictures.get(key), {"creator": self.state}, width, height, legacy_crop="center")
            result = render_pose(chunk, self.mode, ref)
            results.append(result[-(stop - self.position):])
            self.position = stop
        return torch.cat(results)
