"""Vector field generation and sampling utilities."""

from __future__ import annotations

from typing import Optional

import numpy as np


class VectorField:
    """Placeholder grid-based vector field."""

    def __init__(self, grid: np.ndarray, stride: int = 1) -> None:
        if grid.ndim != 3 or grid.shape[-1] != 2:
            raise ValueError("grid must be (H, W, 2)")
        self.grid = grid.astype(np.float32, copy=False)
        self.stride = int(stride)

    def sample(self, xy: np.ndarray) -> np.ndarray:
        """Sample the field at the provided positions.

        This placeholder implementation performs nearest neighbour sampling.
        """

        h, w, _ = self.grid.shape
        coords = np.clip(xy / self.stride, 0, np.array([w - 1, h - 1]))
        ix = coords[..., 0].astype(np.int32)
        iy = coords[..., 1].astype(np.int32)
        return self.grid[iy, ix]


def create_radial_field(
    width: int,
    height: int,
    strength: float = 1.0,
    center_x: Optional[float] = None,
    center_y: Optional[float] = None,
    stride: int = 4,
) -> VectorField:
    """Create a radial outward vector field.

    Args:
        width: Field width in pixels
        height: Field height in pixels
        strength: Field strength multiplier
        center_x: Center X coordinate (defaults to width/2)
        center_y: Center Y coordinate (defaults to height/2)
        stride: Grid spacing in pixels

    Returns:
        VectorField with radial outward vectors
    """
    if center_x is None:
        center_x = width / 2.0
    if center_y is None:
        center_y = height / 2.0

    grid_w = (width + stride - 1) // stride
    grid_h = (height + stride - 1) // stride

    xs = np.arange(grid_w, dtype=np.float32) * stride
    ys = np.arange(grid_h, dtype=np.float32) * stride
    xx, yy = np.meshgrid(xs, ys, indexing="xy")

    dx = xx - center_x
    dy = yy - center_y
    dist = np.sqrt(dx * dx + dy * dy) + 1e-6

    # Normalize direction and apply strength
    field_x = (dx / dist) * strength
    field_y = (dy / dist) * strength

    grid = np.stack([field_x, field_y], axis=-1)
    return VectorField(grid, stride=stride)


def create_null_field(width: int, height: int, stride: int = 4) -> VectorField:
    """Create an empty (zero) vector field.

    Args:
        width: Field width in pixels
        height: Field height in pixels
        stride: Grid spacing in pixels

    Returns:
        VectorField with all zero vectors
    """
    grid_w = (width + stride - 1) // stride
    grid_h = (height + stride - 1) // stride
    grid = np.zeros((grid_h, grid_w, 2), dtype=np.float32)
    return VectorField(grid, stride=stride)
