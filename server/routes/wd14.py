"""Local caption review and one isolated WD14 training process per host."""

import asyncio
import base64
from contextlib import ExitStack
import csv
from importlib.util import find_spec
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tempfile
from threading import Lock
from uuid import uuid4

from aiohttp import web
import folder_paths
from PIL import Image, ImageOps

from ...core.llm.config_templates import get_llm_models_path
from ...core.llm.lifecycle import model_activity_if_idle
from ...core.llm.model_registry import get_model_entry, upsert_registry_entry
from ...core.runtime.logger import log
from ...core.security.request_security import global_mutation_denial, read_json_object_request
from ...core.storage.json_store import JsonStoreError, update_json_object
from ...core.wd14 import dataset
from ...core.wd14.training import DEFAULTS, settings
from ..events.notifications import send_wd14_registered

_job = {}
_task = None
_dataset_write = Lock()


def _models():
    found = {}
    for location, root in (("LLM", get_llm_models_path()), ("WD14_models", Path(folder_paths.models_dir) / "WD14_models")):
        if not root.is_dir():
            continue
        for model in sorted(root.resolve().iterdir()):
            if model.is_symlink() or model.name.startswith("."):
                continue
            if not model.is_dir() and model.suffix.lower() != ".onnx":
                continue
            if all(p.is_file() and not p.is_symlink() for p in dataset.model_files(model)):
                found[f"{location}/{model.name}"] = model
    return found


def _location(body):
    model = _models().get(body.get("model"))
    if not model:
        raise ValueError("Select an installed WD14 model.")
    area = body.get("root")
    if area not in ("input", "output"):
        raise ValueError("Choose Input or Output.")
    base = folder_paths.get_input_directory() if area == "input" else folder_paths.get_output_directory()
    root = dataset.child(Path(base).resolve(), body.get("folder"))
    if not root.is_dir():
        raise ValueError("Dataset folder not found.")
    return model, root


def correct(root, vocab, image, text, version):
    if text is not None and (not isinstance(text, str) or len(text) > dataset.MAX_CAPTION):
        raise ValueError("Choose a caption of up to 16,384 characters.")
    dataset.corrections(root)

    def update(changes):
        current = dataset.sample(root, image, vocab, changes)
        if current["version"] != version:
            raise ValueError("The caption changed. Check the dataset again to reload it.")
        if text is None:
            changes.pop(image, None)
        else:
            changes[image] = text

    changes = update_json_object(root / dataset.CORRECTIONS, update, private=True)
    return dataset.sample(root, image, vocab, changes)


def _review(action, body):
    model, root = _location(body)
    _, vocab = dataset.vocabulary(model)
    if action == "scan":
        rows = dataset.scan(root, vocab)
        return {"rows": [dict(image=r["image"], issue=r["issue"], unknown=len(r["unknown"]),
                              corrected=r["corrected"]) for r in rows]}
    image = body.get("image")
    if action == "correct":
        if "caption" not in body:
            raise ValueError("Missing caption.")
        return correct(root, vocab, image, body["caption"], body.get("version"))
    row = dataset.sample(root, image, vocab, dataset.corrections(root))
    try:
        with Image.open(dataset.child(root, image)) as source, BytesIO() as preview:
            source.thumbnail((768, 640))
            ImageOps.exif_transpose(source).convert("RGB").save(preview, format="JPEG", quality=87)
            row["preview"] = base64.b64encode(preview.getvalue()).decode("ascii")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        row.update(issue="Unreadable image", usable=False)
    return row


def _destination(name):
    if not isinstance(name, str) or not re.fullmatch(r"WD14-[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", name):
        raise ValueError("Use WD14- followed by letters, digits, hyphens or underscores.")
    output = get_llm_models_path().resolve() / name
    # Smart LM resolves a model folder before a same-named flat ONNX/CSV pair.
    # Do not let a new export silently take over an existing tagger's name.
    candidates = (output, output.with_suffix(".onnx"), output.with_suffix(".csv"))
    if any(path.exists() or path.is_symlink() for path in candidates) or get_model_entry(name):
        raise ValueError("Choose a new model name. Existing models are protected.")
    return output


def _publish(stage, output):
    if _destination(output.name) != output:
        raise ValueError("The LLM folder changed during training.")
    stage.rename(output)
    try:
        upsert_registry_entry(dict(backend="wd14", name=output.name, local_only=True, local_path=output.name))
        return True
    except Exception as exc:
        # Keep a verified export available for manual registration.
        log.warning("WD14", f"Could not register the trained model ({type(exc).__name__}).")
        return False


