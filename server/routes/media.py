# Video playlist, media uploads, audio recording and playback.

import asyncio
import os
import re
import secrets
import sys
import threading
from functools import lru_cache

# Prevent shadowing of ComfyUI's top-level utils package by comfy/utils.py when nodes.py has been imported first.
if "utils" not in sys.modules:
    try:
        import utils  # type: ignore  # noqa: F401
    except ImportError:
        pass

import folder_paths  # type: ignore
from aiohttp import web  # type: ignore
from server import PromptServer  # type: ignore

from ...core.runtime.logger import log
from ...core.video.media_upload import VIDEO_EXTENSIONS, media_subfolder, save_input_media, valid_upload_name
from ...core.security.request_security import global_mutation_denial, read_json_object_request

_AUDIO_SLICE_SEMAPHORE = asyncio.Semaphore(2)


async def _upload_media(request, kind):
    denial = global_mutation_denial(request)
    if denial is not None:
        return denial
    try:
        # aiohttp spools large files and enforces the configured server limit.
        field = (await request.post()).get(kind)
        if not isinstance(field, web.FileField) or not valid_upload_name(field.filename):
            return web.json_response({"error": f"Invalid {kind} filename"}, status=400)
        if kind == "video" and os.path.splitext(field.filename)[1].lower() not in VIDEO_EXTENSIONS:
            return web.json_response({"error": "Unsupported video format"}, status=400)
        if kind == "audio" and not media_subfolder(field.filename):
            return web.json_response({"error": "Unsupported audio or video format"}, status=400)
        root = folder_paths.get_input_directory()
        path, reused = await asyncio.to_thread(save_input_media, root, field.filename, field.file)
    except web.HTTPRequestEntityTooLarge:
        return web.json_response({"error": "File exceeds the server upload limit"}, status=413)
    except ValueError:
        return web.json_response({"error": f"Invalid or empty {kind} upload"}, status=400)
    except OSError as error:
        log.error("MediaUpload", f"Could not save uploaded {kind}: {error}")
        return web.json_response({"error": f"Could not save uploaded {kind}"}, status=500)

    subfolder, _, name = path.rpartition("/")
    manager = getattr(PromptServer.instance, "asset_manager", None)
    if manager is not None:
        await asyncio.to_thread(
            manager.register_upload,
            abs_path=os.path.join(root, *path.split("/")),
            name=name,
            upload_type="input",
            subfolder=subfolder,
            content_written=not reused,
        )
    return web.json_response({"type": "input", "subfolder": subfolder, "name": name, "reused": reused})


