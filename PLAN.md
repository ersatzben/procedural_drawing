# PLAN.md — Differential growth 4K artwork

Target: generate calm, organic 4K desktop backgrounds using differential growth. Results should have soft contrast and restrained colour.

---

## 0. outcomes

* [ ] Reproducible Python project with CPU and GPU back ends
* [ ] Single command to render 4K PNG with deterministic seed
* [ ] A small set of colour presets with subdued palettes
* [ ] Render-time under 5 minutes on Threadripper for 4K stills (GPU), under 25 minutes (CPU)
* [ ] Optional poster-grade 8K variant

---

## 1. repo layout

```
differential-growth/
├─ src/
│  ├─ main.py                 # CLI entrypoint
│  ├─ growth.py               # core algorithm (CPU + GPU back ends)
│  ├─ render.py               # rasteriser, tonemapping, grain
│  ├─ palettes.py             # colour presets
│  ├─ util.py                 # RNG, logging, timers, hashing of params
│  └─ field.py                # optional flow/curl/domain warp fields
├─ configs/
│  ├─ calm-coral.yaml
│  ├─ graphite-lichen.yaml
│  ├─ fog-ridge.yaml
│  └─ ink-ivory.yaml
├─ outputs/
│  └─ …                       # dated run folders
├─ scripts/
│  ├─ bench.sh                # quick benchmarking matrix
│  └─ render-presets.sh       # render all configs
├─ env.yml                    # conda/mamba environment
├─ README.md
└─ PLAN.md
```

---

## 2. environment

* [ ] Create `env.yml`:

```yaml
name: diff-growth
channels: [conda-forge, nvidia]
dependencies:
  - python=3.11
  - numpy
  - numba
  - cupy>=13  # matches CUDA 13
  - pillow
  - scipy
  - pyyaml
  - tqdm
```

* [ ] `mamba env create -f env.yml && mamba activate diff-growth`

---

## 3. algorithm overview

We maintain a polyline (ordered points). The curve grows by inserting new points where local segment length is high. Forces are applied per point:

* Separation: neighbouring points repel to maintain spacing `d0`.
* Bending: curvature penalty straightens highly curved regions (keeps flow gentle).
* External field (optional): a vector field gently advects points to introduce large-scale coherence.

At each step:

1. Compute forces, integrate positions with a stable integrator.
2. Refine topology by inserting points where segment length exceeds `insert_thresh`.
3. Optionally cull or freeze points that leave a render frame.
4. Stop when max points or max iterations reached.

Notes:

* Use a ring (closed curve) or multiple seeds. For wallpaper, several seeds with varied radii produce more balanced coverage.
* Keep dynamics sub-sonic: prefer many small steps to few large ones.

---

## 4. maths (kept simple)

Let points be `p[i]`. For a closed curve, neighbours are `i-1` and `i+1` (wrap indices).

* Tangent vectors:
  `t_prev = norm(p[i] - p[i-1])`, `t_next = norm(p[i+1] - p[i])`
* Target spacing `d0`. Separation force:
  `F_sep = k_sep * ((|t_prev|-d0) * n_prev + (|t_next|-d0) * n_next)`
  where `n_prev = (p[i] - p[i-1]) / |p[i]-p[i-1]|`, similarly for `n_next`.
* Curvature vector (discrete Laplacian):
  `F_bend = k_bend * (p[i-1] - 2*p[i] + p[i+1])`
* External field (optional):
  `F_ext = k_ext * V(p[i])` where `V` is a precomputed 2D vector field.

Integrate with semi-implicit Euler or RK2:
`v[i] = (v[i] + dt * F_total) * damping`
`p[i] = p[i] + dt * v[i]`

Insertion rule: for segment `(p[i], p[i+1])`, if length `> insert_thresh` insert midpoint plus small normal jitter `σ_insert`.

---

## 5. parameters

Create YAML configs per preset. Defaults:

