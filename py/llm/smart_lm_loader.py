"""Smart LM Loader V3 entry point and support for connected Creator workflows."""
from comfy_api.latest import io

from ...core.image.image_helpers import unwrap_value as _unwrap_scalar
from ...core.llm.smart_lm_engine import (
    SmartLMEngine,
    _generate_with_h3_recovery as _generate_with_h3_recovery,
    _generate_with_task_contract as _generate_with_task_contract,
)


class LoaderSmartModelLoaderLm(SmartLMEngine, io.ComfyNode):
    standalone = True

    @classmethod
    def execute(cls, configuration, **inputs):
        from ...core.video.creator_writer import Writer

        request = _unwrap_scalar(inputs.get("pipe_opt"), None)
        execute = super().execute
        if isinstance(request, Writer):
            return request.run(lambda pipe: execute(configuration, **{**inputs, "pipe_opt": [pipe]}))
        return execute(configuration, **inputs)