class LoadVideoEndpoints:
    # File browsing/probes are read-only. Explicit previews own bounded temporary
    # artifacts and cancellation events, never a persistent server-side playlist.
    def __init__(self):
        from ...core.security.request_security import same_origin_browser_request
        from ...core.video.video_helpers import preview_video_file
        from ...core.video.video_loader import (
            file_version,
            load_playlist,
            probe_video,
            resolve_video_file,
            video_thumbnail,
        )
        from ...core.video.video_timing import media_cancellation, media_progress_callback

        routes = PromptServer.instance.routes
        workers = asyncio.Semaphore(2)
        jobs = {}
        running = set()

        @lru_cache(maxsize=64)
        def thumbnail(path, version):
            return video_thumbnail(path)

        @lru_cache(maxsize=64)
        def probe(path, version):
            return probe_video(path, allow_alpha=True)

        def reference(request):
            return {
                name: request.query.get(name, default)
                for name, default in (("type", "input"), ("subfolder", ""), ("filename", ""))
            }

        def discard(identity):
            job = jobs.pop(identity, None)
            if job:
                job["cancel"].set()
                job.pop("video", None)
                job["expiry"].cancel()

        @routes.post("/rvtools/load_video/upload")
        async def video_upload(request):
            return await _upload_media(request, "video")

        @routes.post("/rvtools/video_studio/upload")
        async def studio_upload(request):
            from ...core.video.studio_project import upload

            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await request.post()
                field = data.get("file")
                if not isinstance(field, web.FileField):
                    raise ValueError("Missing Studio source.")
                async with workers:
                    path = await asyncio.to_thread(upload, data.get("directory"), data.get("kind"),
                                                   field.filename, field.file)
                return web.json_response({"file": path})
            except web.HTTPRequestEntityTooLarge:
                return web.json_response({"error": "File exceeds the server upload limit"}, status=413)
            except ValueError as error:
                return web.json_response({"error": str(error)}, status=400)
            except OSError:
                return web.json_response({"error": "Could not save this project source."}, status=500)

        @routes.get("/rvtools/load_video/list")
        async def video_list(request):
            source = request.query.get("type", "input")
            if source not in ("input", "output"):
                return web.json_response({"error": "Invalid video folder"}, status=400)

            def list_files():
                root = folder_paths.get_input_directory() if source == "input" else folder_paths.get_output_directory()
                result = []
                for directory, _subdirs, filenames in os.walk(root, followlinks=False):
                    for filename in filenames:
                        if os.path.splitext(filename)[1].lower() not in VIDEO_EXTENSIONS:
                            continue
                        subfolder = os.path.relpath(directory, root).replace(os.sep, "/")
                        ref = {"type": source, "subfolder": "" if subfolder == "." else subfolder, "filename": filename}
                        try:
                            path = resolve_video_file(ref)
                            version, size = file_version(path)
                        except (ValueError, OSError):
                            continue
                        result.append({**ref, "modified": version // 1000000, "size": size})
                        if len(result) >= 10000:
                            return result, True
                return result, False

            async with workers:
                files, truncated = await asyncio.to_thread(list_files)
            files.sort(key=lambda item: (item["subfolder"], item["filename"].casefold()))
            return web.json_response({"files": files, "truncated": truncated})

        @routes.get("/rvtools/load_video/probe")
        async def video_probe(request):
            try:
                ref = reference(request)
                path = resolve_video_file(ref)
                version = file_version(path)
                async with workers:
                    result = await asyncio.to_thread(probe, path, version)
                # ComfyUI's /view endpoint needs the actual location of a moved input.
                if ref["type"] == "input" and not ref["subfolder"]:
                    root = os.path.realpath(folder_paths.get_input_directory())
                    if os.path.dirname(path) == os.path.join(root, "videos"):
                        result = {**result, "input_subfolder": "videos"}
                return web.json_response(result)
            except (ValueError, OSError) as error:
                return web.json_response({"error": str(error)}, status=422)
            except Exception as error:  # noqa: BLE001 - media boundary
                return web.json_response({"error": f"Cannot probe video ({type(error).__name__})"}, status=422)

        @routes.get("/rvtools/load_video/thumbnail")
        async def video_poster(request):
            try:
                path = resolve_video_file(reference(request))
                version = file_version(path)
                etag = f'"{version[0]}-{version[1]}"'
                if request.headers.get("If-None-Match") == etag:
                    return web.Response(status=304, headers={"ETag": etag})
                async with workers:
                    data = await asyncio.to_thread(thumbnail, path, version)
                return web.Response(
                    body=data,
                    content_type="image/webp",
                    headers={"ETag": etag, "Cache-Control": "private, max-age=0, must-revalidate"},
                )
            except Exception as error:  # noqa: BLE001 - media boundary
                return web.json_response({"error": f"Poster unavailable ({type(error).__name__})"}, status=422)

        async def render(identity, payload):
            job = jobs.get(identity)
            if job is None:
                return

            def process():
                token = media_cancellation.set(job["cancel"])
                progress_token = media_progress_callback.set(lambda progress: job.update(progress=progress))
                try:
                    return load_playlist(
                        payload["playlist"],
                        **{
                            name: payload[name]
                            for name in (
                                "width",
                                "height",
                                "fit",
                                "timing_mode",
                                "fps",
                                "blend_mode",
                                "blend_duration",
                                "style",
                                "style_strength",
                                "style_period",
                            )
                            if name in payload
                        },
                    )[0]
                finally:
                    media_progress_callback.reset(progress_token)
                    media_cancellation.reset(token)

            try:
                async with workers:
                    if job["cancel"].is_set():
                        return
                    video = await asyncio.to_thread(process)
                if identity in jobs and not job["cancel"].is_set():
                    job.update(video=video, result=preview_video_file(video)[1], status="complete")
            except Exception as error:  # noqa: BLE001 - job boundary
                job.update(status="error", error=str(error))
            finally:
                job.pop("task", None)

        @routes.post("/rvtools/load_video/preview")
        async def create_video_preview(request):
            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin preview request rejected"}, status=403)
            payload = await read_json_object_request(request, max_bytes=262144)
            if not isinstance(payload.get("playlist"), str):
                return web.json_response({"error": "playlist is required"}, status=400)
            if len(jobs) >= 8:
                return web.json_response(
                    {"error": "Preview limit reached; cancel or close an existing preview"}, status=429
                )
            identity = secrets.token_urlsafe(24)
            jobs[identity] = {
                "status": "running",
                "cancel": threading.Event(),
                "expiry": asyncio.get_running_loop().call_later(1800, discard, identity),
            }
            task = asyncio.create_task(render(identity, payload))
            jobs[identity]["task"] = task
            running.add(task)
            task.add_done_callback(running.discard)
            return web.json_response({"id": identity, "status": "running"})

        @routes.get("/rvtools/load_video/preview/{identity}")
        async def get_video_preview(request):
            job = jobs.get(request.match_info["identity"])
            if job is None:
                return web.json_response({"error": "Preview expired"}, status=404)
            return web.json_response(
                {key: job[key] for key in ("status", "result", "error", "progress") if key in job},
                headers={"Cache-Control": "no-store"},
            )

        @routes.delete("/rvtools/load_video/preview/{identity}")
        async def cancel_video_preview(request):
            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin preview request rejected"}, status=403)
            discard(request.match_info["identity"])
            return web.json_response({"success": True})

        async def cleanup(_app):
            for identity in list(jobs):
                discard(identity)
            if running:
                await asyncio.gather(*list(running), return_exceptions=True)

        server_app = getattr(PromptServer.instance, "app", None)
        if server_app is not None:
            server_app.on_cleanup.append(cleanup)


class SystemAudioRecorderEndpoints:
    # Secure lifecycle endpoints for the process-wide system-output recorder.

    def __init__(self):
        from ...core.audio.system_audio import SystemAudioError, system_audio_recorder

        self._error_type = SystemAudioError
        self._recorder = system_audio_recorder
        self._register_endpoints()

    @staticmethod
    def _error_response(error) -> web.Response:
        return web.json_response({"success": False, "error": str(error)}, status=error.status)

    def _required(self, data, *names):
        missing = [name for name in names if name not in data]
        if missing:
            raise self._error_type(f"Missing required recorder field(s): {', '.join(missing)}.")

    def _register_endpoints(self):
        @PromptServer.instance.routes.get("/rvtools/system_audio/devices")
        async def get_devices(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                result = await asyncio.to_thread(self._recorder.list_devices)
                return web.json_response({"success": True, **result})
            except self._error_type as error:
                return self._error_response(error)
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "SystemAudioRecorder",
                    f"Device enumeration failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"success": False, "error": "Could not enumerate audio devices."},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/system_audio/start")
        async def start_recording(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await read_json_object_request(request, max_bytes=4096)
                self._required(
                    data,
                    "node_id",
                    "filename_prefix",
                    "format",
                    "mp3_bitrate",
                    "output_device",
                    "strip_start_silence",
                    "silence_threshold_db",
                )
                result = await asyncio.to_thread(
                    self._recorder.start,
                    node_id=data["node_id"],
                    filename_prefix=data["filename_prefix"],
                    output_format=data["format"],
                    bitrate=data["mp3_bitrate"],
                    device_id=data["output_device"],
                    strip_start_silence=data["strip_start_silence"],
                    silence_threshold_db=data["silence_threshold_db"],
                )
                return web.json_response(result)
            except web.HTTPException:
                raise
            except self._error_type as error:
                return self._error_response(error)
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "SystemAudioRecorder",
                    f"Start failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"success": False, "error": "Could not start system audio capture."},
                    status=500,
                )

        async def _token_operation(request, operation):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await read_json_object_request(request, max_bytes=4096)
                self._required(data, "node_id", "token")
                result = await asyncio.to_thread(
                    operation,
                    node_id=data["node_id"],
                    token=data["token"],
                )
                return web.json_response(result)
            except web.HTTPException:
                raise
            except self._error_type as error:
                return self._error_response(error)
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "SystemAudioRecorder",
                    f"Lifecycle operation failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"success": False, "error": "Recorder operation failed."},
                    status=500,
                )

        async def _processing_operation(request, operation):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await read_json_object_request(request, max_bytes=4096)
                self._required(
                    data,
                    "node_id",
                    "token",
                    "filename_prefix",
                    "format",
                    "mp3_bitrate",
                    "strip_start_silence",
                    "silence_threshold_db",
                )
                result = await asyncio.to_thread(
                    operation,
                    node_id=data["node_id"],
                    token=data["token"],
                    filename_prefix=data["filename_prefix"],
                    output_format=data["format"],
                    bitrate=data["mp3_bitrate"],
                    strip_start_silence=data["strip_start_silence"],
                    silence_threshold_db=data["silence_threshold_db"],
                )
                return web.json_response(result)
            except web.HTTPException:
                raise
            except self._error_type as error:
                return self._error_response(error)
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "SystemAudioRecorder",
                    f"Processing operation failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"success": False, "error": "Recorder processing failed."},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/system_audio/stop")
        async def stop_recording(request):
            return await _processing_operation(request, self._recorder.stop)

        @PromptServer.instance.routes.post("/rvtools/system_audio/reprocess")
        async def reprocess_recording(request):
            return await _processing_operation(request, self._recorder.reprocess)

        @PromptServer.instance.routes.post("/rvtools/system_audio/abort")
        async def abort_recording(request):
            return await _token_operation(request, self._recorder.abort)

        @PromptServer.instance.routes.post("/rvtools/system_audio/status")
        async def recording_status(request):
            return await _token_operation(request, self._recorder.status)

        @PromptServer.instance.routes.post("/rvtools/system_audio/release")
        async def release_recording(request):
            return await _token_operation(request, self._recorder.release)


