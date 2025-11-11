"""CLI entry point for the differential growth renderer."""

from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path
from typing import List

import numpy as np

from . import config as cfg
from . import field, growth, palettes, render, util

LOGGER = logging.getLogger("diffgrowth.cli")


def parse_args(argv: List[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""

    parser = argparse.ArgumentParser(
        description="Generate differential growth wallpapers from YAML presets.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to YAML configuration file (defaults to configs/graphite-lichen.yaml if present).",
    )
    parser.add_argument("--output", type=Path, help="Output PNG path.")
    parser.add_argument("--seed", type=int, help="RNG seed override.")
    parser.add_argument("--palette", type=str, help="Palette name override.")
    parser.add_argument(
        "--device",
        choices=("cpu", "gpu"),
        default="cpu",
        help="Compute device (GPU path not yet implemented).",
    )
    parser.add_argument("--width", type=int, help="Output width override.")
    parser.add_argument("--height", type=int, help="Output height override.")
    parser.add_argument(
        "--supersample",
        "--ss",
        dest="supersample",
        type=int,
        help="Supersampling factor override.",
    )
    parser.add_argument("--margin", type=int, help="Margin override in pixels.")
    parser.add_argument(
        "--max-iters",
        dest="max_iters",
        type=int,
        help="Maximum iterations override.",
    )
    parser.add_argument(
        "--max-points",
        dest="max_points",
        type=int,
        help="Maximum point count override.",
    )
    parser.add_argument("--d0", type=float, help="Target spacing override.")
    parser.add_argument("--k-sep", dest="k_sep", type=float, help="Separation stiffness override.")
    parser.add_argument("--k-bend", dest="k_bend", type=float, help="Bending stiffness override.")
    parser.add_argument("--k-ext", dest="k_ext", type=float, help="External field strength override.")
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Quick preview mode (lower resolution/iterations unless overridden).",
    )
    parser.add_argument(
        "--export-svg",
        type=Path,
        help="Optional SVG export path (placeholder).",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        help="Logging verbosity.",
    )
    parser.add_argument("--fog-strength", type=float, help="Fog strength override.")
    parser.add_argument("--thickness-min", type=float, help="Minimum stroke thickness override.")
    parser.add_argument("--thickness-max", type=float, help="Maximum stroke thickness override.")
    parser.add_argument("--blur-sigma", type=float, help="Gaussian blur sigma override (in pixels).")
    parser.add_argument("--grain-strength", type=float, help="Grain strength override.")
    parser.add_argument("--gamma", type=float, help="Output gamma override.")
    return parser.parse_args(argv)


def _initialise_points(rng: np.random.Generator, run_cfg: cfg.RunConfig) -> List[np.ndarray]:
    """Create initial polylines arranged in seed circles."""

    seeds = max(run_cfg.growth.seeds, 1)
    points_per_seed = max(run_cfg.growth.points_per_seed, 3)
    components: List[np.ndarray] = []
    centre = np.array(
        [run_cfg.image.width / 2.0, run_cfg.image.height / 2.0],
        dtype=np.float32,
    )
    frame_scale = float(min(run_cfg.image.width, run_cfg.image.height))
    max_seed_radius = 0.48 * frame_scale
    for _ in range(seeds):
        radius = rng.uniform(*run_cfg.growth.seed_radius_px)
        radius = min(radius, max_seed_radius)
        angles = np.linspace(0.0, 2.0 * np.pi, points_per_seed, endpoint=False)
        unit_circle = np.column_stack((np.cos(angles), np.sin(angles))).astype(np.float32)
        jitter = rng.normal(scale=0.05, size=unit_circle.shape).astype(np.float32)
        offset_angle = rng.uniform(0.0, 2.0 * np.pi)
        orbit_radius = rng.uniform(0.0, 0.25) * frame_scale
        orbit_offset = np.array(
            [np.cos(offset_angle), np.sin(offset_angle)],
            dtype=np.float32,
        ) * orbit_radius
        seed_points = (unit_circle + jitter) * radius + centre + orbit_offset
        components.append(seed_points.astype(np.float32))
    return components


def main(argv: List[str] | None = None) -> int:
    """Main entry point."""

    args = parse_args(argv)
    util.configure_logging(args.log_level)

    config_path = args.config
    if config_path is None:
        default_path = Path("configs/graphite-lichen.yaml")
        config_path = default_path if default_path.exists() else None
    elif not config_path.exists():
        LOGGER.error("Configuration file %s does not exist.", config_path)
        return 1

    run_cfg = cfg.load_run_config(config_path, args)

    LOGGER.info(
        "Loaded run config | palette=%s device=%s preview=%s",
        run_cfg.palette,
        run_cfg.device,
        run_cfg.preview,
    )

    run_hash = util.hashed_config(run_cfg.to_serialisable_dict())
    LOGGER.info("Run hash: %s", run_hash[:12])

    try:
        palette = palettes.get_palette(run_cfg.palette)
    except KeyError:
        LOGGER.error("Unknown palette '%s'.", run_cfg.palette)
        return 2

    if run_cfg.device == "gpu":
        LOGGER.warning("GPU back end not implemented yet; falling back to CPU.")

    rng = util.make_rng(run_cfg.seed)
    seed_components = _initialise_points(rng, run_cfg)
    state = growth.GrowthState(seed_components)
    
    # Create a radial outward field to drive growth
    # This pushes curves outward from the center, creating interesting expansion patterns
    vector_field = field.create_radial_field(
        width=run_cfg.image.width,
        height=run_cfg.image.height,
        strength=1.0,  # Field strength; actual force is controlled by k_ext
        stride=run_cfg.growth.field_stride,
    )
    
    sim_start = time.perf_counter()
    state = growth.run_cpu_growth(state, run_cfg.growth, field=vector_field, rng=rng)
    sim_elapsed = time.perf_counter() - sim_start

    render_cfg = render.RenderConfig(
        width=run_cfg.image.width,
        height=run_cfg.image.height,
        supersample=run_cfg.image.supersample,
        margin=run_cfg.image.margin,
        render_overhang=20,  # Extra pixels around edges to avoid clipping
        fog_strength=run_cfg.render.fog_strength,
        thickness_min=run_cfg.render.thickness_min,
        thickness_max=run_cfg.render.thickness_max,
        blur_sigma=run_cfg.render.blur_sigma,
        grain_strength=run_cfg.render.grain_strength,
        gamma=run_cfg.render.gamma,
    )

    LOGGER.info("Rendering to %s ...", run_cfg.output)
    render_start = time.perf_counter()
    render.render_scene(list(state.iter_components()), render_cfg, palette, run_cfg.output, rng=rng)
    render_elapsed = time.perf_counter() - render_start
    total_elapsed = sim_elapsed + render_elapsed
    LOGGER.info("Saved image to %s", run_cfg.output)
    LOGGER.info(
        "Run stats | iterations=%d points=%d sim_ms=%.2f render_ms=%.2f total_ms=%.2f",
        state.iterations,
        state.points.shape[0],
        sim_elapsed * 1000.0,
        render_elapsed * 1000.0,
        total_elapsed * 1000.0,
    )
    if run_cfg.export_svg:
        LOGGER.info("SVG export requested at %s (not yet implemented).", run_cfg.export_svg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
