"""The jobs the AI does in ROVA. Each slot points at one provider and model."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SlotDef:
    slot: str
    label: str
    description: str
    endpoint: str  # chat | embeddings
    needs_image: bool
    default_provider_kind: str
    suggested_model: str


SLOT_DEFS: list[SlotDef] = [
    SlotDef("plate_reader", "Plate reader", "Reads the door plate at each stop.", "chat", True, "nebius", "Nemotron 3.5 Super VL"),
    SlotDef("doorway_inspector", "Doorway inspector", "Door state, occupancy, lights and projector from the doorway photo.", "chat", True, "nebius", "Nemotron 3.5 Super VL"),
    SlotDef("comparison_vlm", "Comparison VLM", "The second VLM compared on the same perception tasks (RQ1).", "chat", True, "nvidia", "Cosmos 3 Nano Reasoner"),
    SlotDef("place_verifier", "Place verifier", "Picks the matching map node from retrieved candidates.", "chat", False, "nebius", "Nemotron 3.5 Super VL"),
    SlotDef("summary_writer", "Summary writer", "Writes the short patrol report summary.", "chat", False, "nebius", "Nemotron 3.5 Super VL"),
    SlotDef("embedding", "Embeddings", "Map retrieval for place verification (used later).", "embeddings", False, "nebius", "Qwen3-Embedding-8B"),
]

SLOT_BY_ID = {s.slot: s for s in SLOT_DEFS}