class AudioSliceEndpoints:
    # REST endpoints for serving sliced audio segments.
    #
    # GET /rvtools/audio_slice
    #   Query: filename=str, start_time=float, duration=float
    #   → Returns the dynamically sliced audio file in WAV format.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):
        @PromptServer.instance.routes.post("/rvtools/audio/upload")
        async def audio_upload(request):
            return await _upload_media(request, "audio")

        @PromptServer.instance.routes.get("/rvtools/audio/files")
        async def get_audio_files(request):
            from ...core.audio.audio_loading import audio_files

            return web.json_response({"files": await asyncio.to_thread(audio_files)})

        @PromptServer.instance.routes.get("/rvtools/audio_slice")
        async def get_audio_slice(request):
            try:
                params = request.query
                filename = params.get("filename", "")
                if not filename:
                    return web.Response(text="filename parameter required", status=400)

                try:
                    from ...core.audio.audio_loading import audio_file_path

                    audio_path = audio_file_path(filename)
                except Exception as e:  # noqa: BLE001 - per-slice isolation
                    return web.Response(text=f"Invalid file path: {e}", status=400)

                if not os.path.isfile(audio_path):
                    return web.Response(text=f"File not found: {filename}", status=404)

                try:
                    start_time = float(params.get("start_time", 0.0))
                    duration = float(params.get("duration", 0.0))
                except ValueError:
                    return web.Response(text="Invalid start_time or duration parameter", status=400)

                from ...core.audio.audio import load_audio_file

                def _decode_and_encode_audio() -> bytes:
                    import io as python_io
                    import wave

                    import torch  # type: ignore

                    waveform, sample_rate = load_audio_file(
                        audio_path,
                        start_time=start_time,
                        duration=duration,
                    )

                    # waveform shape: [channels, samples], [samples], or
                    # [1, channels, samples]
                    if waveform.ndim == 3:
                        waveform = waveform[0]

                    waveform = torch.clamp(waveform, -1.0, 1.0)
                    int_waveform = (waveform * 32767.0).to(torch.int16)

                    if int_waveform.ndim == 2:
                        int_waveform = int_waveform.t()
                        num_channels = int_waveform.shape[1]
                    else:
                        num_channels = 1

                    pcm_data = int_waveform.cpu().numpy().tobytes()
                    buf = python_io.BytesIO()
                    with wave.open(buf, "wb") as wav_file:
                        wav_file.setnchannels(num_channels)
                        wav_file.setsampwidth(2)
                        wav_file.setframerate(sample_rate)
                        wav_file.writeframes(pcm_data)
                    return buf.getvalue()

                async with _AUDIO_SLICE_SEMAPHORE:
                    wav_bytes = await asyncio.to_thread(_decode_and_encode_audio)

                return web.Response(
                    body=wav_bytes,
                    content_type="audio/wav",
                    headers={
                        "Accept-Ranges": "bytes",
                        "Cache-Control": "no-cache",
                    },
                )
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("AudioSlice", f"Error slicing audio: {e}")
                return web.Response(text=str(e), status=500)


