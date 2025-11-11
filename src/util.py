"""Utility helpers for RNG, timing, and reproducible configuration hashing."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any, Dict

import numpy as np
import yaml


@dataclass
class Timer:
    """Simple context manager timer for profiling blocks."""

    label: str
    start: float | None = None
    elapsed: float | None = None

    def __enter__(self) -> "Timer":
        self.start = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.start is None:
            return
        self.elapsed = time.perf_counter() - self.start


def make_rng(seed: int | None = None) -> np.random.Generator:
    """Return a NumPy RNG; seed ensures deterministic behaviour."""

    if seed is None:
        seed = np.random.SeedSequence().entropy
    return np.random.default_rng(seed)


def hashed_config(config: Dict[str, Any]) -> str:
    """Return a deterministic hash of a configuration mapping."""

    serialised = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialised.encode("utf-8")).hexdigest()


def load_yaml(path: Path) -> Dict[str, Any]:
    """Load a YAML configuration file."""

    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Configuration at {path} must be a mapping.")
    return data


def deep_update(base: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    """Return a recursively merged mapping without mutating the inputs."""

    result: Dict[str, Any] = dict(base)
    for key, value in overrides.items():
        if (
            key in result
            and isinstance(result[key], dict)
            and isinstance(value, dict)
        ):
            result[key] = deep_update(result[key], value)
        else:
            result[key] = value
    return result


def configure_logging(level: str = "INFO") -> None:
    """Initialise root logging for the CLI."""

    numeric = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
