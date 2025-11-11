"""Differential growth simulation back ends."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np

from .field import VectorField

EPS = 1e-6


@dataclass
class GrowthConfig:
    """Configuration parameters for the growth simulation."""

    closed: bool = False
    seeds: int = 6
    seed_radius_px: Tuple[float, float] = (120.0, 480.0)
    points_per_seed: int = 64
    d0: float = 2.2
    insert_thresh: float = 4.18
    k_sep: float = 0.32
    k_bend: float = 0.12
    k_ext: float = 0.05
    damping: float = 0.98
    dt_initial: float = 0.15
    dt: float = 0.35
    dt_ramp_iters: int = 200
    v_max: float = 3.0
    max_points: int = 1_000_000
    max_iters: int = 5_000
    freeze_outside: bool = False
    field_stride: int = 4

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GrowthConfig":
        """Create a GrowthConfig from a plain mapping."""

        if not data:
            return cls()

        parsed: Dict[str, Any] = {}

        if "seed_radius_px" in data:
            seed_radius = data["seed_radius_px"]
            if (
                isinstance(seed_radius, (list, tuple))
                and len(seed_radius) == 2
            ):
                parsed["seed_radius_px"] = (
                    float(seed_radius[0]),
                    float(seed_radius[1]),
                )
            else:
                raise ValueError("seed_radius_px must be a list/tuple of length 2.")

        field_names = {
            "closed": None,
            "seeds": int,
            "points_per_seed": int,
            "d0": float,
            "insert_thresh": float,
            "k_sep": float,
            "k_bend": float,
            "k_ext": float,
            "damping": float,
            "dt_initial": float,
            "dt": float,
            "dt_ramp_iters": int,
            "v_max": float,
            "max_points": int,
            "max_iters": int,
            "freeze_outside": None,
            "field_stride": int,
        }

        for key, caster in field_names.items():
            if key in data and key not in parsed:
                value = data[key]
                parsed[key] = caster(value) if caster else value

        if "insert_thresh" not in parsed and "d0" in parsed:
            parsed["insert_thresh"] = 1.9 * float(parsed["d0"])

        return cls(**parsed)

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-friendly representation."""

        return {
            "closed": self.closed,
            "seeds": self.seeds,
            "seed_radius_px": list(self.seed_radius_px),
            "points_per_seed": self.points_per_seed,
            "d0": self.d0,
            "insert_thresh": self.insert_thresh,
            "k_sep": self.k_sep,
            "k_bend": self.k_bend,
            "k_ext": self.k_ext,
            "damping": self.damping,
            "dt_initial": self.dt_initial,
            "dt": self.dt,
            "dt_ramp_iters": self.dt_ramp_iters,
            "v_max": self.v_max,
            "max_points": self.max_points,
            "max_iters": self.max_iters,
            "freeze_outside": self.freeze_outside,
            "field_stride": self.field_stride,
        }


class GrowthState:
    """Mutable state of the simulation."""

    def __init__(
        self,
        components: Iterable[np.ndarray] | np.ndarray,
        velocities: Optional[Iterable[np.ndarray] | np.ndarray] = None,
    ) -> None:
        if isinstance(components, np.ndarray):
            component_arrays = [components.astype(np.float32)]
        else:
            component_arrays = [np.asarray(comp, dtype=np.float32) for comp in components]

        if not component_arrays:
            raise ValueError("At least one component with points is required.")

        if velocities is None:
            velocity_arrays = [np.zeros_like(comp) for comp in component_arrays]
        else:
            if isinstance(velocities, np.ndarray):
                velocity_arrays = [velocities.astype(np.float32)]
            else:
                velocity_arrays = [np.asarray(vel, dtype=np.float32) for vel in velocities]
            if len(velocity_arrays) != len(component_arrays):
                raise ValueError("Velocity components must match point components.")

        self.component_sizes = np.array(
            [comp.shape[0] for comp in component_arrays],
            dtype=np.int32,
        )
        self.points = np.concatenate(component_arrays, axis=0)
        self.velocities = np.concatenate(velocity_arrays, axis=0)
        self.iterations = 0

    def iter_components(self) -> Iterable[np.ndarray]:
        """Yield contiguous views over individual polyline components."""

        start = 0
        for size in self.component_sizes:
            end = start + size
            yield self.points[start:end]
            start = end


