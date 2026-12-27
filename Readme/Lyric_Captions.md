# Transcription and lyric captions

[Install RvTools](../README.md#install)　/　[Whisper files](#setup)　/　[Qwen3 timing](#optional-qwen3-word-timing)　/　[Caption preview](#preview-a-caption)　/　[Troubleshooting](#troubleshooting)

Use **Whisper large-v3** to turn a recording into text, subtitles and timed words. Add **Qwen3 ForcedAligner** if you want a second estimate of when each word starts and ends. It uses the existing words, so correct any recognition mistakes before judging the timing.

## Setup

Install the [main requirements](../README.md#install) in ComfyUI’s Python environment. They include Stable-ts, faster-whisper, Transformers and Hugging Face Hub. There is no separate Qwen requirements file or Smart LM task to configure.

### Get the five Whisper files

RvTools loads the CTranslate2 conversion of [Systran/faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3/tree/edaa852ec7e145841d8ffdb056a99866b5f0a478) from disk. Use the linked revision for all five files, about 3.1 GB in total. Other conversions and Turbo weights fail verification.

1. Create `whisper/large-v3/` inside ComfyUI’s active models folder. The default is `ComfyUI/models/whisper/large-v3/`.
2. Use the [one-command download](../README.md#install-whisper-manually) or the file links below. In your browser, choose **Download** on each file page to keep the original bytes. For an offline machine, copy the five files into the same folder structure.
3. Check that `model.bin` sits directly beside the four JSON files, with no extra repository subfolder. RvTools verifies them when you run transcription. An existing set from the same revision can stay in place.

| Download from the pinned revision | What it contains |
|---|---|
| [model.bin](https://huggingface.co/Systran/faster-whisper-large-v3/blob/edaa852ec7e145841d8ffdb056a99866b5f0a478/model.bin) | Model weights |
| [config.json](https://huggingface.co/Systran/faster-whisper-large-v3/blob/edaa852ec7e145841d8ffdb056a99866b5f0a478/config.json) | Model settings |
| [tokenizer.json](https://huggingface.co/Systran/faster-whisper-large-v3/blob/edaa852ec7e145841d8ffdb056a99866b5f0a478/tokenizer.json) | Text tokenizer |
| [vocabulary.json](https://huggingface.co/Systran/faster-whisper-large-v3/blob/edaa852ec7e145841d8ffdb056a99866b5f0a478/vocabulary.json) | Vocabulary |
| [preprocessor_config.json](https://huggingface.co/Systran/faster-whisper-large-v3/blob/edaa852ec7e145841d8ffdb056a99866b5f0a478/preprocessor_config.json) | Audio preprocessing settings |

## Transcribe a short recording

[![Transcribe Audio with the device, language, word timing and outputs marked](images/controls/transcribe-audio.webp)](panels/Audio.md#transcribe-audio)

1. In **Load Audio**, choose a few seconds of clear speech. Connect its `audio` output to `audio` on **Transcribe Audio**. The excerpt starts at zero for all timestamps.
2. Leave **Word timing** on **Whisper**. Use **Auto** for language or choose the spoken language, such as `en` or `de`. **Default** uses NVIDIA CUDA for Whisper when supported and CPU otherwise. Choose **CPU** to force a CPU run.
3. Click **Run** and check the transcript on the node. Connect any of these outputs to **Show Any** for a closer look.

| Output | What to check |
|---|---|
| `transcript` | Read the words before working on their timing. |
| `timing_json` | Compare the start and end times of a few words with the recording. |
| `srt` | Check subtitle text and time ranges for the excerpt. |
| `report` | Inspect the language decision, warnings, timing coverage and any Qwen3 comparison. |

For a song, you can connect an isolated vocal track to `vocals` and keep the original mix on `audio`. Both tracks must start together and match in duration within 50 ms. Trim both to the same excerpt.

## Optional Qwen3 word timing

Choose **Word timing** in **Transcribe Audio** or open **Alignment & timing** in **Render Lyric Captions (Pipe)**. For a first comparison, choose one of those nodes. If you have edited the words, compare in the renderer so Qwen3 uses the corrected lyrics.

| Word timing | Result |
|---|---|
| **Whisper** | Keeps the base timing. This is the default and skips the Qwen3 download. |
| **Qwen3 · compare only** | Keeps the base timing and adds estimates to `report` under `word_timing.phrases`. Check `disagreements` for word starts that differ by at least 0.5 seconds. |
| **Qwen3** | Applies valid phrase timings. Incomplete or invalid estimates leave the original phrase timing in place. |

**First run.** With a supported language and timed phrases, either Qwen3 mode downloads missing files from the [pinned Qwen3-ForcedAligner-0.6B-hf revision](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B-hf/tree/c07281df297b9905d24a508279258cccf987a064). Allow about 1.85 GB in `ComfyUI/models/qwen3_forced_aligner/Qwen3-ForcedAligner-0.6B-hf/`. RvTools verifies and reuses the local files. If a transfer stops, queue again to fetch the remaining files.

**Languages.** Qwen3 supports Cantonese, Chinese, English, French, German, Italian, Japanese, Korean, Portuguese, Russian and Spanish. For other languages, keep **Whisper** selected. Japanese and Korean each need one additional package. Run only the matching command, then restart ComfyUI.

| Language | Standard environment | Windows portable, from the portable folder |
|---|---|---|
| Japanese | `python -m pip install nagisa` | `.\python_embeded\python.exe -s -m pip install nagisa` |
| Korean | `python -m pip install soynlp` | `.\python_embeded\python.exe -s -m pip install soynlp` |

### Prepare Qwen3 offline

On a connected machine with the [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/guides/download), run the following command in a working directory of your choice. Copy the resulting `qwen3_forced_aligner` folder, including its contents, into the offline machine’s `ComfyUI/models/`. You can also download the six named files from the pinned revision above.

```sh
hf download Qwen/Qwen3-ForcedAligner-0.6B-hf model.safetensors config.json processor_config.json tokenizer_config.json tokenizer.json chat_template.jinja --revision c07281df297b9905d24a508279258cccf987a064 --local-dir models/qwen3_forced_aligner/Qwen3-ForcedAligner-0.6B-hf
```

The expected path ends in `models/qwen3_forced_aligner/Qwen3-ForcedAligner-0.6B-hf/model.safetensors`. Keep Whisper’s `config.json` and `tokenizer.json` in the Whisper folder.

## Preview a caption

You can check the words and timing against a solid background before rendering any footage.

1. Send the **same audio** used for transcription to **IO Lyric Captions → audio**. Connect `transcript` to `lyrics` and `timing_json` to `timing`. Leave `background` empty.
2. Connect `pipe` to [Render Lyric Captions (Pipe)](panels/Audio.md#render-lyric-captions-pipe) and its returned `pipe` to a second **IO Lyric Captions**. If you trimmed in Load Audio, keep **Trim start** at zero here.
3. Connect the second node’s `video` to **Preview Video → images / video**. Press **Run** and listen to the opening and final phrases. Check a sustained note or repeated line before accepting new word times.
4. To change words, supply the complete edited text to `corrected_lyrics` on the first IO node. Leave `corrected_timing` empty to realign edits. To set times yourself, supply matching full-length timing JSON to `corrected_timing`. This takes priority over both models in the renderer.

For finished footage, send `caption_review` from the second IO node to **Apply Reviewed Lyric Captions** and connect the video to `footage`. [See the media walkthrough](tours/Media.md#check-a-line-of-captions).

## Troubleshooting

| Symptom | First check |
|---|---|
| Missing large-v3 files | Check the active models folder and all five filenames. Installing the Python packages alone leaves the Whisper folder empty. |
| Unverified artifact | Download the named file again from the exact revision linked above. Check for a saved web page, incomplete transfer or a JSON file from the other model. |
| `hf` is unavailable | Use the file links or run the command in the environment where you installed Hugging Face Hub. |
| Qwen3 fails to download | Check the connection, free space and write access to the models directory. For a disconnected host, [prepare the files offline](#prepare-qwen3-offline). |
| No useful words or wrong language | Try a clearer excerpt or isolated vocals and choose the language explicitly. |
| No change after a comparison | **Compare only** keeps the timestamps. Read the report for rejected phrases. Also check for a manual `corrected_timing` override on the renderer. |
| Font or glyph error | Add a matching TTF or OTF to `models/fonts/` and select it. Caption rendering also needs Pillow with RAQM. Check with `python -c "from PIL import features; print(features.check('raqm'))"` in ComfyUI’s environment. |

[↑ Setup](#setup)　·　[Audio controls](panels/Audio.md)　·　[Audio and caption wiring](Workflows.md#audio-and-captions)
