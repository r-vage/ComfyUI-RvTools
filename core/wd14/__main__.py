"""Run with python core/wd14 check|train --help. No ComfyUI imports required."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wd14.dataset import scan, vocabulary
from wd14.training import DEFAULTS, train


def progress(phase, current, total, **extra):
    print(json.dumps(dict(phase=phase, current=current, total=total, **extra)), flush=True)


def main():
    parser = argparse.ArgumentParser(description="Review local captions and fine-tune the WD14 classifier.")
    actions = parser.add_subparsers(dest="action", required=True)
    check = actions.add_parser("check", help="List missing, unusable and unknown captions")
    fit = actions.add_parser("train", help="Fit the classifier and export a verified ONNX model")
    for action in (check, fit):
        action.add_argument("--model", type=Path, required=True, help="Model folder or .onnx with a matching .csv")
        action.add_argument("--images", type=Path, required=True, help="Folder of images with same-stem .txt files")
    fit.add_argument("--output", type=Path, required=True, help="New folder for the verified model")
    for option, default in DEFAULTS.items():
        fit.add_argument("--" + option.replace("_", "-"), type=type(default), default=default,
                            help=f"Default {default}" if option != "device" else "auto, cpu or cuda")
    args = parser.parse_args()
    if args.action == "check":
        rows = scan(args.images, vocabulary(args.model)[1])
        for row in rows:
            if row["issue"] or row["unknown"]:
                print(json.dumps({key: row[key] for key in ("image", "issue", "unknown")}))
        print(json.dumps(dict(images=len(rows), usable=sum(r["usable"] for r in rows))))
        return
    import torch

    torch.set_num_threads(min(4, torch.get_num_threads()))
    config = {name: getattr(args, name) for name in DEFAULTS}
    report = train(args.model, args.images, args.output, config, progress)
    print(json.dumps({"report": report}))


if __name__ == "__main__":
    try:
        main()
    except ImportError as exc:
        print(json.dumps({"error": f"Missing dependency {exc.name}. Check the WD14 training environment."}))
        sys.exit(1)
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)
