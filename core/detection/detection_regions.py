"""Filter detected regions per frame, then prepare masks and aligned SEGS."""

import numpy as np
import torch
from comfy_api.latest import io

from . import detection_matting
from .vlm_detection import make_crop_region, select_detection


def controls():
    return [
        io.Combo.Input(
            "selection",
            optional=True,
            options=["Index", "All", "Ordered"],
            default="Index",
            tooltip="Index uses Select index. All keeps every detection. Ordered sorts and slices per image.",
        ),
        io.Combo.Input(
            "sort_by",
            optional=True,
            default="confidence",
            options=["confidence", "area", "width", "height", "x1", "y1", "x2", "y2", "none"],
            tooltip="Size and position refer to the expanded crop. Choose none for detection order.",
        ),
        io.Boolean.Input(
            "descending", optional=True, default=True, tooltip="Highest confidence or largest value first."
        ),
        io.Int.Input(
            "take_start", optional=True, default=0, min=0, max=10000, tooltip="First position after sorting, from zero."
        ),
        io.Int.Input("take_count", optional=True, default=1, min=0, max=10000, tooltip="Zero keeps no regions."),
        io.Boolean.Input(
            "refine_edges",
            optional=True,
            default=False,
            tooltip="Refine mask edges after detection and optional SAM segmentation.",
        ),
        io.Combo.Input(
            "detail_method",
            optional=True,
            options=["Guided filter", "PyMatting", "ViTMatte"],
            default="ViTMatte",
            tooltip="Guided filter follows local contrast. Matting estimates soft edges from the image and mask.",
        ),
        io.Int.Input(
            "detail_erode",
            optional=True,
            default=3,
            min=0,
            max=64,
            tooltip="Foreground erosion for matting. Also controls guided filter radius.",
        ),
        io.Int.Input(
            "detail_dilate",
            optional=True,
            default=4,
            min=0,
            max=64,
            tooltip="Background dilation for matting. Also controls guided filter radius.",
        ),
        io.Float.Input(
            "black_point",
            optional=True,
            default=0.15,
            min=0.0,
            max=0.99,
            step=0.01,
            tooltip="Lower alpha values become transparent.",
        ),
        io.Float.Input(
            "white_point",
            optional=True,
            default=0.99,
            min=0.01,
            max=1.0,
            step=0.01,
            tooltip="Higher alpha values become opaque.",
        ),
        io.Float.Input(
            "max_megapixels",
            optional=True,
            default=2.0,
            min=0.1,
            max=16.0,
            step=0.1,
            tooltip="Limit the working resolution for matting.",
        ),
        io.Boolean.Input(
            "invert_mask", optional=True, default=False, tooltip="Invert the union of selected masks once per image."
        ),
        io.Int.Input(
            "mask_grow",
            optional=True,
            default=0,
            min=-128,
            max=128,
            tooltip="Grow in pixels. Negative values shrink the mask.",
        ),
        io.Int.Input(
            "mask_blur",
            optional=True,
            default=0,
            min=0,
            max=128,
            tooltip="Gaussian blur radius after growing or shrinking.",
        ),
        io.Boolean.Input(
            "combined",
            optional=True,
            default=False,
            tooltip="Make one SEGS region from the selected masks. Data retains the individual detections.",
        ),
        io.Boolean.Input(
            "bbox_fill", optional=True, default=False, tooltip="Fill the bounding rectangle of the processed region."
        ),
        io.Boolean.Input(
            "contour_fill", optional=True, default=False, tooltip="Fill holes within the outlines of separate masks."
        ),
    ]


DEFAULTS = {field.id: field.default for field in controls()}


def subset(data, masks, keep):
    result = dict(data)
    for key in ("bboxes", "labels", "confidences", "polygons", "quad_boxes"):
        if key in data:
            values = data[key]
            result[key] = [values[i] for i in keep if i < len(values)]
    return result, [masks[i] for i in keep if i < len(masks)] if masks else None


def select(data, masks, height, width, factor, index, options):
    mode = options["selection"]
    if mode == "Index":
        return select_detection(data, index, height, width, masks)
    if mode == "All":
        return data, masks
    key = options["sort_by"]
    scores = data.get("confidences", [])

    def score(i):
        if key == "confidence":
            return scores[i] if i < len(scores) else 1.0
        box = tuple(map(int, data["bboxes"][i]))
        x1, y1, x2, y2 = make_crop_region(width, height, box, factor)
        return {
            "area": (x2 - x1) * (y2 - y1),
            "width": x2 - x1,
            "height": y2 - y1,
            "x1": x1,
            "y1": y1,
            "x2": x2,
            "y2": y2,
        }[key]

    order = list(range(len(data["bboxes"])))
    if key != "none":
        order.sort(key=score, reverse=options["descending"])
    start = options["take_start"]
    return subset(data, masks, order[start : start + options["take_count"]])


def _process(mask, options):
    import cv2

    if options["invert_mask"]:
        mask = 1.0 - mask
    if grow := options["mask_grow"]:
        kernel = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        operation = cv2.dilate if grow > 0 else cv2.erode
        mask = operation(mask, kernel, iterations=abs(grow))
    if blur := options["mask_blur"]:
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=blur)
    if options["contour_fill"] and not options["combined"] and not options["bbox_fill"]:
        contours, _ = cv2.findContours((mask > 0.5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(mask, contours, -1, 1.0, cv2.FILLED)
    return mask


def _frame(frame, prepared, options, factor, refine):
    import comfy.model_management as mm
    import cv2

    shape, segments = prepared
    image = frame[0, ..., :3].detach().cpu().float().clamp(0, 1).numpy() if options["refine_edges"] else None
    union = np.zeros(shape, np.float32)
    result = []
    # Inverting individual objects and then merging would select almost every pixel.
    groups = (segments,) if options["combined"] or options["invert_mask"] else ([s] for s in segments)
    for group in groups:
        mm.throw_exception_if_processing_interrupted()
        mask = np.zeros(shape, np.float32)
        for seg in group:
            x1, y1, x2, y2 = seg.crop_region
            area = mask[y1:y2, x1:x2]
            np.maximum(area, seg.cropped_mask, out=area)
        if not mask.any():
            continue
        if image is not None:
            mask = refine(image, mask)
        mask = _process(mask, options)
        x, y, w, h = cv2.boundingRect((mask > 0).astype(np.uint8))
        if not w or not h:
            continue
        if options["bbox_fill"]:
            mask[y : y + h, x : x + w] = 1.0
        box = (x, y, x + w, y + h)
        crop = make_crop_region(shape[1], shape[0], box, factor)
        x1, y1, x2, y2 = crop
        original = max(group, key=lambda s: s.confidence)
        result.append(original._replace(bbox=box, crop_region=crop, cropped_mask=mask[y1:y2, x1:x2].copy()))
        np.maximum(union, mask, out=union)
    return torch.from_numpy(union).unsqueeze(0), (shape, result)


def process(frames, masks, segs, options, device, factor):
    if not any(
        options[k]
        for k in ("refine_edges", "mask_grow", "mask_blur", "invert_mask", "combined", "bbox_fill", "contour_fill")
    ):
        return
    with detection_matting.refiner(options, device) as refine:
        for i, (frame, prepared) in enumerate(zip(frames, segs, strict=True)):
            if prepared[1]:
                masks[i], segs[i] = _frame(frame, prepared, options, factor, refine)