class VideoGuidanceEndpoints:
    # Read, preview and save the H3 source-guidance template.

    def __init__(self):
        from ...core.video import h3_guidance_template
        from ...core.storage.json_store import JsonStoreError
        from ...core.security.request_security import same_origin_browser_request

        async def respond(operation, *args):
            try:
                result = await asyncio.to_thread(operation, *args)
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except h3_guidance_template.TemplateConflict as error:
                return web.json_response({"error": str(error)}, status=409)
            except FileNotFoundError as error:
                return web.json_response({"error": str(error)}, status=404)
            except (TypeError, ValueError) as error:
                return web.json_response({"error": str(error)}, status=400)
            except (OSError, JsonStoreError):
                return web.json_response({"error": "Could not access the video guidance template."}, status=500)

        @PromptServer.instance.routes.get("/rvtools/video/source-guidance/template")
        async def h3_prompt_template(_request):
            return await respond(h3_guidance_template.editor_document)

        @PromptServer.instance.routes.post("/rvtools/video/source-guidance/template/preview")
        async def preview_h3_prompt_template(request):
            from ...core.video.minimax_h3_prompts import preview_reference_prompt

            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin preview request rejected."}, status=403)
            data = await read_json_object_request(request, max_bytes=96 * 1024)
            if set(data) != {"template", "guide", "pictured", "audio", "shot_text"}:
                return web.json_response({"error": "Expected a draft template and its preview inputs."}, status=400)
            return await respond(preview_reference_prompt, data["template"], data["guide"],
                                 data["pictured"], data["audio"], data["shot_text"])

        @PromptServer.instance.routes.post("/rvtools/video/source-guidance/template")
        async def save_h3_prompt_template(request):
            denied = global_mutation_denial(request)
            if denied is not None:
                return denied
            data = await read_json_object_request(request)
            if set(data) != {"template", "revision"}:
                return web.json_response({"error": "Expected the H3 prompt template and its revision."}, status=400)
            return await respond(h3_guidance_template.save_template, data["template"], data["revision"])


