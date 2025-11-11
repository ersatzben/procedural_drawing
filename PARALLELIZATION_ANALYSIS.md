# Parallelization & GPU Acceleration Analysis

## Current Bottlenecks

Based on your configs (12-24 seeds, 650k+ max points, 3000+ iterations), the main bottlenecks are:

1. **Growth Simulation** (~80-90% of time) - Sequential point processing
2. **Rendering** (~10-20% of time) - Sequential polyline rasterization

---

## CPU Parallelization Opportunities (56 threads)

### High Priority - Growth Simulation

#### 1. **Force Computation** (`_component_forces` - line 228-272)
**Current**: Sequential loop over points (`for i in range(n)`)

**Parallelization Strategy**:
- Use **NumPy vectorization** for the entire component
- Process multiple components in parallel using `concurrent.futures.ThreadPoolExecutor` or `multiprocessing`
- **Expected speedup**: 10-20x for large components (100k+ points)

**Implementation approach**:
```python
# Instead of: for i in range(n)
# Use vectorized operations:
prev_points = np.roll(points, 1, axis=0)  # Previous neighbors
next_points = np.roll(points, -1, axis=0)  # Next neighbors
# Compute all forces at once using broadcasting
```

#### 2. **Component-Level Parallelism** (`_compute_forces` - line 204-225)
**Current**: Processes components sequentially

**Parallelization Strategy**:
- Process each component independently in parallel
- Use `concurrent.futures.ThreadPoolExecutor` with 56 workers
- Each thread computes forces for one component
- **Expected speedup**: Near-linear with number of components (you have 12-24 seeds = 12-24 components)

**Implementation**: Perfect candidate for thread pool since components are independent.

#### 3. **Topology Refinement** (`_refine_open_component`, `_refine_closed_component`)
**Current**: Sequential loops checking segment lengths

**Parallelization Strategy**:
- Vectorize segment length computation
- Use NumPy masks for insertion decisions
- Process multiple components in parallel
- **Expected speedup**: 5-10x