def run_cpu_growth(
    state: GrowthState,
    config: GrowthConfig,
    field: Optional[VectorField] = None,
    rng: Optional[np.random.Generator] = None,
) -> GrowthState:
    """Run the CPU differential growth simulation."""

    if rng is None:
        rng = np.random.default_rng()

    for step in range(config.max_iters):
        forces = _compute_forces(state, config, field)
        dt = _integrator_dt(config, step)

        state.velocities += dt * forces
        state.velocities *= config.damping

        speeds = np.linalg.norm(state.velocities, axis=1)
        mask = speeds > config.v_max
        if np.any(mask):
            scale = config.v_max / (speeds[mask] + EPS)
            state.velocities[mask] *= scale[:, None]

        state.points += dt * state.velocities

        inserted = _refine_topology(state, config, rng)

        state.iterations += 1

        # More lenient convergence check - allow small motions to continue
        if inserted == 0 and float(speeds.max(initial=0.0)) < 5e-4:
            break
        if state.points.shape[0] >= config.max_points:
            break

    return state


def _integrator_dt(config: GrowthConfig, step: int) -> float:
    if step >= config.dt_ramp_iters:
        return config.dt
    alpha = step / max(config.dt_ramp_iters, 1)
    return (1.0 - alpha) * config.dt_initial + alpha * config.dt


def _compute_forces(
    state: GrowthState,
    config: GrowthConfig,
    field: Optional[VectorField],
) -> np.ndarray:
    """Compute forces for all components, processing in parallel when beneficial."""
    forces = np.zeros_like(state.points)
    field_vectors = field.sample(state.points) if field is not None else None

    num_components = len(state.component_sizes)
    
    # Pre-compute component offsets for efficiency
    component_offsets = np.concatenate([[0], np.cumsum(state.component_sizes[:-1])])
    
    # For small numbers of components, sequential is fine due to overhead
    # For larger numbers (>= 4), parallel processing helps
    if num_components >= 4:
        # Parallel processing for multiple components
        def compute_component_forces(idx_and_offset):
            idx, offset = idx_and_offset
            size = state.component_sizes[idx]
            start = offset
            end = start + size
            component = state.points[start:end]
            component_field = field_vectors[start:end] if field_vectors is not None else None
            return idx, start, _component_forces(component, config, component_field)

        component_data = list(enumerate(component_offsets))
        with ThreadPoolExecutor(max_workers=min(num_components, 56)) as executor:
            results = list(executor.map(compute_component_forces, component_data))
        
        # Write results back to forces array
        for idx, start, component_forces in results:
            end = start + state.component_sizes[idx]
            forces[start:end] = component_forces

    return forces