```yaml
seed: 1337
image:
  width: 3840
  height: 2160
  supersample: 2
  margin: 24
growth:
  closed: false
  seeds: 6
  seed_radius_px: [120, 480]         # range, random per seed
  points_per_seed: 64
  d0: 2.2                             # target spacing in px at final resolution
  insert_thresh: 1.9 * d0
  max_points: 2_200_000
  max_iters: 3200
  dt: 0.12
  damping: 0.92
forces:
  k_sep: 0.75
  k_bend: 0.28
  k_ext: 0.12
field:
  enabled: true
  type: "curlnoise"
  scale: 0.0014
  octaves: 3
  warp: 0.6
backend:
  device: "gpu"   # gpu|cpu
  chunk: 524288   # points per kernel batch
render:
  thickness_px: [0.7, 1.8]            # map by local curvature
  line_join: "round"
  bg: "#0b0c0d"                       # near-black blue-grey
  palette: "graphite-lichen"
  fog:
    enabled: true
    strength: 0.18
    bias: 0.55
  bloom:
    enabled: false
  grain:
    enabled: true
    strength: 0.015
    type: "blue-noise"
output:
  basename: "diffgrowth_graphite"
  dir: "outputs"
  save_16bit: true
  metadata_json: true
```

---

## 6. colour palettes (subdued)

In `palettes.py`, define ramps as 5–7 stops. Keep saturation low, value mid-range.

* graphite-lichen: `bg=#0b0c0d`, lines from `#c6c8c7` → `#cfd9c2` → `#9daa8e`
* fog-ridge: `bg=#0e1113`, lines `#e4e6ea` → `#c9d3dc` → `#a7b5c0`
* ink-ivory: `bg=#111213`, lines `#ebe7df` → `#d6d0c6` → `#bfb7aa`
* calm-coral: `bg=#101112`, lines `#e7d7cf` → `#d9c5b9` with slight rosy hint

Map line colour by one or a mix of: local curvature magnitude, age, or field divergence. Keep contrasts gentle.

---

## 7. core implementation

### 7.1 CPU back end

* [ ] Use NumPy arrays of shape `(N, 2)` for positions and velocities.
* [ ] Vectorise neighbour differences with roll operations.
* [ ] Insertions require dynamic growth. Manage with segmented batches:

  * Work on fixed-size arrays per batch.
  * Accumulate new points to a list, concatenate every k steps.
* [ ] Parallelise across seeds with `numba.njit(parallel=True)` where feasible.

### 7.2 GPU back end

* [ ] Mirror CPU arrays using CuPy.
* [ ] Write kernels for force accumulation and insertion flags.
* [ ] Avoid device-host churn; only download at render time.
* [ ] Process in chunks to fit VRAM: stream over the point set.

### 7.3 vector field

* [ ] Generate 2D Perlin/Simplex noise, compute curl to get incompressible flow.
* [ ] Precompute on a grid at render resolution downsampled by `field_stride` to save memory.
* [ ] Bilinear sample during simulation.

### 7.4 integration stability

* [ ] Start with small `dt`, ramp up over the first 200 iterations.
* [ ] Clamp max velocity to `v_max` to avoid explosive growth.

---

## 8. rendering

* [ ] Convert polyline to dense stroke segments. For speed, rasterise directly to a float framebuffer at `supersample` scale.
* [ ] Thickness mapping: `thick = lerp(min,max, saturate(curv * α + β))`.
* [ ] Draw with Xiaolin Wu style antialiased line or accumulate into a coverage buffer then apply a small Gaussian blur (σ ≈ 0.35 px at final scale).
* [ ] Apply atmospheric “fog” by darkening with distance to image centre or to nearest seed centroid: `mix(line, bg, fog(depth))`.
* [ ] Tonemap if saving 8-bit. Prefer 16-bit PNG to preserve delicate gradients.
* [ ] Add subtle blue-noise grain in linear space before tonemapping.

---

## 9. CLI

`python -m src.main --config configs/graphite-lichen.yaml --width 3840 --height 2160 --ss 2 --seed 20251102 --device gpu`

