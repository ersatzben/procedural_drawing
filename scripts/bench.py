#!/usr/bin/env python3

"""Benchmark helper for differential growth presets."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import itertools
import re
import subprocess
import time
from pathlib import Path
from typing import Iterable, List

STATS_RE = re.compile(
    r"Run stats \| iterations=(?P<iterations>\d+) points=(?P<points>\d+) "
    r"sim_ms=(?P<sim_ms>[\d.]+) render_ms=(?P<render_ms>[\d.]+) total_ms=(?P<total_ms>[\d.]+)"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--configs",
        nargs="+",
        default=["configs/graphite-lichen.yaml"],
        help="Preset configuration files to benchmark.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="CSV output path (defaults to outputs/bench/bench-<timestamp>.csv).",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Use preview mode for faster runs.",
    )
    parser.add_argument(
        "--device",
        default="cpu",
        help="Device flag to forward to the renderer.",
    )
    parser.add_argument(
        "--python",
        default="python3",
        help="Python executable to invoke.",
    )
    parser.add_argument(
        "--max-iters",
        type=int,
        default=900,
        help="Maximum iterations to forward to the renderer.",
    )
    parser.add_argument(
        "--d0",
        nargs="+",
        type=float,
        default=[2.1, 2.25, 2.4],
        help="List of d0 values to sweep.",
    )
    parser.add_argument(
        "--k-bend",
        dest="k_bend",
        nargs="+",
        type=float,
        default=[0.14, 0.18, 0.22],
        help="List of k_bend values to sweep.",
    )
    parser.add_argument(
        "--k-ext",
        dest="k_ext",
        nargs="+",
        type=float,
        default=[0.02, 0.035, 0.05],
        help="List of k_ext values to sweep.",
    )
    return parser.parse_args()


def resolve_paths(paths: Iterable[str], root: Path) -> List[Path]:
    resolved = []
    for value in paths:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = root / candidate
        resolved.append(candidate)
    return resolved


def ensure_output_path(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def parse_stats(stream: str) -> dict[str, float]:
    match = STATS_RE.search(stream)
    if not match:
        return {}
    return {key: float(value) for key, value in match.groupdict().items()}


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parent.parent
    configs = resolve_paths(args.configs, root)

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    default_output = root / "outputs" / "bench" / f"bench-{timestamp}.csv"
    csv_path = ensure_output_path(args.output or default_output)
    output_dir = csv_path.with_suffix("")
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Writing benchmark results to {csv_path}")

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "config",
                "d0",
                "k_bend",
                "k_ext",
                "iterations",
                "points",
                "sim_ms",
                "render_ms",
                "total_ms",
                "elapsed_s",
                "status",
                "output_png",
            ]
        )

        for cfg, d0, k_bend, k_ext in itertools.product(configs, args.d0, args.k_bend, args.k_ext):
            preset_name = cfg.stem
            png_name = f"{preset_name}-d0{d0:.2f}-kb{k_bend:.2f}-ke{k_ext:.3f}.png"
            png_path = output_dir / png_name

            cmd = [
                args.python,
                "-m",
                "src.main",
                "--config",
                str(cfg),
                "--output",
                str(png_path),
                "--device",
                args.device,
                "--max-iters",
                str(args.max_iters),
                "--d0",
                str(d0),
                "--k-bend",
                str(k_bend),
                "--k-ext",
                str(k_ext),
            ]
            if args.preview:
                cmd.append("--preview")

            print(f"[bench] {preset_name}: d0={d0:.2f} k_bend={k_bend:.2f} k_ext={k_ext:.3f}")

            start = time.perf_counter()
            result = subprocess.run(cmd, capture_output=True, text=True)
            elapsed = time.perf_counter() - start

            combined = f"{result.stdout}\n{result.stderr}"
            stats = parse_stats(combined)

            status = "ok" if result.returncode == 0 else f"err({result.returncode})"
            if status != "ok":
                print(f"  -> run failed ({result.returncode}). See console output for details.")
                print(combined)

            writer.writerow(
                [
                    preset_name,
                    f"{d0:.3f}",
                    f"{k_bend:.3f}",
                    f"{k_ext:.3f}",
                    int(stats.get("iterations", 0)),
                    int(stats.get("points", 0)),
                    f"{stats.get('sim_ms', 0.0):.2f}",
                    f"{stats.get('render_ms', 0.0):.2f}",
                    f"{stats.get('total_ms', 0.0):.2f}",
                    f"{elapsed:.3f}",
                    status,
                    str(png_path),
                ]
            )
            fh.flush()

    print("Benchmark completed.")
    return 0


if __name__ == "__main__":  # pragma: no cover - script entry point
    raise SystemExit(main())
