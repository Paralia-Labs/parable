"""Severity sweep configuration and its expansion into cases."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field, model_validator

from parable.config import (
    EvaluationConfig,
    ParadigmConfig,
    PerturbationConfig,
    RunConfig,
    ShapeConfig,
)

# Sweep name -> (PerturbationConfig attribute, min field or None, max field).
# A None min field means the level sets one scalar field.
PERTURBATION_FIELD_MAP: dict[str, tuple[str, str | None, str]] = {
    "rotation": ("rotation", "min_degrees", "max_degrees"),
    "translation": ("translation", "min_abs_mm", "max_abs_mm"),
    "mesh_decimation": ("mesh_decimation", "min_reduction", "max_reduction"),
    "mesh_discontinuity_count": ("mesh_discontinuity", "min_count", "max_count"),
    "mesh_discontinuity_length": ("mesh_discontinuity", None, "max_length_mm"),
    "mesh_duplicate_boundary_count": ("mesh_duplicate_boundary", "min_count", "max_count"),
    "mesh_duplicate_boundary_length": ("mesh_duplicate_boundary", None, "max_length_mm"),
    "gaussian_surface_noise": ("gaussian_surface_noise", "min_sigma_mm", "max_sigma_mm"),
}


class SeveritySweep(BaseModel):
    """Levels of one perturbation's severity, each run with several seeds.

    Attributes:
        enabled: Whether to include this sweep.
        levels: Severity values.
        seeds_per_level: Replicates per level.
        fixed_params: Other fields of the same perturbation, held constant.
    """

    enabled: bool = False
    levels: list[float] = Field(default_factory=list)
    seeds_per_level: int = 5
    fixed_params: dict[str, float | int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self):
        """Validates levels and replicate count."""
        if self.enabled and not self.levels:
            raise ValueError("levels required when enabled")
        if self.seeds_per_level < 1:
            raise ValueError("seeds_per_level must be >= 1")
        return self


class SweepConfig(BaseModel):
    """One sweep run: each enabled perturbation varied alone across its levels.

    The paradigm SDF backend defaults to "handrolled".

    Attributes:
        pass_threshold_pct: dr_accuracy_pct cutoff for threshold crossing in the aggregate.
    """

    run_id: str = "sweep_run"
    output_root: Path = Path("runs")
    base_seed: int = 12345
    shape: ShapeConfig = Field(default_factory=ShapeConfig)
    paradigm: ParadigmConfig = Field(
        default_factory=lambda: ParadigmConfig(sdf_backend="handrolled")
    )
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)
    perturbations: dict[str, SeveritySweep] = Field(default_factory=dict)
    pass_threshold_pct: float = 90.0

    @model_validator(mode="after")
    def _check_perturbation_keys(self):
        """Validates perturbation names and the pass threshold."""
        for perturbation in self.perturbations:
            if perturbation not in PERTURBATION_FIELD_MAP:
                raise ValueError(f"unknown perturbation {perturbation!r}")
        if not (0 < self.pass_threshold_pct <= 100):
            raise ValueError("pass_threshold_pct must be in (0, 100]")
        return self


@dataclass
class SweepCase:
    """One case of a sweep.

    Attributes:
        case_id: Case identifier.
        seed_index: Replicate slot; equal slots share seeds across levels.
        sweep_perturbation: Name of the varied perturbation.
        run_config: Configuration of this case.
    """

    case_id: str
    seed_index: int
    sweep_perturbation: str
    run_config: RunConfig = None


def _leaf_config_with_level(
    perturbation: str, level: float, fixed_params: dict[str, float | int]
) -> PerturbationConfig:
    """Builds perturbations with only `perturbation` enabled, set to `level`.

    Args:
        perturbation: Sweep name from PERTURBATION_FIELD_MAP.
        level: Severity value.
        fixed_params: Other fields of the same perturbation.

    Returns:
        The perturbation configuration.
    """
    leaf_attr, min_field, max_field = PERTURBATION_FIELD_MAP[perturbation]
    base_perturbations = PerturbationConfig()
    leaf = getattr(base_perturbations, leaf_attr)

    update = dict(fixed_params)
    update["enabled"] = True
    if min_field is None:
        update[max_field] = level
    else:
        update[min_field] = level
        update[max_field] = level
    leaf = leaf.model_copy(update=update)

    disabled_kwargs = {}
    for other_attr, _, _ in PERTURBATION_FIELD_MAP.values():
        if other_attr == leaf_attr:
            continue
        disabled_kwargs.setdefault(
            other_attr,
            getattr(base_perturbations, other_attr).model_copy(update={"enabled": False}),
        )
    disabled_kwargs[leaf_attr] = leaf
    return PerturbationConfig(**disabled_kwargs)


def _seeds_for_slot(base_seed: int, seed_index: int) -> dict[str, int]:
    """Derives stage seeds for a replicate slot from SeedSequence([base_seed, seed_index]).

    All levels and perturbations share seeds at the same slot, so only the
    swept magnitude differs between their cases.

    Args:
        base_seed: Sweep base seed.
        seed_index: Replicate slot.

    Returns:
        Seed per stage, keyed "<stage>_seed".
    """
    rng = np.random.default_rng(np.random.SeedSequence([base_seed, seed_index]))
    stages = [
        "shape",
        "pose",
        "noise",
        "decimation",
        "mesh_discontinuity",
        "mesh_duplicate_boundary",
    ]
    return {f"{stage}_seed": int(rng.integers(0, 2**31 - 1)) for stage in stages}


def expand_sweep(sweep: SweepConfig) -> list[SweepCase]:
    """Lists every case of a sweep: each enabled perturbation, level, and replicate.

    Args:
        sweep: The sweep.

    Returns:
        Cases with sequential IDs case_000001, case_000002, ...
    """
    cases: list[SweepCase] = []
    case_number = 1

    for perturbation, spec in sweep.perturbations.items():
        if not spec.enabled:
            continue
        for level in spec.levels:
            for replicate in range(spec.seeds_per_level):
                perturbations = _leaf_config_with_level(perturbation, level, spec.fixed_params)
                run_config = RunConfig(
                    run_id=sweep.run_id,
                    output_root=sweep.output_root,
                    base_seed=sweep.base_seed,
                    shape=sweep.shape,
                    perturbations=perturbations,
                    paradigm=sweep.paradigm,
                    evaluation=sweep.evaluation,
                )
                cases.append(
                    SweepCase(
                        case_id=f"case_{case_number:06d}",
                        seed_index=replicate,
                        sweep_perturbation=perturbation,
                        run_config=run_config,
                    )
                )
                case_number += 1

    return cases
