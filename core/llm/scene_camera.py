"""Optional framing measurements and frame-wide scale evidence for an observed shot."""

import json
import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar
from math import atan2, degrees, exp, hypot, log
from pathlib import Path

import cv2
import numpy as np

from .scene_motion import parse_scene_response

_sessions = ContextVar("rvtools_framing_sessions", default=None)


@contextmanager
def framing_sessions():
    """Reuse CPU detectors across pictures and windows of one Smart LM execution."""
    token = _sessions.set({})
    try:
        yield
    finally:
        _sessions.reset(token)


def side_crop(width, height, boxes, landmarks):
    """Only trust a large single face when its box, eye line and nose agree on the cut."""
    if landmarks is None or len(boxes) != 1:
        return None
    left, top, right, bottom, score = boxes[0]
    (x1, y1), (x2, y2), (nose, _) = landmarks[0, :3]
    if score < 0.5 or right <= left or min(height, bottom) - max(0, top) < height * 0.5:
        return None
    if not (0 < y1 < height and 0 < y2 < height and x1 < nose < x2):
        return None
    if left >= 0 and 0 < x1 < width and x2 > width * 1.05 and abs(nose - width) < width * 0.25:
        edge = "screen-right"
    elif right <= width and 0 < x2 < width and x1 < -width * 0.05 and abs(nose) < width * 0.25:
        edge = "screen-left"
    else:
        return None
    fraction = (min(right, width) - max(0, left)) / (right - left)
    if not 0.38 <= fraction <= 0.72:
        return None
    amount = "roughly half" if fraction < 0.58 else "about two thirds"
    return f"An extreme close-up shows {amount} of the face, with the {edge} edge cutting near the nose."


def _local_session(folder, *names):
    """Use only installed models. Keep analysis on CPU and independent of the language model."""
    import folder_paths

    roots = folder_paths.get_folder_paths(folder) if folder in folder_paths.folder_names_and_paths else []
    paths = (Path(root) / name for root in [*roots, Path(folder_paths.models_dir) / folder] for name in names)
    path = next((p for p in paths if p.is_file()), None)
    if path is None:
        return None
    sessions = _sessions.get()
    if sessions is not None and path in sessions:
        return sessions[path]
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.log_severity_level = 3
    session = ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
    if sessions is not None:
        sessions[path] = session
    return session


def foreground_framing(boxes):
    """Describe one dominant subject from normalized XYXY bounds, without guessing its identity."""
    if boxes.ndim != 2 or boxes.shape[1] != 6:
        return None
    candidates = boxes[(boxes[:, 4] >= 0.65) & np.isfinite(boxes).all(axis=1), :4].clip(0, 1)
    if not len(candidates):
        return None
    sizes = (candidates[:, 2:] - candidates[:, :2]).clip(0, 1)
    areas = sizes.prod(axis=1)
    index = areas.argmax()
    if areas[index] < 0.08 or np.count_nonzero(areas >= areas[index] * 0.55) != 1:
        return None
    width, height = sizes[index]
    if width >= 0.96 and height >= 0.96:
        return None
    left, top, right, bottom = candidates[index]
    cx, cy = (left + right) / 2, (top + bottom) / 2
    horizontal = "screen-left" if cx < 0.4 else "screen-right" if cx > 0.6 else "centered horizontally"
    vertical = "high" if cy < 0.4 else "low" if cy > 0.6 else "centered vertically"
    margins = {"screen-left": left, "screen-right": 1 - right, "top": top, "bottom": 1 - bottom}
    edges = [edge for edge, space in margins.items() if space <= 0.008]
    placement = (
        f"The main subject is {horizontal}, {vertical}, "
        f"spanning about {width:.0%} of the width and {height:.0%} of the height."
    )
    if len(edges) == 1:
        placement += f" It reaches the {edges[0]} edge."
    elif edges:
        placement += f" It reaches the {', '.join(edges[:-1])} and {edges[-1]} edges."
    elif min(margins.values()) >= 0.015:
        placement += " The subject fits inside the picture with space on all four sides."
    if edges:
        placement += " Only describe the visible portion. Avoid claiming a complete view or listing unseen parts."
    return placement


def measure_foreground(pixels):
    """Use a local YOLOv10 ONNX export with postprocessed detections. No weights are downloaded."""
    try:
        session = _local_session("ultralytics", "yolov10m.onnx")
        if session is None:
            return None
        image = session.get_inputs()[0]
        if image.shape != [1, 3, 640, 640]:
            return None
        rgb = pixels[..., :3].detach().float().cpu().numpy()
        height, width = rgb.shape[:2]
        scale = 640 / max(height, width)
        w, h = max(1, round(width * scale)), max(1, round(height * scale))
        x, y = (640 - w) // 2, (640 - h) // 2
        canvas = np.full((640, 640, 3), 114 / 255, dtype=np.float32)
        canvas[y:y + h, x:x + w] = cv2.resize(rgb, (w, h)).clip(0, 1)
        (output,) = session.run(None, {image.name: canvas.transpose(2, 0, 1)[None]})
        if output.ndim != 3 or output.shape[0] != 1 or output.shape[2] != 6:
            return None
        boxes = output[0].copy()
        boxes[:, :4] = (boxes[:, :4] - [x, y, x, y]) / [w, h, w, h]
        return foreground_framing(boxes)
    except Exception as error:
        logging.getLogger(__name__).debug("Skipping optional foreground measurement: %s", error)
        return None