#### 4. **Main Simulation Loop** (line 170)
**Current**: Sequential iterations (can't parallelize across time steps - each depends on previous)

**Note**: Cannot parallelize iterations themselves (temporal dependency), but can parallelize within each iteration.

### Medium Priority - Rendering

#### 5. **Polyline Rasterization** (`render_scene` - line 72)
**Current**: Sequential loop over polylines

**Parallelization Strategy**:
- Render each polyline to separate canvas in parallel
- Merge results after all polylines processed
- Use `multiprocessing.Pool` or `concurrent.futures` 
- **Expected speedup**: Near-linear with number of polylines (12-24x)

#### 6. **Segment Drawing** (`_draw_segment` - line 189-200)
**Current**: Sequential segment drawing

**Parallelization Strategy**:
- Pre-compute all segment endpoints
- Batch process with NumPy vectorization where possible
- **Expected speedup**: 2-3x (limited by pixel-level writes)

### Low Priority - Already Efficient

- NumPy operations (already optimized BLAS)
- Gaussian blur (scipy.ndimage uses optimized code)
- Field sampling (already vectorized)

---

## GPU Acceleration Opportunities (CUDA Toolkit 13, RTX 5060 Ti)

### Critical - Growth Simulation

#### 1. **Force Computation Kernel**
**Why GPU**: Perfect for SIMD parallelism - each point's force computation is independent

**Implementation**:
- Use **CuPy** to mirror NumPy arrays on GPU
- Write CUDA kernel for `_component_forces`:
  - Launch 1 thread per point
  - Parallel force computation across all points
- Keep points/velocities in GPU memory between iterations
- **Expected speedup**: 50-200x for large point counts (500k+ points)

**Memory**: ~8 bytes per point (float32 x 2 for pos/vel) = ~8MB for 1M points (well within VRAM)

#### 2. **Vectorized Operations on GPU**
**Implementation**:
- Use CuPy for all NumPy operations in growth loop:
  - Velocity updates: `velocities += dt * forces`
  - Speed computations: `np.linalg.norm(velocities, axis=1)`
  - Position updates: `points += dt * velocities`
- Transfer data once at start, work entirely on GPU
- **Expected speedup**: 10-50x for bulk operations

#### 3. **Field Sampling**
**Implementation**:
- Pre-compute field on GPU
- Use texture memory for fast sampling
- **Expected speedup**: 5-10x for frequent sampling

#### 4. **Topology Refinement**
**Implementation**:
- Parallel segment length computation
- Parallel insertion flag generation
- Batch point insertion
- **Expected speedup**: 20-50x

### Medium Priority - Rendering

#### 5. **Rasterization**
**Implementation**:
- Render polylines to GPU textures
- Use compute shaders for segment drawing
- Gaussian blur on GPU (CuPy)
- **Expected speedup**: 10-30x for high-res (4K) rendering

#### 6. **Post-Processing**
**Implementation**:
- Fog mask computation on GPU
- Grain application on GPU
- Tone mapping on GPU
- **Expected speedup**: 5-10x

---

## Implementation Roadmap

### Phase 1: Quick CPU Wins (2-3 hours)
1. **Vectorize `_component_forces`** - Replace loop with NumPy broadcasting
2. **Parallelize components** - Use ThreadPoolExecutor in `_compute_forces`
3. **Vectorize topology refinement** - Use NumPy masks

**Expected total speedup**: 10-30x for growth simulation

### Phase 2: GPU Backend (1-2 days)
1. **Add CuPy dependency** (already in env.yml plan)
2. **Create GPU version of `GrowthState`** using CuPy arrays
3. **Write CUDA kernels** for force computation (or use CuPy's vectorized ops)
4. **Minimize CPU-GPU transfers** - keep data on GPU during entire simulation
5. **Add device selection** (`--device gpu` flag exists but not implemented)

**Expected total speedup**: 50-200x for growth, 10-30x for rendering

### Phase 3: Hybrid Optimization (optional)
1. **Overlap CPU/GPU work** - Start rendering while simulation completes
2. **Smart chunking** - Process very large point sets in chunks if VRAM limited
3. **Profile and tune** - Identify remaining bottlenecks

---

## Specific Code Changes Needed

### CPU Parallelization

**growth.py**:
- `_component_forces`: Replace `for i in range(n)` with vectorized NumPy operations
- `_compute_forces`: Wrap component processing in `ThreadPoolExecutor`
- `_refine_topology`: Vectorize segment length checks

**render.py**:
- `render_scene`: Process polylines in parallel, merge results

### GPU Acceleration

**growth.py**:
- Add `run_gpu_growth()` function using CuPy
- Replace NumPy arrays with CuPy arrays when `device='gpu'`
- Keep CuPy arrays on device, minimize transfers

**render.py**:
- Add GPU rasterization path (optional - CPU may be fast enough)

---

## Performance Estimates

### Current Performance (estimated)
- Growth simulation: ~20-30 minutes for 650k points, 3200 iterations
- Rendering: ~2-5 minutes for 4K

### After Phase 1 (CPU parallelization)
- Growth: ~1-3 minutes (10-30x speedup)
- Rendering: ~30 seconds - 2 minutes (5-10x speedup)
- **Total: ~2-5 minutes**

### After Phase 2 (GPU acceleration)
- Growth: ~10-30 seconds (50-200x speedup)
- Rendering: ~10-30 seconds (10-30x speedup)  
- **Total: ~20-60 seconds**

---

## Challenges & Considerations

1. **RNG State**: Need thread-safe or separate RNG per thread/GPU block
2. **Dynamic Memory**: Point insertion requires array resizing - may need chunking
3. **Convergence Check**: GPU reduction operations needed for `speeds.max()`
4. **CuPy Installation**: Ensure CUDA 13 compatibility
5. **Memory**: Large point counts (1M+) need chunking on GPU if VRAM limited

---

## Recommendation

**Start with Phase 1 (CPU parallelization)**:
- Biggest bang for buck (10-30x speedup)
- No new dependencies
- Easy to test and debug
- Can implement incrementally

**Then add Phase 2 (GPU)** if you need more:
- Will give dramatic speedups for large point counts
- More complex but very rewarding
- Your RTX 5060 Ti should handle 650k points easily

The PLAN.md already mentions GPU backend as a goal - this analysis confirms it's the right path forward!

