# Third-party notices

The vendored Florence-2 compatibility implementation under `extern/florence2/` is derived from work copyright Microsoft and the Hugging Face team and is distributed under the Apache License 2.0. The source files retain their original notices.

The Nunchaku PuLID loader and apply nodes adapt [ComfyUI-nunchaku](https://github.com/mit-han-lab/ComfyUI-nunchaku) under the Apache License 2.0. RvTools uses its own FLUX branch handling. Nunchaku, InsightFace, FaceXLib and their weights are distributed separately.

The [ComfyUI-sol-attn 0.6.7 continuation](https://github.com/r-vage/ComfyUI-sol-attn/tree/69d2e4009313e5cc3a1a70ab092ed6bb54fd5cd3) by r-vage builds on Saganaki22 (drbaph) and contributors' original ComfyUI integration. The attention method and Triton reference kernels in `extern/sol_kernel/` derive from NVIDIA and the [Sol-Attn authors](https://arxiv.org/abs/2607.24027) via [NVlabs/Sana Sol-Engine](https://github.com/NVlabs/Sana/tree/sol-engine) under [Apache 2.0](LICENSE). The continuation includes strided access, residual INT8, conditioning protection and MiniMax H3 fusion. RvTools adapts registration, dispatch, logging, plotting and host integration. Triton and optional SageAttention are separate dependencies.

The [experimental text patch](core/models/sol_attention/text_modulation.py) adapts [xmarre's ComfyUI-DiffAid-Patches](https://github.com/xmarre/ComfyUI-DiffAid-Patches) under the [MIT license](licenses/DiffAid-Patches-MIT.txt), inspired by [Li et al., Diff-Aid](https://arxiv.org/abs/2602.13585). It contains no pretrained Aid network.

RvTools integrates with independently distributed projects including Transformers, Hugging Face Hub, ModelScope, llama.cpp, vLLM, SGLang, Ollama, Ultralytics, ONNX Runtime, and ComfyUI. Those projects remain subject to their own licenses and terms. Docker images are not redistributed by this repository. The runtime resolves the qualified immutable vendor image references in its image policy.

See [NOTICE](NOTICE), [license texts](licenses/), font licenses in [fonts](fonts/) and source headers in [extern](extern/) for additional attributions.
