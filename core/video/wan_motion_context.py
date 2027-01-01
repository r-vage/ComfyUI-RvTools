# A bounded motion tensor with the full audio-clock length expected internally
# by ComfyUI's InfiniteTalk conditioner. Never exposed as an IMAGE output.
from dataclasses import dataclass

import torch


def _batch_speech(executor, x, t, c_concat, c_crossattn, control, transformer_options, **kwargs):
    # InfiniteTalk flattens batch and time in attention, but projects the single
    # speaker just once. Each CFG branch needs the same complete time sequence.
    speech = transformer_options.get("audio_embeds")
    if (x.shape[0] > 1 and isinstance(speech, torch.Tensor) and speech.ndim == 4
            and speech.shape[:2] == (1, x.shape[2])):
        transformer_options = {**transformer_options, "audio_embeds": speech.repeat(1, x.shape[0], 1, 1)}
    return executor(x, t, c_concat, c_crossattn, control, transformer_options, **kwargs)


def condition_speech(*, mode, **inputs):
    from comfy.patcher_extension import WrappersMP
    from comfy_extras.nodes_wan import WanInfiniteTalkToVideo

    result = WanInfiniteTalkToVideo.execute(mode=mode, **inputs)
    model = result.result[0]
    if mode["mode"] == "single_speaker" and "audio_embeds" in getattr(model, "model_options", {}).get("transformer_options", {}):
        model.add_wrapper_with_key(WrappersMP.APPLY_MODEL, "rvtools.infinitetalk.batch", _batch_speech)
    return result


@dataclass(frozen=True)
class WanMotionContext:
    frames: torch.Tensor
    audio_start: int

    @property
    def shape(self):
        return (self.audio_start + self.frames.shape[0], *self.frames.shape[1:])

    def __getitem__(self, key):
        # InfiniteTalk only reads its tail after consulting the logical length.
        count = self.frames.shape[0]
        if not isinstance(key, slice) or key.start != -count or key.stop is not None or key.step is not None:
            raise ValueError("InfiniteTalk requested an unsupported motion-context range.")
        return self.frames


def motion_context(previous_frames, motion_frame_count, audio_start):
    if not isinstance(previous_frames, torch.Tensor) or previous_frames.ndim != 4:
        raise TypeError("previous_frames must be one IMAGE batch.")
    if type(audio_start) is not int or audio_start < 0:
        raise ValueError("audio_start must be a nonnegative frame index.")
    if type(motion_frame_count) is not int or not 1 <= motion_frame_count <= previous_frames.shape[0]:
        raise ValueError("Not enough motion frames.")
    # Clone the small tail so a retained context cannot keep a full batch alive.
    return WanMotionContext(previous_frames[-motion_frame_count:].clone(), audio_start)
