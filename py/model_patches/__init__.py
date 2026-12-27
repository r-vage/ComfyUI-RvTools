"""Model patches that compose with the connected model's existing backend."""

from .sol_attention import (
    SolAttentionPatch,
    MiniMaxH3ChunkFeedForward,
    MiniMaxH3FusedModulation,
    MiniMaxH3MemoryEfficientSolAttentionPatch,
    MiniMaxH3ScheduledSolAttentionPatch,
    MiniMaxH3DiffAidTextModulation,
)

NODES = (
    SolAttentionPatch,
    MiniMaxH3ChunkFeedForward,
    MiniMaxH3FusedModulation,
    MiniMaxH3MemoryEfficientSolAttentionPatch,
    MiniMaxH3ScheduledSolAttentionPatch,
    MiniMaxH3DiffAidTextModulation,
)