class VideoRunPromptEndpoints:
    def __init__(self):
        @PromptServer.instance.routes.post("/rvtools/video_run/report")
        async def preview_report(request):
            import asyncio

            from ...core.storage.json_store import JsonStoreError
            from ...core.security.request_security import same_origin_browser_request
            from ...core.video.video_run_history import selected_run_path
            from ...core.video.video_run_report import preview_run_report

            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin report request rejected"}, status=403)
            payload = await read_json_object_request(request, max_bytes=8192)
            try:
                path = selected_run_path(payload.get("saved_run"), payload.get("backup"))
                report = await asyncio.to_thread(preview_run_report, path)
                return web.json_response({"report": report}, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError, KeyError, TypeError, JsonStoreError):
                return web.json_response({"error": "Could not read the selected saved run report."}, status=400)

        @PromptServer.instance.routes.post("/rvtools/video_run/prompts")
        async def read_part_prompts(request):
            import asyncio

            from ...core.security.request_security import same_origin_browser_request
            from ...core.video.video_part_prompts import prompt_catalog
            from ...core.video.video_run_history import selected_run_path

            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin prompt request rejected"}, status=403)
            payload = await read_json_object_request(request, max_bytes=8192)
            selected = payload.get("saved_run")
            if not isinstance(selected, str) or not selected or len(selected) > 4096:
                return web.json_response({"error": "Select a saved run first."}, status=400)
            try:
                path = selected_run_path(selected, payload.get("backup"))
                result = await asyncio.to_thread(prompt_catalog, path)
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError, KeyError, TypeError) as error:
                return web.json_response({"error": str(error)}, status=400)

        @PromptServer.instance.routes.post("/rvtools/video_run/backups")
        async def read_backups(request):
            import asyncio

            from ...core.security.request_security import same_origin_browser_request
            from ...core.video.video_run_history import backup_catalog

            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin backup request rejected"}, status=403)
            payload = await read_json_object_request(request, max_bytes=8192)
            try:
                result = await asyncio.to_thread(backup_catalog, payload.get("saved_run"))
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError, KeyError, TypeError) as error:
                return web.json_response({"error": str(error)}, status=400)

        @PromptServer.instance.routes.post("/rvtools/video_run/restore")
        async def restore_run_backup(request):
            import asyncio

            from ...core.video.video_run_history import restore_backup

            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            payload = await read_json_object_request(request, max_bytes=8192)
            try:
                result = await asyncio.to_thread(restore_backup, payload.get("saved_run"),
                                                payload.get("backup"), payload.get("revision"))
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError, KeyError, TypeError) as error:
                return web.json_response({"error": str(error)}, status=400)