def _component_forces(
    points: np.ndarray,
    config: GrowthConfig,
    field_vectors: Optional[np.ndarray],
) -> np.ndarray:
    """Compute forces for all points in a component using vectorized operations."""
    n = points.shape[0]
    forces = np.zeros_like(points)
    if n == 0:
        return forces
    if n < 2:
        # Single point - no neighbors, only external field
        if field_vectors is not None:
            forces[0] = config.k_ext * field_vectors[0]
        return forces

    closed = config.closed and n > 2

    # Vectorized neighbor access
    if closed:
        # Roll for circular indexing
        prev_points = np.roll(points, 1, axis=0)
        next_points = np.roll(points, -1, axis=0)
        has_prev = np.ones(n, dtype=bool)
        has_next = np.ones(n, dtype=bool)
    else:
        # Open polyline: shift arrays
        prev_points = np.roll(points, 1, axis=0)
        prev_points[0] = points[0]  # First point has no previous
        next_points = np.roll(points, -1, axis=0)
        next_points[-1] = points[-1]  # Last point has no next
        has_prev = np.ones(n, dtype=bool)
        has_prev[0] = False
        has_next = np.ones(n, dtype=bool)
        has_next[-1] = False

    # Separation forces from previous neighbor
    to_prev = points - prev_points
    dist_prev = np.linalg.norm(to_prev, axis=1, keepdims=True)
    valid_prev = (dist_prev > EPS) & has_prev[:, None]
    # Add EPS to denominator to prevent division by zero warnings
    dir_prev = np.where(valid_prev, to_prev / (dist_prev + EPS), np.zeros_like(to_prev))
    force_sep_prev = config.k_sep * (config.d0 - dist_prev) * dir_prev
    force_sep_prev = np.where(valid_prev, force_sep_prev, np.zeros_like(force_sep_prev))

    # Separation forces from next neighbor
    to_next = next_points - points
    dist_next = np.linalg.norm(to_next, axis=1, keepdims=True)
    valid_next = (dist_next > EPS) & has_next[:, None]
    # Add EPS to denominator to prevent division by zero warnings
    dir_next = np.where(valid_next, to_next / (dist_next + EPS), np.zeros_like(to_next))
    force_sep_next = config.k_sep * (config.d0 - dist_next) * (-dir_next)
    force_sep_next = np.where(valid_next, force_sep_next, np.zeros_like(force_sep_next))

    # Bending forces (curvature)
    has_both = has_prev & has_next
    if np.any(has_both):
        curvature = prev_points - 2.0 * points + next_points
        force_bend = np.where(has_both[:, None], config.k_bend * curvature, np.zeros_like(curvature))
    else:
        force_bend = np.zeros_like(points)

    # External field forces
    if field_vectors is not None:
        force_ext = config.k_ext * field_vectors
    else:
        force_ext = np.zeros_like(points)

    # Sum all forces
    forces = force_sep_prev + force_sep_next + force_bend + force_ext

    return forces


def _refine_topology(
    state: GrowthState,
    config: GrowthConfig,
    rng: np.random.Generator,
) -> int:
    remaining_capacity = max(config.max_points - state.points.shape[0], 0)
    if remaining_capacity <= 0:
        return 0

    jitter_sigma = 0.15 * config.d0

    new_points: List[np.ndarray] = []
    new_velocities: List[np.ndarray] = []
    inserted_total = 0

    start = 0
    for size in state.component_sizes:
        end = start + size
        component_points = state.points[start:end]
        component_vels = state.velocities[start:end]

        if component_points.shape[0] < 2:
            new_points.append(component_points.copy())
            new_velocities.append(component_vels.copy())
        else:
            if config.closed and component_points.shape[0] > 2:
                comp_points, comp_vels, inserted, remaining_capacity = _refine_closed_component(
                    component_points,
                    component_vels,
                    config.insert_thresh,
                    rng,
                    jitter_sigma,
                    remaining_capacity,
                )
            else:
                comp_points, comp_vels, inserted, remaining_capacity = _refine_open_component(
                    component_points,
                    component_vels,
                    config.insert_thresh,
                    rng,
                    jitter_sigma,
                    remaining_capacity,
                )
            new_points.append(comp_points)
            new_velocities.append(comp_vels)
            inserted_total += inserted

        start = end

    state.points = np.concatenate(new_points, axis=0)
    state.velocities = np.concatenate(new_velocities, axis=0)
    state.component_sizes = np.array(
        [comp.shape[0] for comp in new_points],
        dtype=np.int32,
    )

    return inserted_total