async def _run(job, model, root, output, options):
    try:
        # Reserve a separate workspace until the child has verified its export.
        with tempfile.TemporaryDirectory(prefix=".wd14-", dir=output.parent) as tmp:
            stage = Path(tmp) / "verified"
            command = [sys.executable, "-I", "-u", str(Path(dataset.__file__).with_name("__main__.py")), "train",
                       "--model", str(model), "--images", str(root), "--output", str(stage)]
            for key, value in options.items():
                command += ["--" + key.replace("_", "-"), str(value)]
            process = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.PIPE,
                                                           stderr=asyncio.subprocess.DEVNULL)
            report = None
            try:
                async for line in process.stdout:
                    try:
                        message = json.loads(line)
                    except (ValueError, UnicodeError):
                        continue
                    if "report" in message:
                        report = message["report"]
                    elif "phase" in message:
                        job["progress"] = message
                    elif "error" in message:
                        error = message["error"]
                        if len(error) <= 200 and "/" not in error and "\\" not in error:
                            job["error"] = error
                if await process.wait() or not report:
                    job.setdefault("error", "Training failed. Check model compatibility, memory and device selection.")
                    job["state"] = "failed"
                    return
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            job["state"] = "publishing"
            registered = await asyncio.to_thread(_publish, stage, output)
            job.update(state="complete", report=report, registered=registered)
            if registered:
                send_wd14_registered(job["id"])
    except asyncio.CancelledError:
        job.update(state="stopped")
        raise
    except Exception as exc:
        log.warning("WD14", f"Training failed ({type(exc).__name__}).")
        job.update(state="failed", error="Could not create the model. Check the name, folder and free space.")


async def training(request):
    global _task, _job
    denied = global_mutation_denial(request)
    if denied is not None:
        return denied
    body = await read_json_object_request(request, 128 * 1024)
    action = body.get("action")
    try:
        if action == "open":
            result = dict(models=list(await asyncio.to_thread(_models)), defaults=DEFAULTS,
                          available=find_spec("onnx") is not None, job=_job)
        elif action == "status":
            result = dict(job=_job)
        elif action == "stop":
            if _job.get("state") != "running" or _job["id"] != body.get("id"):
                raise ValueError("This job is no longer running.")
            job, task = _job, _task
            job["state"] = "stopping"
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            job["state"] = "stopped"
            result = dict(job=job)
        elif action in ("scan", "sample"):
            result = await asyncio.to_thread(_review, action, body)
        elif action in ("correct", "start"):
            with ExitStack() as reservation:
                if not _dataset_write.acquire(blocking=False):
                    return web.json_response({"error": "A caption update or training job is active."}, status=409)
                reservation.callback(_dataset_write.release)
                if action == "correct":
                    # The worker may still be writing after the HTTP client disconnects.
                    correction = asyncio.create_task(asyncio.to_thread(_review, action, body))
                    activity = reservation.pop_all()

                    def finish_correction(task):
                        activity.close()
                        if not task.cancelled():
                            # Observe errors even if the request was cancelled while writing.
                            task.exception()

                    correction.add_done_callback(finish_correction)
                    result = await asyncio.shield(correction)
                else:
                    options = settings(body.get("options"))
                    if options["device"] == "auto":
                        from ...core.llm.device import resolve_requested_device

                        if resolve_requested_device("default").type != "cuda":
                            options["device"] = "cpu"
                    if not reservation.enter_context(model_activity_if_idle()):
                        return web.json_response({"error": "Smart LM is busy. Retry when idle."}, status=409)
                    model, root = await asyncio.to_thread(_location, body)
                    output = await asyncio.to_thread(_destination, body.get("name"))
                    _job = dict(state="running", id=uuid4().hex, name=output.name)
                    _task = asyncio.create_task(_run(_job, model, root, output, options))
                    # The task may be cancelled before its coroutine runs any cleanup.
                    activity = reservation.pop_all()
                    _task.add_done_callback(lambda _: activity.close())
                    result = dict(job=_job)
        else:
            raise ValueError("Unknown WD14 action.")
        return web.json_response(result)
    except (ValueError, TypeError) as exc:
        return web.json_response({"error": str(exc) if isinstance(exc, ValueError) else "Invalid selection."}, status=400)
    except (JsonStoreError, OSError, csv.Error):
        return web.json_response({"error": "Could not read or save WD14 data. Check files and permissions."}, status=400)
