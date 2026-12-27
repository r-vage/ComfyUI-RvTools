from comfy_api.latest import io  # type: ignore

from ...core import CATEGORY
from ...core.image.batch_helpers import conditioning_samples, split_latent
from ...core.image.image_helpers import cat_and_fit_images, flatten_images, prepare_image_output
from ...core.runtime.logger import log
from ...core.image.selection_metadata import SampleSelection

_LOG_PREFIX = "PipeSlicer"


class PipeIoSliceDice(io.ComfyNode):
    # Slice and dice any connected inputs based on incoming indices.

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Pipe Slicer & Dice [RvTools]",
            display_name="IO Slice & Dice",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value,
            description=(
                "Slice and dice any connected inputs (images, latents, conditionings, texts, filenames, generation-data pipes) "
                "based on the incoming list of indices. Also passes the indices downstream."
            ),
            inputs=[
                io.Custom("LIST").Input("indices", tooltip="Confirmed selected indices to slice by."),
                io.Image.Input("image", tooltip="Optional raw image batch.", optional=True),
                io.Image.Input("image_list", tooltip="Optional list of individual images.", optional=True),
                io.Latent.Input("latents", tooltip="Optional latent batch.", optional=True),
                io.Conditioning.Input("pos_cond", tooltip="Optional positive conditioning.", optional=True),
                io.Conditioning.Input("neg_cond", tooltip="Optional negative conditioning.", optional=True),
                io.String.Input("pos_txt", force_input=True, tooltip="Optional positive text.", optional=True),
                io.String.Input("neg_txt", force_input=True, tooltip="Optional negative text.", optional=True),
                io.String.Input("filenames", force_input=True, tooltip="Optional filename list.", optional=True),
                io.Custom("PIPE").Input(
                    "pipe",
                    optional=True,
                    tooltip="Original generation-data pipes in source image order. One per image or source batch; one pipe applies to all images. Connect the full image list so batch records map correctly.",
                ),
            ],
            outputs=[
                io.Custom("LIST").Output(
                    "indices",
                    tooltip="Passed-through selection indices.",
                ),
                io.Image.Output("image", tooltip="Sliced image batch [N,H,W,C]."),
                io.Image.Output("image_list", is_output_list=True, tooltip="Sliced list of individual images."),
                io.Latent.Output("latents", is_output_list=True, tooltip="Sliced latent batch."),
                io.Conditioning.Output("pos_cond", is_output_list=True, tooltip="Sliced positive conditioning."),
                io.Conditioning.Output("neg_cond", is_output_list=True, tooltip="Sliced negative conditioning."),
                io.String.Output("pos_txt", is_output_list=True, tooltip="Sliced positive text."),
                io.String.Output("neg_txt", is_output_list=True, tooltip="Sliced negative text."),
                io.String.Output("filenames", is_output_list=True, tooltip="Sliced filename list."),
                io.Custom("PIPE").Output(
                    "pipe",
                    is_output_list=True,
                    tooltip="Generation-data records in selected image order. Original PIPE fields remain intact; use image/image_list and latents outputs for selected media.",
                ),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(
        cls,
        indices,
        image=None,
        image_list=None,
        latents=None,
        pos_cond=None,
        neg_cond=None,
        pos_txt=None,
        neg_txt=None,
        filenames=None,
        pipe=None,
    ):
        def unwrap_indices(val):
            if isinstance(val, list):
                if len(val) == 1 and isinstance(val[0], (list, str)):
                    return val[0]
                return val
            return val

        def parse_indices(val):
            if val is None:
                return []
            if isinstance(val, list):
                flat = []

                def _flatten(x):
                    if isinstance(x, list):
                        for item in x:
                            _flatten(item)
                    else:
                        flat.append(x)

                _flatten(val)
                res = []
                for item in flat:
                    try:
                        res.append(int(item))
                    except (ValueError, TypeError):
                        pass
                return res
            if isinstance(val, int):
                return [val]
            if isinstance(val, float):
                return [int(val)]
            if isinstance(val, str):
                import json

                try:
                    parsed = json.loads(val)
                    if isinstance(parsed, list):
                        return parse_indices(parsed)
                except Exception:
                    pass
                res = []
                for part in val.replace("\n", ",").split(","):
                    try:
                        res.append(int(part.strip()))
                    except (ValueError, TypeError):
                        pass
                return res
            if hasattr(val, "tolist"):
                try:
                    lst = val.tolist()
                    return parse_indices(lst)
                except Exception:
                    pass
            return []

        def flatten_latents(lat):
            if lat is None:
                return None
            flat = []

            def _process(item):
                if isinstance(item, (list, tuple)):
                    for sub in item:
                        _process(sub)
                elif isinstance(item, dict) and "samples" in item:
                    flat.append(item)
                elif item is not None:
                    flat.append(item)

            _process(lat)
            return flat

        def flatten_texts(txt, preserve_empty=False):
            if txt is None:
                return None
            flat = []

            def _process(item):
                if isinstance(item, (list, tuple)):
                    for sub in item:
                        _process(sub)
                elif isinstance(item, str):
                    flat.append(item)
                elif item is None and preserve_empty:
                    flat.append("")
                elif item is not None:
                    flat.append(item)

            _process(txt)
            # A connected switch can supply [None] for an empty prompt. Keep a
            # blank entry so ComfyUI can map downstream nodes over the selection.
            if preserve_empty and not flat:
                return [""]
            return flat

        raw_indices = unwrap_indices(indices)
        parsed_indices = parse_indices(raw_indices)

        if not parsed_indices:
            log.msg(
                _LOG_PREFIX,
                "No valid indices found — passing empty/none outputs.",
            )
            return io.NodeOutput(parsed_indices, None, [None], [None], [None], [None], [None], [None], [None], [None])

        flat_images = flatten_images(image)
        flat_img_list = flatten_images(image_list)
        source = image_list if flat_img_list else image
        batches = [split_latent(latent) for latent in (flatten_latents(latents) or [])]
        individual_latents = [sample for batch in batches for sample in batch]
        positive = conditioning_samples(pos_cond)
        negative = conditioning_samples(neg_cond)
        prompts = flatten_texts(pos_txt, preserve_empty=True)
        negatives = flatten_texts(neg_txt, preserve_empty=True)
        names = flatten_texts(filenames, preserve_empty=True)
        metadata_size = max(len(items or []) for items in (positive, negative, prompts, negatives, names))
        selection = SampleSelection(parsed_indices, source, [len(batch) for batch in batches], pipe, metadata_size)
        select = selection.pick
        selected_pipes = selection.generation_pipes()

        sliced_image = cat_and_fit_images(select(flat_images), log_prefix=_LOG_PREFIX) if flat_images else None
        sliced_image_list = select(flat_img_list)

        # Cross-populate if only one of them is provided
        if sliced_image is not None and sliced_image_list is None:
            sliced_image_list = prepare_image_output(sliced_image, was_batch=False)
        elif sliced_image_list is not None and sliced_image is None:
            sliced_image = cat_and_fit_images(sliced_image_list, log_prefix=_LOG_PREFIX)

        return io.NodeOutput(
            parsed_indices,
            sliced_image,
            sliced_image_list or [None],
            select(individual_latents) or [None],
            select(positive) or [None],
            select(negative) or [None],
            select(prompts) or [None],
            select(negatives) or [None],
            select(names) or [None],
            selected_pipes,
        )
