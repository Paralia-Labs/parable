"""Vector and rotation helpers."""

from __future__ import annotations

import math

import numpy as np


def normalize(vector: np.ndarray) -> np.ndarray:
    """Returns the vector scaled to unit length.

    Args:
        vector: Nonzero vector.

    Returns:
        Unit vector.

    Raises:
        ValueError: If the vector has zero length.
    """
    length = np.linalg.norm(vector)
    if length == 0:
        raise ValueError("Cannot normalize zero-length vector")
    return vector / length


def random_unit_vector(rng: np.random.Generator) -> np.ndarray:
    """Returns a direction drawn uniformly from the unit sphere."""
    return normalize(rng.normal(size=3))


def rotation_matrix(axis: np.ndarray, degrees: float) -> np.ndarray:
    """Builds the rotation about an axis (Rodrigues' rotation formula).

    Args:
        axis: Rotation axis, any length.
        degrees: Rotation angle.

    Returns:
        Rotation matrix, shape (3, 3).
    """
    x, y, z = normalize(axis)
    theta = math.radians(degrees)
    c = math.cos(theta)
    s = math.sin(theta)
    one_minus_c = 1 - c
    return np.array(
        [
            [c + x * x * one_minus_c, x * y * one_minus_c - z * s, x * z * one_minus_c + y * s],
            [y * x * one_minus_c + z * s, c + y * y * one_minus_c, y * z * one_minus_c - x * s],
            [z * x * one_minus_c - y * s, z * y * one_minus_c + x * s, c + z * z * one_minus_c],
        ],
        dtype=float,
    )


def axis_angle_error_degrees(
    first_axis: tuple[float, float, float], second_axis: tuple[float, float, float]
) -> float:
    """Returns the angle between two undirected axes, in [0, 90] degrees.

    Antiparallel axes score 0: a limb axis is a line, not a direction.

    Args:
        first_axis: First axis, any length.
        second_axis: Second axis, any length.

    Returns:
        Angle in degrees.
    """
    first_unit = normalize(np.array(first_axis, dtype=float))
    second_unit = normalize(np.array(second_axis, dtype=float))
    cosine = float(np.clip(abs(np.dot(first_unit, second_unit)), -1.0, 1.0))
    return math.degrees(math.acos(cosine))