def opening_crop(pixels):
    """Use an already installed SCRFD detector for geometry only. No model acquisition or recognition."""
    try:
        session = _local_session("insightface", "models/antelopev2/scrfd_10g_bnkps.onnx", "models/buffalo_l/det_10g.onnx")
        if session is None:
            return None
        from insightface.model_zoo.scrfd import SCRFD

        # Replicate a narrow border for detection only, so the estimated face
        # can extend past the source. Never feed this padding to the writer.
        height, width = pixels.shape[:2]
        side = round(max(height, width) * 1.25)
        x, y = (side - width) // 2, (side - height) // 2
        bgr = np.uint8(pixels[..., :3].detach().float().cpu().numpy().clip(0, 1) * 255)[..., ::-1]
        padded = cv2.copyMakeBorder(bgr, y, side - height - y, x, side - width - x, cv2.BORDER_REPLICATE)
        detector = SCRFD(session=session)
        detector.prepare(0, input_size=(320, 320), det_thresh=0.46)
        boxes, points = detector.detect(padded, input_size=(320, 320))
        if points is not None:
            boxes[:, :4] -= [x, y, x, y]
            return side_crop(width, height, boxes, points - [x, y])
    except Exception as error:
        # The optional detector and its native runtime vary by installation.
        logging.getLogger(__name__).debug("Skipping optional framing measurement: %s", error)
    return None


def _features(frame, detector):
    pixels = frame.pixels.detach().float().cpu().numpy()
    height, width = pixels.shape[:2]
    factor = min(1.0, 384 / max(width, height))
    if factor < 1:
        pixels = cv2.resize(
            pixels, (max(1, round(width * factor)), max(1, round(height * factor))), interpolation=cv2.INTER_AREA
        )
    gray = cv2.cvtColor(pixels[..., :3], cv2.COLOR_RGB2GRAY)
    gray = np.uint8(np.clip(gray * 255, 0, 255))
    keys, desc = detector.detectAndCompute(gray, None)
    points = np.float32([key.pt for key in keys]).reshape(-1, 2)
    return points, desc, np.array(gray.shape[::-1])


def _reliable_matches(source, target, matcher):
    matches = set()
    for pair in matcher.knnMatch(source, target, k=2):
        if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance:
            matches.add((pair[0].queryIdx, pair[0].trainIdx))
    return matches


def _scale_step(first, second, matcher):
    points, features, size = first
    other, descriptors, other_size = second
    if features is None or descriptors is None or len(descriptors) < 2 or not np.array_equal(size, other_size):
        return None
    # Reciprocal matches exclude repeated details and give zoom-in and zoom-out the same support.
    reverse = {(j, i) for i, j in _reliable_matches(descriptors, features, matcher)}
    pairs = sorted(_reliable_matches(features, descriptors, matcher) & reverse)
    if len(pairs) < 16:
        return None
    a = points[[i for i, _ in pairs]]
    b = other[[j for _, j in pairs]]
    transform, mask = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=2, maxIters=300)
    if transform is None or mask is None or mask.mean() < 0.70:
        return None
    inliers = mask.ravel().astype(bool)
    # The fitted movement must cover opposing outer regions in both images.
    # Matches restricted to the performer's face or hands cannot establish a change in framing.
    for positions in (a[inliers], b[inliers]):
        positions = positions / size
        if np.any(positions.min(axis=0) > 0.30) or np.any(positions.max(axis=0) < 0.70):
            return None
        if cv2.contourArea(cv2.convexHull(positions.astype(np.float32))) < 0.22:
            return None
    scale = hypot(transform[0, 0], transform[1, 0])
    if not 0.60 < scale < 1.65 or abs(degrees(atan2(transform[1, 0], transform[0, 0]))) > 12:
        return None
    return log(scale)


