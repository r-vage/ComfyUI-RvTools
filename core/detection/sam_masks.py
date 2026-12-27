"""Rebuild aligned Smart Detection masks and SEGS from local SAM predictions."""

from contextlib import closing

import torch

from . import sam2_masks, sam3_masks
from .vlm_detection import build_segs, select_detection

BOX = "Box"
CENTER = "Box + center"


def select(family, sam2_model, sam3_model):
    if family == "SAM3":
        return sam3_masks, sam3_model
    if family == "SAM2":
        return sam2_masks, sam2_model
    raise ValueError("Choose SAM2 or SAM3 for segmentation.")


def refine(frames, masks, segs, data, *, family, sam2_model, sam3_model, guidance, device, crop_factor, dilation):
    """Keep the original detector JSON and one mask per selected box, in order."""
    if not any(item.get("bboxes") for item in data):
        return
    backend, name = select(family, sam2_model, sam3_model)
    with backend.predictor(name, device) as predict:
        for i, (frame, item) in enumerate(zip(frames, data, strict=True)):
            boxes = item.get("bboxes")
            if not boxes:
                continue
            height, width = frame.shape[1:3]
            union = torch.zeros((1, height, width), dtype=torch.float32)
            regions = []
            # Consume one full-size mask at a time. Only its crop survives.
            with closing(predict(frame, boxes, guidance == CENTER)) as predictions:
                for index, mask in zip(range(len(boxes)), predictions, strict=True):
                    if mask.shape != (height, width):
                        raise ValueError(f"{family} returned a mask with invalid image dimensions.")
                    detection, _ = select_detection(item, index, height, width)
                    _, segments = build_segs(detection, height, width, crop_factor, dilation, [mask])
                    seg = segments[0]
                    x1, y1, x2, y2 = seg.crop_region
                    area = union[0, y1:y2, x1:x2]
                    torch.maximum(area, torch.from_numpy(seg.cropped_mask), out=area)
                    regions.append(seg)
            masks[i], segs[i] = union, ((height, width), regions)
