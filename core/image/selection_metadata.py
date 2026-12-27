# Match generation-data records to the original image order before selection.
from bisect import bisect_right
from itertools import accumulate

from .image_helpers import flatten_images


def _contexts(value):
    if isinstance(value, (list, tuple)):
        return [context for item in value for context in _contexts(item)]
    if value is None or isinstance(value, dict):
        return [value]
    raise TypeError("IO Slice & Dice: generation-data pipes must be dictionaries.")


def _embedded_count(context):
    if not context:
        return 0
    media = context.get("images")
    return len(flatten_images(context.get("image") if media is None else media))


class SampleSelection:
    """Map all fields to the same original sample order before reordering or repeating picks."""

    def __init__(self, indices, images, latent_sizes, pipe, metadata_size):
        self.indices = indices
        self.contexts = _contexts(pipe)
        groups = images if isinstance(images, (list, tuple)) else [images]
        sizes = [len(flatten_images(group)) for group in groups]
        image_count = sum(sizes)
        total = image_count or sum(latent_sizes)
        self.boundaries = {}
        # A combined batch can lose its original boundaries. Recover them
        # from matching latent batches or images embedded in the PIPEs.
        for counts in (sizes, latent_sizes):
            if counts and all(counts) and sum(counts) == total:
                self.boundaries.setdefault(len(counts), list(accumulate(counts)))

        records = len(self.contexts)
        if records > 1 and records != total and records not in self.boundaries:
            counts = [_embedded_count(context) for context in self.contexts]
            if any(counts):
                if not all(counts):
                    raise ValueError("IO Slice & Dice: generation-data pipes contain incomplete batch information.")
                if total and sum(counts) != total:
                    raise ValueError("IO Slice & Dice: generation-data pipes describe a different image count.")
                total = sum(counts)
                self.boundaries[records] = list(accumulate(counts))

        self.total = total or max(metadata_size, records if records > 1 else 0)
        if any(type(index) is not int or index < 0 for index in indices):
            raise ValueError("IO Slice & Dice: selection indices must be non-negative integers.")
        if self.total and any(index >= self.total for index in indices):
            kind = "image" if image_count else "sample"
            raise ValueError(
                f"IO Slice & Dice: selection exceeds the original {kind} count. Connect the full source before selection."
            )

    def pick(self, items):
        if not items:
            return None
        count = len(items)
        if count == 1:
            return items * len(self.indices)
        if count == self.total:
            return [items[i] for i in self.indices]
        if count in self.boundaries:
            ends = self.boundaries[count]
            return [items[bisect_right(ends, i)] for i in self.indices]
        # Uniform expansion is meaningful only for complete, equal groups.
        factor, remainder = divmod(self.total, count)
        if not factor or remainder:
            raise ValueError(
                f"IO Slice & Dice: cannot match {count} entries to {self.total} samples. "
                "Connect one entry per image or per source batch."
            )
        return [items[i // factor] for i in self.indices]

    def generation_pipes(self):
        if not any(context is not None for context in self.contexts):
            return [None]
        return [dict(context) if context is not None else None for context in self.pick(self.contexts)]


def select_generation_pipes(pipe, indices, images=None):
    """Select independent generation records without requiring the slicer node."""
    return SampleSelection(indices, images, latent_sizes=(), pipe=pipe, metadata_size=0).generation_pipes()
