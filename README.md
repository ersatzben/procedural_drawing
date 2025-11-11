# Differential Growth Wallpaper Generator

This project explores a deterministic differential growth system for generating calm, organic 4K wallpapers. It is being implemented according to the roadmap captured in `PLAN.md`. The working name for the environment is `diff-growth`.

## Environment

```bash
mamba env create -f env.yml
mamba activate diff-growth
```

## Rendering presets

Preview a preset quickly (1080p, reduced iterations):

```bash
python -m src.main --config configs/graphite-lichen.yaml --preview --output outputs/graphite-preview.png
```

Render the full-resolution PNG (4K, SS=2):

```bash
python -m src.main --config configs/graphite-lichen.yaml --output outputs/graphite-4k.png
```

All CLI flags can override config values, for example `--width`, `--height`, `--supersample`, `--max-iters`, `--fog-strength`, or `--palette`.

## Batch helpers

Two helper scripts live in `scripts/`:

* `render-presets.sh` — renders every preset in `configs/` (uses preview mode by default).
* `bench.sh` — runs a small sweep of growth parameters and captures timings in `outputs/bench/`.

Refer to `PLAN.md` for the broader architecture and tuning roadmap.