Flags:

* `--config`: YAML path
* `--width`, `--height`, `--ss` override
* `--device cpu|gpu`
* `--max-iters`, `--max-points`, `--palette`
* `--preview` renders 1920×1080 with fewer iterations for quick look
* `--export-svg` optional vector export of simplified paths

---

## 10. logging and reproducibility

* [ ] Print hardware summary at start (CPU threads, GPU name, VRAM).
* [ ] Log a deterministic run hash computed from sorted config keys and RNG seed.
* [ ] Save `run.json` with all effective parameters and measured timings.
* [ ] Progress bar with ETA (iterations and current point count).
* [ ] At end, report: total iterations, final points, average ms/iter, raster time.

---

## 11. presets to start with

* [ ] `graphite-lichen.yaml`
  Calm, pale lichen lines on graphite background. Use 4–8 seeds arranged in a loose ring, small `k_ext`.
* [ ] `fog-ridge.yaml`
  Slightly stronger field to align flows diagonally. Increase `k_bend` for smoother ribbons.
* [ ] `ink-ivory.yaml`
  High contrast but still soft. Reduce fog, increase thickness range a touch.
* [ ] `calm-coral.yaml`
  Warmer ivory lines, very low saturation; good for day use.

---

## 12. quality targets and tuning

* Reduce busyness: lower `seeds`, raise `seed_radius_px`, increase `k_bend`, reduce `k_ext`, and increase `d0`.
* Increase “vein” look: decrease `k_bend`, increase `insert_thresh` slightly, enable fog.
* Avoid edge vignetting: compute fog from distance to a set of interior attractors, not the frame. Keep background solid and avoid multiply blends at the border.
* Prevent knots: clamp curvature and enable velocity cap.

---

## 13. performance guide

* GPU (5060 Ti): aim for ≤ 3 ms/iter at 1–2 million points. Use `chunk` so each kernel handles ~0.5–1.0 M points.
* CPU: pin threads to 56 workers. Tile the point array per seed to improve cache locality.
* Rendering dominates at very high supersample. If needed, render at SS=1.5 then upscale with a good resampler.

---

## 14. benchmarks

* [ ] `scripts/bench.sh` sweeps `d0`, `k_bend`, `k_ext` to find stability and speed.
* [ ] Record CSV: seed, params, final_points, iters, ms_per_iter, render_ms, total_s.

---

## 15. optional extras

* [ ] Domain warp the sampling of the field with a low-frequency noise to create gentle macro-curves.
* [ ] Multi-species growth: parameter-varying groups that avoid each other (soft exclusion radius), producing natural territories.
* [ ] SVG poster export: simplify polyline with Ramer–Douglas–Peucker threshold tied to final DPI.

---

## 16. acceptance checklist

* [ ] No harsh colours; palette restrained and readable for long sessions.
* [ ] No obvious vignetting; edges feel natural, not darkened.
* [ ] Lines have subtle thickness variation; no “spaghetti clumps”.
* [ ] Final PNG 16-bit, embedded sRGB profile, < 40 MB at 4K.

---

## 17. quick start

1. [ ] Create environment and activate.
2. [ ] Implement CPU path in `growth.py`, verify deterministic preview.
3. [ ] Add GPU kernels and parity-check against CPU small run.
4. [ ] Implement renderer, verify antialiasing at SS=2.
5. [ ] Add `graphite-lichen.yaml`, render preview (1080p, 300 iters).
6. [ ] Render 4K final, inspect edges and grain.
7. [ ] Iterate presets and archive best outputs.

---

## 18. future work

* Temporal growth capture for short loops (export frames and blend motion blur).
* 8K tiled rendering with overlap blends.
* Interactive seed placement tool for fast art-direction.

---

When this is up and humming, the next easy win is to feed the same seeds into a reaction–diffusion pass to tint the background subtly under the lines, then re-render the growth on top for a quiet “living paper” effect.
