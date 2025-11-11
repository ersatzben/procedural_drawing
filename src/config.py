"""Configuration loading and normalisation utilities."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from . import util
from .growth import GrowthConfig


@dataclass
class ImageSpec:
    """Image dimension and sampling parameters."""

    width: int = 3840
    height: int = 2160
    supersample: int = 2
    margin: int = 24


@dataclass
class RenderSpec:
    """Render post-processing parameters."""

    fog_strength: float = 0.2
    thickness_min: float = 0.65
    thickness_max: float = 2.8
    blur_sigma: float = 0.35
    grain_strength: float = 0.012
    gamma: float = 2.2

    @classmethod
    def from_dict(cls, data: Dict[str, Any] | None) -> "RenderSpec":
        if not data:
            return cls()
        valid = {f.name for f in fields(cls)}
        filtered = {key: data[key] for key in data if key in valid}
        return cls(**filtered)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RunConfig:
    """Fully expanded configuration for a render run."""

    seed: int
    palette: str
    device: str
    image: ImageSpec
    growth: GrowthConfig
    render: RenderSpec
    output: Path
    preview: bool = False
    export_svg: Optional[Path] = None

    def to_serialisable_dict(self) -> Dict[str, Any]:
        """Return a JSON-friendly dict for hashing/logging."""

        data: Dict[str, Any] = {
            "seed": self.seed,
            "palette": self.palette,
            "device": self.device,
            "image": asdict(self.image),
            "growth": self.growth.to_dict(),
            "render": self.render.to_dict(),
            "output": str(self.output),
            "preview": self.preview,
        }
        if self.export_svg:
            data["export_svg"] = str(self.export_svg)
        return data


DEFAULT_IMAGE = ImageSpec()
DEFAULT_GROWTH = GrowthConfig()
DEFAULT_RENDER = RenderSpec()


def _cli_overrides(args: Any) -> Tuple[Dict[str, Any], Dict[str, bool]]:
    """Produce nested dict overrides + metadata flags for CLI options."""

    overrides: Dict[str, Any] = {}
    flags = {
        "width": False,
        "height": False,
        "supersample": False,
        "max_iters": False,
        "max_points": False,
    }

    if getattr(args, "seed", None) is not None:
        overrides["seed"] = args.seed
    if getattr(args, "palette", None):
        overrides["palette"] = args.palette
    if getattr(args, "device", None):
        overrides["device"] = args.device
    if getattr(args, "width", None) is not None:
        overrides.setdefault("image", {})["width"] = args.width
        flags["width"] = True
    if getattr(args, "height", None) is not None:
        overrides.setdefault("image", {})["height"] = args.height
        flags["height"] = True
    if getattr(args, "supersample", None) is not None:
        overrides.setdefault("image", {})["supersample"] = args.supersample
        flags["supersample"] = True
    if getattr(args, "margin", None) is not None:
        overrides.setdefault("image", {})["margin"] = args.margin
    if getattr(args, "max_iters", None) is not None:
        overrides.setdefault("growth", {})["max_iters"] = args.max_iters
        flags["max_iters"] = True
    if getattr(args, "max_points", None) is not None:
        overrides.setdefault("growth", {})["max_points"] = args.max_points
        flags["max_points"] = True
    if getattr(args, "d0", None) is not None:
        overrides.setdefault("growth", {})["d0"] = args.d0
    if getattr(args, "k_sep", None) is not None:
        overrides.setdefault("growth", {})["k_sep"] = args.k_sep
    if getattr(args, "k_bend", None) is not None:
        overrides.setdefault("growth", {})["k_bend"] = args.k_bend
    if getattr(args, "k_ext", None) is not None:
        overrides.setdefault("growth", {})["k_ext"] = args.k_ext
    if getattr(args, "fog_strength", None) is not None:
        overrides.setdefault("render", {})["fog_strength"] = args.fog_strength
    if getattr(args, "thickness_min", None) is not None:
        overrides.setdefault("render", {})["thickness_min"] = args.thickness_min
    if getattr(args, "thickness_max", None) is not None:
        overrides.setdefault("render", {})["thickness_max"] = args.thickness_max
    if getattr(args, "blur_sigma", None) is not None:
        overrides.setdefault("render", {})["blur_sigma"] = args.blur_sigma
    if getattr(args, "grain_strength", None) is not None:
        overrides.setdefault("render", {})["grain_strength"] = args.grain_strength
    if getattr(args, "gamma", None) is not None:
        overrides.setdefault("render", {})["gamma"] = args.gamma
    if getattr(args, "output", None) is not None:
        overrides["output"] = str(args.output)
    if getattr(args, "export_svg", None) is not None:
        overrides["export_svg"] = str(args.export_svg)

    return overrides, flags


def _apply_preview_adjustments(
    merged: Dict[str, Any],
    cli_flags: Dict[str, bool],
) -> None:
    """Mutate merged config with preview-friendly defaults."""

    image = merged.setdefault("image", {})
    growth = merged.setdefault("growth", {})

    if not cli_flags["width"]:
        image["width"] = image.get("width", DEFAULT_IMAGE.width)
        image["width"] = min(image["width"], 1920)
    if not cli_flags["height"]:
        image["height"] = image.get("height", DEFAULT_IMAGE.height)
        image["height"] = min(image["height"], 1080)
    if not cli_flags["supersample"]:
        image["supersample"] = 1

    if not cli_flags["max_iters"]:
        growth["max_iters"] = min(growth.get("max_iters", DEFAULT_GROWTH.max_iters), 600)
    if not cli_flags["max_points"]:
        growth["max_points"] = min(growth.get("max_points", DEFAULT_GROWTH.max_points), 200_000)


def load_run_config(config_path: Optional[Path], args: Any) -> RunConfig:
    """Load YAML configuration, merge overrides, and build a RunConfig."""

    base_dict: Dict[str, Any] = {
        "seed": 1337,
        "palette": "graphite-lichen",
        "device": "cpu",
        "image": asdict(DEFAULT_IMAGE),
        "growth": DEFAULT_GROWTH.to_dict(),
        "render": DEFAULT_RENDER.to_dict(),
    }

    if config_path:
        file_cfg = util.load_yaml(config_path)
        base_dict = util.deep_update(base_dict, file_cfg)

    cli_overrides, flags = _cli_overrides(args)
    merged = util.deep_update(base_dict, cli_overrides)

    preview = bool(getattr(args, "preview", False))
    if preview:
        _apply_preview_adjustments(merged, flags)

    image_spec = ImageSpec(
        width=int(merged["image"]["width"]),
        height=int(merged["image"]["height"]),
        supersample=int(merged["image"].get("supersample", DEFAULT_IMAGE.supersample)),
        margin=int(merged["image"].get("margin", DEFAULT_IMAGE.margin)),
    )

    growth_cfg = GrowthConfig.from_dict(merged.get("growth", {}))
    render_spec = RenderSpec.from_dict(merged.get("render", {}))

    output_value = merged.get("output")
    if output_value:
        output_path = Path(output_value)
    else:
        config_name = config_path.stem if config_path else merged["palette"]
        output_path = Path("outputs") / f"{config_name}.png"

    export_svg = merged.get("export_svg")

    run_config = RunConfig(
        seed=int(merged.get("seed", 1337)),
        palette=str(merged.get("palette", "graphite-lichen")),
        device=str(merged.get("device", "cpu")),
        image=image_spec,
        growth=growth_cfg,
        render=render_spec,
        output=output_path,
        preview=preview,
        export_svg=Path(export_svg) if export_svg else None,
    )
    return run_config
