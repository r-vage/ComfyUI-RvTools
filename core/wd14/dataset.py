"""Read local WD14 examples. Original captions always stay intact."""

import csv
import hashlib
import json
import os
from pathlib import Path
import re

from PIL import Image

CORRECTIONS = ".rvtools-wd14.json"
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MAX_CAPTION = 16384


def model_files(model: Path):
    if model.suffix.lower() == ".onnx" and model.is_file():
        return model, model.with_suffix(".csv")
    return model / "model.onnx", model / "selected_tags.csv"


def vocabulary(model: Path):
    """Keep the original output indices, including the frozen rating prefix."""
    weights, tags = model_files(model)
    if not all(p.is_file() and not p.is_symlink() for p in (weights, tags)):
        raise ValueError("Choose a local ONNX model with its matching WD14 tag CSV.")
    with tags.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    if not rows or rows[0][1:3] != ["name", "category"] or len(rows) < 2:
        raise ValueError("The tag CSV must follow the WD14 column layout.")
    mapping = {}
    previous = -1
    for i, row in enumerate(rows[1:]):
        if len(row) < 3 or not row[1] or row[2] not in ("9", "0", "4") or row[1] in mapping:
            raise ValueError(f"Invalid WD14 tag at CSV row {i + 2}.")
        order = ("9", "0", "4").index(row[2])
        if order < previous:
            raise ValueError("Expected ratings, general tags and character tags in that order.")
        previous = order
        mapping[row[1]] = i if order else None
    return len(mapping), mapping


def child(root: Path, relative: str):
    """Restrict browser selections to visible, real descendants of a trusted root."""
    if not isinstance(relative, str) or any(c in relative for c in ("\\", ":", "\0")):
        raise ValueError("Choose a relative path using forward slashes.")
    path = root
    for part in relative.split("/"):
        if not part or part.startswith("."):
            raise ValueError("Choose a subfolder or image inside the selected folder.")
        path /= part
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("Linked folders and files are unavailable.")
    return path


def corrections(root: Path):
    path = root / CORRECTIONS
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("The corrections file must be a regular file.")
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as stream:
        data = json.load(stream)
    if not isinstance(data, dict) or any(not isinstance(v, str) or len(v) > MAX_CAPTION for v in data.values()):
        raise ValueError("Invalid WD14 corrections file.")
    return data


def sample(root, relative, vocab, changes):
    image = child(root, relative)
    if not image.is_file() or image.suffix.lower() not in IMAGE_TYPES:
        raise ValueError("Choose a dataset image.")
    caption = ""
    issue = ""
    corrected = relative in changes
    sidecar = image.with_suffix(".txt")
    if corrected:
        caption = changes[relative]
    elif sidecar.is_symlink() or not sidecar.is_file():
        issue = "Missing caption"
    else:
        try:
            with sidecar.open(encoding="utf-8-sig") as file:
                caption = file.read(MAX_CAPTION + 1)
            if len(caption) > MAX_CAPTION:
                issue, caption = "Caption too long", ""
        except (OSError, UnicodeError):
            issue = "Unreadable caption"
    try:
        with Image.open(image) as pic:
            # Header verification alone accepts truncated JPEGs.
            pic.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        issue = "Unreadable image"
    names = {t.strip().replace(" ", "_").replace(r"\(", "(").replace(r"\)", ")")
             for t in re.split(r"[,\r\n]", caption) if t.strip()}
    indices = sorted(vocab[t] for t in names if vocab.get(t) is not None)
    if not issue and not indices:
        issue = "No matching tags" if names else "Empty caption"
    version = hashlib.sha256(f"{corrected}:{issue}:{caption}".encode()).hexdigest()
    return dict(image=relative, caption=caption, corrected=corrected, version=version,
                usable=not issue, issue=issue, indices=indices, unknown=sorted(t for t in names if t not in vocab))


def scan(root: Path, vocab):
    if not root.is_dir():
        raise ValueError("Choose an existing dataset folder.")
    changes = corrections(root)
    rows = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (Path(folder) / d).is_symlink())
        for name in sorted(names):
            path = Path(folder) / name
            if (name.startswith(".") or path.suffix.lower() not in IMAGE_TYPES
                    or path.is_symlink() or not path.is_file()):
                continue
            rows.append(sample(root, path.relative_to(root).as_posix(), vocab, changes))
    return rows