def _refine_open_component(
    points: np.ndarray,
    velocities: np.ndarray,
    threshold: float,
    rng: np.random.Generator,
    jitter_sigma: float,
    remaining: int,
) -> Tuple[np.ndarray, np.ndarray, int, int]:
    """Refine open component topology using vectorized operations."""
    n = points.shape[0]
    if n < 2:
        return points.copy(), velocities.copy(), 0, remaining

    # Vectorized segment length computation
    seg_vecs = np.diff(points, axis=0)
    seg_lens = np.linalg.norm(seg_vecs, axis=1)
    insert_mask = seg_lens > threshold
    
    # Check if any insertions are needed
    if not np.any(insert_mask) or remaining <= 0:
        return points.copy(), velocities.copy(), 0, remaining
    
    # Build new arrays - pre-allocate for efficiency (worst case: all segments insert)
    max_new_points = n + min(np.sum(insert_mask), remaining)
    new_points = np.zeros((max_new_points, 2), dtype=np.float32)
    new_vels = np.zeros((max_new_points, 2), dtype=np.float32)
    
    new_idx = 0
    inserted = 0
    remaining_cap = remaining
    
    for idx in range(n - 1):
        new_points[new_idx] = points[idx]
        new_vels[new_idx] = velocities[idx]
        new_idx += 1
        
        if insert_mask[idx] and remaining_cap > 0:
            midpoint = 0.5 * (points[idx] + points[idx + 1])
            midpoint = _apply_jitter(midpoint, points[idx], points[idx + 1], rng, jitter_sigma)
            new_points[new_idx] = midpoint
            new_vels[new_idx] = 0.5 * (velocities[idx] + velocities[idx + 1])
            new_idx += 1
            inserted += 1
            remaining_cap -= 1
    
    # Add final point
    new_points[new_idx] = points[-1]
    new_vels[new_idx] = velocities[-1]
    
    # Trim to actual size
    return new_points[:new_idx + 1], new_vels[:new_idx + 1], inserted, remaining_cap


def _refine_closed_component(
    points: np.ndarray,
    velocities: np.ndarray,
    threshold: float,
    rng: np.random.Generator,
    jitter_sigma: float,
    remaining: int,
) -> Tuple[np.ndarray, np.ndarray, int, int]:
    """Refine closed component topology using vectorized operations."""
    n = points.shape[0]
    if n < 3:
        return points.copy(), velocities.copy(), 0, remaining

    # Vectorized segment length computation for closed loop
    next_points = np.roll(points, -1, axis=0)
    seg_vecs = next_points - points
    seg_lens = np.linalg.norm(seg_vecs, axis=1)
    insert_mask = seg_lens > threshold
    
    # Check if any insertions are needed
    if not np.any(insert_mask) or remaining <= 0:
        return points.copy(), velocities.copy(), 0, remaining
    
    # Build new arrays - pre-allocate (worst case: all segments insert)
    max_new_points = n + min(np.sum(insert_mask), remaining)
    new_points = np.zeros((max_new_points, 2), dtype=np.float32)
    new_vels = np.zeros((max_new_points, 2), dtype=np.float32)
    
    new_idx = 0
    inserted = 0
    remaining_cap = remaining
    
    for idx in range(n):
        new_points[new_idx] = points[idx]
        new_vels[new_idx] = velocities[idx]
        new_idx += 1
        
        if insert_mask[idx] and remaining_cap > 0:
            next_idx = (idx + 1) % n
            midpoint = 0.5 * (points[idx] + points[next_idx])
            midpoint = _apply_jitter(midpoint, points[idx], points[next_idx], rng, jitter_sigma)
            new_points[new_idx] = midpoint
            new_vels[new_idx] = 0.5 * (velocities[idx] + velocities[next_idx])
            new_idx += 1
            inserted += 1
            remaining_cap -= 1
    
    # Trim to actual size
    return new_points[:new_idx], new_vels[:new_idx], inserted, remaining_cap


def _apply_jitter(
    midpoint: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    rng: np.random.Generator,
    sigma: float,
) -> np.ndarray:
    if sigma <= 0.0:
        return midpoint.astype(np.float32)
    tangent = b - a
    length = float(np.linalg.norm(tangent))
    if length < EPS:
        return midpoint.astype(np.float32)
    normal = np.array([-tangent[1], tangent[0]], dtype=np.float32) / length
    jitter = float(rng.normal(scale=sigma))
    return (midpoint + jitter * normal).astype(np.float32)
