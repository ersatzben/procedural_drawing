"""Colour palette utilities."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple


Color = Tuple[float, float, float]


@dataclass(frozen=True)
class Palette:
    """Collection of colours with optional metadata."""

    name: str
    background: Color
    strokes: Tuple[Color, ...]


PRESET_PALETTES: Dict[str, Palette] = {
    # Palettes with distinct, calm colors - subdued but with clear character
    "graphite-lichen": Palette(
        name="Graphite Lichen",
        background=(0.08, 0.10, 0.11),  # Cool dark grey-blue
        strokes=((0.52, 0.68, 0.58), (0.42, 0.58, 0.50)),  # Muted green-lichen tones
    ),
    "fog-ridge": Palette(
        name="Fog Ridge",
        background=(0.15, 0.18, 0.22),  # Cool blue-grey
        strokes=((0.65, 0.75, 0.82), (0.55, 0.65, 0.72)),  # Soft blue-grey fog tones
    ),
    "ink-ivory": Palette(
        name="Ink Ivory",
        background=(0.04, 0.03, 0.05),  # Deep near-black with slight purple
        strokes=((0.92, 0.88, 0.82), (0.85, 0.78, 0.70), (0.78, 0.70, 0.65)),  # Warm ivory/cream tones
    ),
    "calm-coral": Palette(
        name="Calm Coral",
        background=(0.95, 0.88, 0.85),  # Warm light peach
        strokes=((0.75, 0.48, 0.45), (0.68, 0.55, 0.52), (0.82, 0.62, 0.58)),  # Coral/salmon tones
    ),
}


def get_palette(name: str) -> Palette:
    """Return the palette by name, raising KeyError if missing."""

    return PRESET_PALETTES[name]
