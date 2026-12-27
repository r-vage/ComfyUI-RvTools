# Native GGUF text and vision adapter

[Home](../../README.md)　/　[Language and vision](../../Readme/tours/Vision.md)　/　[Source notice](NOTICE)　/　[License](LICENSE)

RvTools uses this adapter for native text generation with supported GGUF encoders and optional vision projectors. It registers no nodes or model folders. The implementation is vendored from City96 ComfyUI-GGUF via Smart Model Loader Nova. The [notice](NOTICE) identifies the source revision. The pack runs independently of both projects.

## Follow a model through the adapter

| Component | Responsibility |
|---|---|
| [Model discovery](../../core/llm/gguf_text_encoders.py) | Check supported layouts and file paths, match the companion projector and choose a cache identity. Only those selected paths reach the loader. |
| [Loader](loader.py) | Reconstruct the text mappings and tokenizer. Handle Qwen and Gemma projectors. Diffusion, T5 and Llama node loading stay outside this adapter. |
| [Operations](ops.py) and [dequantization](dequant.py) | Retain the upstream quantized operations. |
| [Patcher](patcher.py) | Isolate clone state and detach memory mappings on CPU. |

**Vision capability** comes from the original GGUF headers. Detection markers added for Qwen3-VL can exist without projector weights. Check the original file and matched projector when diagnosing missing vision support.

## Qwen3.5 details

- **Memory**　Native partial loading and unloading reserve space for prompts, images, the KV cache and casting. A larger request can offload additional weights from a cached model.
- **Mappings**　Dense models use hybrid attention and optional MTP mappings. [qwen35.py](qwen35.py) reverses llama.cpp's norm, decay, convolution and V-head transforms.
- **Quantization**　Whole encoded rows can be reordered directly. A K-quant block can span two heads, so output-projection columns move after dequantization. The permutation survives device moves and runs before weight patches.
- **Decoding**　Native fused decoding and logits require dense gate and convolution parameters and dense output heads.
- **Projectors**　A matched Qwen3.5 projector uses the Qwen3-VL-style tower without deepstack, with a dense position embedding and quantization-aware Conv3d.
