"""Rendering utilities for differential growth outputs."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

import numpy as np
from PIL import Image

from .palettes import Palette

LOGGER = logging.getLogger(__name__)

try:  # pragma: no cover - optional dependency hook
    from scipy.ndimage import gaussian_filter  # type: ignore
except ImportError:  # pragma: no cover - fallback path
    gaussian_filter = None  # type: ignore


@dataclass
class RenderConfig:
    """Render-time options for rasterising a polyline."""

    width: int
    height: int
    supersample: int = 2
    margin: int = 24
    render_overhang: int = 20  # Extra pixels around edges to avoid clipping, cropped at end
    fog_strength: float = 0.2
    thickness_min: float = 0.65
    thickness_max: float = 2.8
    blur_sigma: float = 0.35
    grain_strength: float = 0.012
    gamma: float = 2.2


def render_scene(
    polylines: Iterable[np.ndarray],
    render_cfg: RenderConfig,
    palette: Palette,
    output: Path,
    rng: Optional[np.random.Generator] = None,
) -> None:
    """High-level convenience wrapper for rendering and saving."""

    poly_list = [np.asarray(poly, dtype=np.float32) for poly in polylines if len(poly) >= 2]
    if not poly_list:
        LOGGER.warning("No polyline data supplied; writing solid background.")
        blank = np.full((render_cfg.height, render_cfg.width, 3), palette.background, dtype=np.float32)
        save_png(tone_map(blank, render_cfg), output)
        return

    ss = max(1, render_cfg.supersample)
    overhang = render_cfg.render_overhang
    # Render to larger canvas to avoid edge clipping
    canvas_height = (render_cfg.height + 2 * overhang) * ss
    canvas_width = (render_cfg.width + 2 * overhang) * ss
    
    stroke_colors = _cycle_palette(palette.strokes, len(poly_list))
    base_color = np.array(palette.background, dtype=np.float32)

    # Start with background color on oversized canvas
    canvas = np.full(
        (canvas_height, canvas_width, 3),
        base_color,
        dtype=np.float32,
    )

    # Parallelize polyline rasterization for better performance
    num_polys = len(poly_list)
    if num_polys >= 4:
        # Parallel rendering for multiple polylines
        def render_polyline(poly_and_color):
            poly, colour = poly_and_color
            coverage = rasterise_polyline(poly, render_cfg)
            stroke_rgb = np.array(colour, dtype=np.float32)
            alpha = np.clip(coverage[..., None], 0.0, 1.0)
            return stroke_rgb * alpha * 0.8

        poly_data = list(zip(poly_list, stroke_colors))
        with ThreadPoolExecutor(max_workers=min(num_polys, 56)) as executor:
            coverage_layers = list(executor.map(render_polyline, poly_data))
        
        # Accumulate all coverage layers
        for layer in coverage_layers:
            canvas = np.clip(canvas + layer, 0.0, 1.0)
    else:
        # Sequential rendering for few polylines (overhead not worth it)
        for poly, colour in zip(poly_list, stroke_colors):
            coverage = rasterise_polyline(poly, render_cfg)
            stroke_rgb = np.array(colour, dtype=np.float32)
            # Additive blending weighted by coverage - preserves stroke colors
            alpha = np.clip(coverage[..., None], 0.0, 1.0)
            canvas = np.clip(canvas + stroke_rgb * alpha * 0.8, 0.0, 1.0)

    if render_cfg.blur_sigma > 0.0:
        canvas = _apply_gaussian_blur(canvas, render_cfg.blur_sigma * ss)

    canvas = np.clip(canvas, 0.0, 1.0)
    
    # Crop back to desired size BEFORE downsampling, removing the overhang
    if overhang > 0:
        overhang_px = overhang * ss
        canvas = canvas[
            overhang_px : overhang_px + render_cfg.height * ss,
            overhang_px : overhang_px + render_cfg.width * ss,
            :,
        ]
    
    downsampled = _downsample(canvas, ss)
    
    # downsampled is now (height, width, 3) - already cropped
    # Compute fog mask for the actual output size
    fog_mask = _compute_fog_mask((render_cfg.height, render_cfg.width), render_cfg.fog_strength)
    
    # Apply fog more gently to preserve colors
    fog_strength_reduced = render_cfg.fog_strength * 0.5  # Reduced fog impact
    fog_blend = downsampled * (1.0 - fog_mask[..., None] * fog_strength_reduced) + base_color * (fog_mask[..., None] * fog_strength_reduced)

    if rng is None:
        rng = np.random.default_rng()
    grainy = _apply_grain(fog_blend, render_cfg.grain_strength, rng)

    tonemapped = tone_map(grainy, render_cfg)
    
    save_png(tonemapped, output)


def rasterise_polyline(points: np.ndarray, config: RenderConfig) -> np.ndarray:
    """Rasterise a single polyline to a supersampled coverage buffer."""

    points = np.asarray(points, dtype=np.float32)
    if points.shape[0] < 2:
        overhang = config.render_overhang
        ss = config.supersample
        return np.zeros(
            ((config.height + 2 * overhang) * ss, (config.width + 2 * overhang) * ss),
            dtype=np.float32,
        )

    mapped = _apply_margin(points, config)
    # Add overhang offset so rendering happens in the padded area
    overhang = config.render_overhang
    mapped = mapped + np.array([overhang, overhang], dtype=np.float32)
    scaled = mapped * float(config.supersample)

    overhang_px = overhang * config.supersample
    height = (config.height + 2 * overhang) * config.supersample
    width = (config.width + 2 * overhang) * config.supersample
    coverage = np.zeros((height, width), dtype=np.float32)

    thickness = _compute_point_thickness(mapped, config)

    for idx in range(scaled.shape[0] - 1):
        p0 = scaled[idx]
        p1 = scaled[idx + 1]
        seg_thickness = 0.5 * (thickness[idx] + thickness[idx + 1]) * config.supersample
        _draw_segment(coverage, p0, p1, seg_thickness)

    np.clip(coverage, 0.0, 1.0, out=coverage)
    return coverage


def tone_map(buffer: np.ndarray, config: RenderConfig) -> np.ndarray:
    """Apply simple gamma tonemapping to linear buffer."""

    if config.gamma <= 0:
        return np.clip(buffer, 0.0, 1.0)
    return np.clip(np.power(np.clip(buffer, 0.0, 1.0), 1.0 / config.gamma), 0.0, 1.0)


def save_png(buffer: np.ndarray, path: Path) -> None:
    """Save the buffer as an 8-bit PNG."""

    path.parent.mkdir(parents=True, exist_ok=True)
    # Quantise to 8-bit per channel before writing.
    quantised = np.clip(np.rint(buffer * 255.0), 0.0, 255.0).astype(np.uint8)
    img = Image.fromarray(quantised, mode="RGB")
    img.save(path)


def _cycle_palette(strokes: Sequence[tuple[float, float, float]], count: int) -> List[tuple[float, float, float]]:
    if not strokes:
        return [(1.0, 1.0, 1.0)] * count
    return [strokes[idx % len(strokes)] for idx in range(count)]


def _apply_margin(points: np.ndarray, config: RenderConfig) -> np.ndarray:
    margin = max(config.margin, 0)
    width = max(config.width - 2 * margin, 1)
    height = max(config.height - 2 * margin, 1)

    scale = np.array(
        [
            width / max(config.width - 1, 1),
            height / max(config.height - 1, 1),
        ],
        dtype=np.float32,
    )
    offset = np.array([margin, margin], dtype=np.float32)
    mapped = points * scale + offset

    # No clipping - let points extend beyond bounds since we render to oversized canvas
    # The overhang area will be cropped at the end
    return mapped


def _compute_point_thickness(points: np.ndarray, config: RenderConfig) -> np.ndarray:
    n = points.shape[0]
    base = 0.5 * (config.thickness_min + config.thickness_max)
    if n < 3:
        return np.full(n, base, dtype=np.float32)

    tangents = np.diff(points, axis=0)
    norms = np.linalg.norm(tangents, axis=1, keepdims=True) + 1e-6
    unit = tangents / norms

    curvature = np.zeros(n, dtype=np.float32)
    curvature[1:-1] = np.linalg.norm(unit[1:] - unit[:-1], axis=1)
    curvature[0] = curvature[1]
    curvature[-1] = curvature[-2]
    curvature /= (np.max(curvature) + 1e-6)

    return (config.thickness_min + (config.thickness_max - config.thickness_min) * curvature).astype(np.float32)


def _draw_segment(canvas: np.ndarray, p0: np.ndarray, p1: np.ndarray, thickness: float) -> None:
    delta = p1 - p0
    length = float(np.linalg.norm(delta))
    if length < 1e-4:
        _stamp_gaussian(canvas, p0, thickness)
        return

    samples = max(int(length * 1.5), 1)
    ts = np.linspace(0.0, 1.0, samples + 1, dtype=np.float32)
    for t_idx in range(ts.size):
        pos = p0 + delta * ts[t_idx]
        _stamp_gaussian(canvas, pos, thickness / max(samples, 1))


def _stamp_gaussian(canvas: np.ndarray, centre: np.ndarray, scaled_thickness: float) -> None:
    h, w = canvas.shape
    sigma = max(scaled_thickness * 0.5, 0.6)
    radius = int(np.ceil(sigma * 2.5))

    cx = float(centre[0])
    cy = float(centre[1])

    x0 = max(int(np.floor(cx - radius)), 0)
    x1 = min(int(np.ceil(cx + radius)), w - 1)
    y0 = max(int(np.floor(cy - radius)), 0)
    y1 = min(int(np.ceil(cy + radius)), h - 1)

    if x1 < x0 or y1 < y0:
        return

    xs = np.arange(x0, x1 + 1, dtype=np.float32)
    ys = np.arange(y0, y1 + 1, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)

    dx = xx - cx
    dy = yy - cy
    dist2 = dx * dx + dy * dy

    kernel = np.exp(-0.5 * dist2 / (sigma * sigma + 1e-6)) * scaled_thickness
    canvas[y0 : y1 + 1, x0 : x1 + 1] += kernel


def _apply_gaussian_blur(buffer: np.ndarray, sigma: float) -> np.ndarray:
    if gaussian_filter is None:
        LOGGER.warning("scipy not available; skipping gaussian blur.")
        return buffer
    if sigma <= 0.0:
        return buffer
    return gaussian_filter(buffer, sigma=(sigma, sigma, 0.0), mode="reflect")


def _downsample(buffer: np.ndarray, ss: int) -> np.ndarray:
    if ss <= 1:
        return buffer
    h, w, c = buffer.shape
    new_h = h // ss
    new_w = w // ss
    trimmed = buffer[: new_h * ss, : new_w * ss]
    return trimmed.reshape(new_h, ss, new_w, ss, c).mean(axis=(1, 3))


def _compute_fog_mask(resolution: tuple[int, int], strength: float) -> np.ndarray:
    height, width = resolution
    if strength <= 0.0:
        return np.zeros((height, width), dtype=np.float32)

    ys, xs = np.indices((height, width), dtype=np.float32)
    centre = np.array([width / 2.0, height / 2.0], dtype=np.float32)
    dist = np.sqrt((xs - centre[0]) ** 2 + (ys - centre[1]) ** 2)
    norm = dist / (np.max(dist) + 1e-6)
    return np.clip(norm * strength, 0.0, 1.0)


def _apply_grain(buffer: np.ndarray, amount: float, rng: np.random.Generator) -> np.ndarray:
    if amount <= 0.0:
        return buffer
    noise = rng.normal(scale=amount, size=buffer.shape).astype(np.float32)
    return np.clip(buffer + noise, 0.0, 1.0)