class LoopEndpoints:
    def __init__(self):
        @PromptServer.instance.routes.post("/rvtools/loop/stop")
        async def stop_loop(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            payload = await read_json_object_request(request, max_bytes=1024)
            token, prompt_id = payload.get("token"), payload.get("prompt_id")
            if (not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{32}", token)
                    or not isinstance(prompt_id, str) or not 1 <= len(prompt_id) <= 256):
                return web.json_response({"error": "A current loop token and prompt_id are required."}, status=400)
            from ...core.runtime.loop import request_stop

            if not request_stop(token, prompt_id):
                return web.json_response({"error": "This loop is no longer running."}, status=409)
            return web.json_response({"success": True})


def mark_timeline_outputs(request):
    """Include IMAGE demand in ComfyUI's input cache key, without changing the saved workflow."""
    from comfy_execution.graph_utils import is_link

    prompt = request.get("prompt")
    if not isinstance(prompt, dict):
        return request
    outputs = {key: node["inputs"] for key, node in prompt.items()
               if node.get("class_type") == "Load Image Timeline Outputs [RvTools]"}
    if outputs:
        consumers = {link[0] for node in prompt.values() for link in node.get("inputs", {}).values()
                     if is_link(link) and link[1] == 1}
        for key, inputs in outputs.items():
            if key in consumers:
                inputs.pop("_skip_images", None)
            else:
                inputs["_skip_images"] = True
    return request


def initialize_endpoints():
    PromptServer.instance.add_on_prompt_handler(mark_timeline_outputs)
    VideoGuidanceEndpoints()
    VideoRunPromptEndpoints()
    LoopEndpoints()
    LoadVideoEndpoints()
    SystemAudioRecorderEndpoints()
    AudioSliceEndpoints()
