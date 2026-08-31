from __future__ import annotations

import math
import numpy as np


def normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    if n == 0:
        raise ValueError("Cannot normalize zero-length vector")
    return v / n


def random_unit_vector(rng: np.random.Generator) -> np.ndarray:
    return normalize(rng.normal(size=3))


def rotation_matrix(axis: np.ndarray, degrees: float) -> np.ndarray:
    """Rotation matrix for `degrees` about `axis` (Rodrigues' rotation formula)."""
    axis = normalize(axis)
    theta = math.radians(degrees)
    x, y, z = axis
    c = math.cos(theta)
    s = math.sin(theta)
    C = 1 - c
    return np.array([
        [c + x*x*C, x*y*C - z*s, x*z*C + y*s],
        [y*x*C + z*s, c + y*y*C, y*z*C - x*s],
        [z*x*C - y*s, z*y*C + x*s, c + z*z*C],
    ], dtype=float)


def axis_angle_error_degrees(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    """
    Angle between two axes, in degrees, in [0, 90].

    **The `abs()` is deliberate — do not remove it.** A limb axis is undirected:
    it names a line, not an arrow. An algorithm that recovers the axis pointing
    the opposite way (dot product -1) has found exactly the right line, so that
    must score 0 degrees of error, not 180. Taking `abs()` before `acos` folds
    antiparallel onto parallel and gives that.

    Dropping the `abs()` would silently turn every correctly-recovered-but-
    flipped axis into a maximal error and corrupt every axis metric in the
    harness, without anything failing loudly.

    The `clip` guards `acos` against dot products a hair outside [-1, 1] from
    floating-point rounding in `normalize`.
    """
    av = normalize(np.array(a, dtype=float))
    bv = normalize(np.array(b, dtype=float))
    dot = float(np.clip(abs(np.dot(av, bv)), -1.0, 1.0))
    return math.degrees(math.acos(dot))