def measured_shot_scale(frames):
    """Report sustained magnification across the frame. Skip cuts, sparse matches and single jumps."""
    if len(frames) < 3 or frames[0].shot != frames[-1].shot:
        return None
    selected = np.linspace(0, len(frames) - 1, min(8, len(frames)), dtype=int)
    detector = cv2.ORB_create(nfeatures=750, edgeThreshold=12, fastThreshold=10)
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    changes = []
    try:
        previous = _features(frames[selected[0]], detector)
        for index in selected[1:]:
            current = _features(frames[index], detector)
            change = _scale_step(previous, current, matcher)
            if change is None:
                return None
            changes.append(change)
            previous = current
    except cv2.error:
        # Camera geometry is optional evidence. A usable scene can still be described without it.
        return None
    total = sum(changes)
    sign = 1 if total >= 0 else -1
    if (
        abs(total) < log(1.12)
        or sum(change * sign > 0.012 for change in changes) < 2
        or min(change * sign for change in changes) < -0.025
        or max(map(abs, changes)) > 0.80 * abs(total)
    ):
        return None
    return {"framing": "tightens" if total > 0 else "widens", "scale_ratio": round(exp(total), 2)}


# Scene-wide scale establishes a change of framing. It cannot distinguish a lens zoom
# from a crop or a moving camera, so the fallback describes the visible result.
_FIXED_CAMERA = re.compile(
    r"\b(?:the )?camera\s+(?:(?:is|stays?|remains?|appears?)\s+)?(?:static|fixed|stationary|locked[- ]off)"
    r"(?:\s+throughout(?: the shot)?)?\b|\b(?:from (?:a |the )?)?(?:static|fixed|stationary|locked[- ]off) camera\b|"
    r"\b(?:static|fixed|locked[- ]off)\s+(?=(?:medium|wide|close|full|long|extreme|shot)\b)|"
    r"\b(?:no|without) (?:visible |apparent )?camera (?:motion|movement)\b",
    re.IGNORECASE,
)
_FIXED_FIELD = re.compile(
    r"^(?:static|fixed|stationary|locked[- ]off|none|unknown|not visible|n/a)[.! ]*$", re.IGNORECASE
)
_SCALE_LANGUAGE = {
    "tightens": re.compile(
        r"\bzoom(?:s|ing|ed)?[- ]in\b|\b(?:fram(?:e|ing)|shot) (?:\w+ly )?tightens?\b|"
        r"\btightens? (?:to|into) (?:an? |the )?(?:extreme |medium )?close[- ]up\b",
        re.IGNORECASE,
    ),
    "widens": re.compile(
        r"\bzoom(?:s|ing|ed)?[- ]out\b|\b(?:fram(?:e|ing)|shot) (?:\w+ly )?widens?\b|"
        r"\bwidens? (?:to|into) (?:an? |the )?(?:[\w-]+ ){0,2}shot\b",
        re.IGNORECASE,
    ),
}


def _aligned_direction(text, direction):
    # When the model reverses a zoom, its claimed destination is unreliable too.
    # Stop before the performer clause so the observed gesture survives.
    opposite = "out" if direction == "tightens" else "in"
    pattern = (
        rf"\b(?:(?:the )?camera\s+)?(?:(?:slowly|gradually|quickly) )?zoom(?:s|ing|ed)?[- ]{opposite}\b"
        r"(?:\s+(?:to|into) (?:an? |the )?(?:[\w-]+ ){0,3}(?:shot|close[- ]up))?"
    )

    def replace(match):
        prefix = "The" if match.start() == 0 or match[0][:1].isupper() else "the"
        return f"{prefix} framing progressively {direction}"

    return re.sub(pattern, replace, text, flags=re.IGNORECASE)


def _clear_fixed_claim(text):
    text = _FIXED_CAMERA.sub("", text)
    text = re.sub(r"\s+([.,;])", r"\1", text)
    text = re.sub(r"([.,;])(?:\s*[,;.])+", r"\1", text)
    return text.strip(" ,;")


def reconcile_camera_response(text, scale):
    """Ground a generated scene paragraph and keep the model's wording for the input evidence."""
    if not scale:
        return text, {}
    try:
        value = parse_scene_response(text)
    except (TypeError, ValueError):
        return text, {}
    if not isinstance(value, dict):
        return text, {}
    direction = scale["framing"]
    observed = f"The framing progressively {direction}."
    original = {}
    for field in ("camera_motion", "performance_prompt", "target_prompt"):
        wording = value.get(field)
        if not isinstance(wording, str) or not wording.strip():
            continue  # An incomplete response still belongs to the normal recovery path.
        cleaned = _clear_fixed_claim(wording).strip()
        if field == "camera_motion" and _FIXED_FIELD.fullmatch(cleaned):
            cleaned = ""
        if not _SCALE_LANGUAGE[direction].search(cleaned):
            cleaned = _aligned_direction(cleaned, direction)
        if not _SCALE_LANGUAGE[direction].search(cleaned):
            cleaned = (cleaned.rstrip(" .,;") + ". " if cleaned.strip(" .,;") else "") + observed
        if cleaned != wording:
            original[field] = wording
            value[field] = cleaned
    return (json.dumps(value, ensure_ascii=False), {"model_camera_wording": original}) if original else (text, {})
