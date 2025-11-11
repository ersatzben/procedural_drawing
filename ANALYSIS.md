# Analysis: Why Outputs Are Boring

## Core Problem: Missing External Forces

**The main issue**: The growth simulation is running **without any vector field** (`field=None`). Looking at `src/main.py` line 159:

```python
state = growth.run_cpu_growth(state, run_cfg.growth, rng=rng)
```

The `field` parameter is never passed, so it defaults to `None`. This means:
- **External field forces (`k_ext`) are never applied** - even though your configs specify `k_ext` values
- Growth is **only** driven by:
  - Separation forces (`k_sep`) - tries to maintain spacing `d0` between neighbors
  - Bending forces (`k_bend`) - tries to smooth/straighten the curve

## Why Circles Stay Circles

Without external forces pushing the curves outward or in interesting directions:
1. **Separation forces** stabilize the circles quickly - they maintain uniform spacing
2. **Bending forces** smooth out any interesting irregularities
3. **Early convergence** - the simulation stops when velocities drop below 1e-3 (line 189 in `growth.py`)
4. **No expansion** - without external forces, circles don't grow outward into interesting patterns

## Specific Issues

### 1. Graphite-Lichen & Fog-Ridge (White circles on grey)
- Circles form and stabilize quickly
- Without expansion forces, they remain static circles
- White strokes on grey background = visible but boring

### 2. Calm-Coral (Blank white)
- Same issue (circles stabilize)
- Light background (0.96, 0.93, 0.90) with darker strokes
- If circles are too small or not rendered properly, you get blank white

## Solutions

### Fix 1: Create and Pass a Vector Field (HIGHEST PRIORITY)

The code has vector field infrastructure (`field.py`), but nothing creates one. You need to:

1. **Add field generation functions** to create interesting patterns:
   - Radial outward fields (push outward from center)
   - Curl/flow fields (create swirling patterns)
   - Perlin noise-based fields (organic, organic growth)
   - Distance-based fields (repel from boundaries)

2. **Pass the field to `run_cpu_growth`** in `main.py`

### Fix 2: Parameter Adjustments

Even without fields, you can improve results by:

1. **Increase `k_bend`** - allows more curvature and interesting shapes
   - Current: 0.16-0.20
   - Try: 0.25-0.40

2. **Decrease `damping`** (from default 0.98)
   - Current: 0.98
   - Try: 0.92-0.95 (allows more motion)

3. **Adjust `d0` and `insert_thresh`**
   - If `d0` is too small, growth is constrained
   - `insert_thresh` should be ~1.9x `d0` (auto-calculated)

4. **Increase convergence threshold** slightly
   - Current: 1e-3
   - Try: 5e-4 or 1e-4 (runs longer before stopping)

### Fix 3: More Interesting Initial Conditions

Instead of perfect circles:
- Use **irregular/star shapes** with fewer initial points
- Add more **jitter** to initial positions
- Use **smaller initial radii** so growth has more room to expand
- Try **closed loops** (`closed: true`) for different behavior

### Fix 4: Increase Growth Capacity

- **Higher `max_iters`** - give more time to evolve
- **Higher `max_points`** - allow more detail
- Both are already high in your configs, but may not matter if convergence happens early

## Recommended Immediate Actions

### Quick Fix (Parameter Tweaks)
1. Add a **simple radial outward field** generator
2. Pass it to the growth function
3. Increase `k_bend` to 0.30-0.35
4. Decrease `damping` to 0.94

### Medium-Term Enhancement
1. Implement **Perlin noise-based fields** for organic growth
2. Add **boundary repulsion** to keep curves in-frame
3. Experiment with **multiple field types** per config

### Long-Term
1. Implement **curl noise** for swirling patterns
2. Add **interactive field visualization** for debugging
3. Create **field presets** that work well with each color palette

## Example Field Implementation Ideas

```python
# Simple radial outward field
def create_radial_field(width, height, strength=1.0):
    h, w = height // stride, width // stride
    ys, xs = np.meshgrid(np.arange(h), np.arange(w), indexing='ij')
    center = np.array([w/2, h/2])
    dx = xs - center[0]
    dy = ys - center[1]
    dist = np.sqrt(dx**2 + dy**2) + 1e-6
    field_x = (dx / dist) * strength
    field_y = (dy / dist) * strength
    grid = np.stack([field_x, field_y], axis=-1)
    return VectorField(grid, stride=stride)
```

## Testing Strategy

1. **Start with a radial field** - easiest to implement and understand
2. **Test with preview mode** - faster iteration
3. **Compare before/after** - ensure growth actually happens
4. **Tune `k_ext`** - start with 0.1-0.2, adjust based on results
5. **Monitor convergence** - add logging to see when/why it stops early

