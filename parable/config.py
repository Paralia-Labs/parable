"""Run configuration models. Field names are YAML keys."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator


class TranslationConfig(BaseModel):
    """Random rigid translation; magnitude drawn from [min_abs_mm, max_abs_mm]."""

    enabled: bool = True
    min_abs_mm: float = 0.0
    max_abs_mm: float = 100.0

    @model_validator(mode="after")
    def _check_range(self):
        """Validates field ranges."""
        if self.min_abs_mm < 0:
            raise ValueError("min_abs_mm must be >= 0")
        if self.min_abs_mm > self.max_abs_mm:
            raise ValueError("min_abs_mm must be <= max_abs_mm")
        return self


class RotationConfig(BaseModel):
    """Random rotation about a random axis; angle drawn from [min_degrees, max_degrees]."""

    enabled: bool = True
    min_degrees: float = 0.0
    max_degrees: float = 30.0

    @model_validator(mode="after")
    def _check_range(self):
        """Validates field ranges."""
        if self.min_degrees < 0:
            raise ValueError("min_degrees must be >= 0")
        if self.min_degrees > self.max_degrees:
            raise ValueError("min_degrees must be <= max_degrees")
        return self


class GaussianSurfaceNoiseConfig(BaseModel):
    """Per-vertex Gaussian noise; sigma drawn per case, offsets clipped to `clip_mm`."""

    enabled: bool = False
    min_sigma_mm: float = 0.0
    max_sigma_mm: float = 2.0
    clip_mm: float | None = 2.0

    @model_validator(mode="after")
    def _check_values(self):
        """Validates field ranges."""
        if self.min_sigma_mm < 0:
            raise ValueError("min_sigma_mm must be >= 0")
        if self.min_sigma_mm > self.max_sigma_mm:
            raise ValueError("min_sigma_mm must be <= max_sigma_mm")
        if self.clip_mm is not None and self.clip_mm <= 0:
            raise ValueError("clip_mm must be positive when set")
        return self


class MeshDecimationConfig(BaseModel):
    """Face count reduction; fraction drawn from [min_reduction, max_reduction]."""

    enabled: bool = False
    min_reduction: float = 0.1
    max_reduction: float = 0.5

    @model_validator(mode="after")
    def _check_range(self):
        """Validates field ranges."""
        if self.min_reduction < 0:
            raise ValueError("min_reduction must be >= 0")
        if self.min_reduction > self.max_reduction:
            raise ValueError("min_reduction must be <= max_reduction")
        if self.max_reduction >= 1.0:
            raise ValueError("max_reduction must be < 1.0")
        return self


class MeshDiscontinuityConfig(BaseModel):
    """Removed surface patches; count drawn per case, each up to `max_length_mm` across."""

    enabled: bool = False
    min_count: int = 0
    max_count: int = 3
    max_length_mm: float = 10.0

    @model_validator(mode="after")
    def _check_range(self):
        """Validates field ranges."""
        if self.min_count < 0:
            raise ValueError("min_count must be >= 0")
        if self.min_count > self.max_count:
            raise ValueError("min_count must be <= max_count")
        if self.max_length_mm <= 0:
            raise ValueError("max_length_mm must be positive")
        return self


class MeshDuplicateBoundaryConfig(BaseModel):
    """Duplicated surface patches; count drawn per case, each up to `max_length_mm` across."""

    enabled: bool = False
    min_count: int = 0
    max_count: int = 3
    max_length_mm: float = 10.0

    @model_validator(mode="after")
    def _check_range(self):
        """Validates field ranges."""
        if self.min_count < 0:
            raise ValueError("min_count must be >= 0")
        if self.min_count > self.max_count:
            raise ValueError("min_count must be <= max_count")
        if self.max_length_mm <= 0:
            raise ValueError("max_length_mm must be positive")
        return self


class PerturbationConfig(BaseModel):
    """All perturbations, applied in a fixed order."""

    translation: TranslationConfig = Field(default_factory=TranslationConfig)
    rotation: RotationConfig = Field(default_factory=RotationConfig)
    mesh_decimation: MeshDecimationConfig = Field(default_factory=MeshDecimationConfig)
    mesh_discontinuity: MeshDiscontinuityConfig = Field(default_factory=MeshDiscontinuityConfig)
    mesh_duplicate_boundary: MeshDuplicateBoundaryConfig = Field(
        default_factory=MeshDuplicateBoundaryConfig
    )
    gaussian_surface_noise: GaussianSurfaceNoiseConfig = Field(
        default_factory=GaussianSurfaceNoiseConfig
    )


class ShapeConfig(BaseModel):
    """Limb generator settings.

    Attributes:
        generator: Shape generator name.
        save_bone_mesh: Whether to write the bone surface.
        save_perturbation_intermediates: Whether to write each perturbation stage's mesh.
    """

    generator: str = "openlimbtt"
    save_bone_mesh: bool = False
    save_perturbation_intermediates: bool = False


class ParadigmConfig(BaseModel):
    """Paradigm invocation settings.

    Attributes:
        mode: "stub" (no paradigm call) or "api" (batch API through paralia_sdk).
        save_intermediates: Whether to save paradigm heatmaps.
        sdf_backend: Paradigm SDF backend.
    """

    mode: str = "stub"
    save_intermediates: bool = True
    sdf_backend: Literal["pysdf", "handrolled"] = "pysdf"


class EvaluationConfig(BaseModel):
    """Scoring settings.

    Attributes:
        dr_tolerance_mm: Deviation tolerance for dr_accuracy_pct. Not a clinical value.
        determinism_check_every_n_cases: Repeat paradigm on every Nth case; None disables.
    """

    dr_tolerance_mm: float = 1.0
    determinism_check_every_n_cases: int | None = None

    @model_validator(mode="after")
    def _check(self):
        """Validates field ranges."""
        if self.dr_tolerance_mm <= 0:
            raise ValueError("dr_tolerance_mm must be positive")
        if (
            self.determinism_check_every_n_cases is not None
            and self.determinism_check_every_n_cases < 1
        ):
            raise ValueError("determinism_check_every_n_cases must be >= 1 when set")
        return self


class RunConfig(BaseModel):
    """One generation run."""

    run_id: str = "dev_run"
    output_root: Path = Path("runs")
    num_cases: int = 10
    base_seed: int = 12345
    shape: ShapeConfig = Field(default_factory=ShapeConfig)
    perturbations: PerturbationConfig = Field(default_factory=PerturbationConfig)
    paradigm: ParadigmConfig = Field(default_factory=ParadigmConfig)
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)


def load_config(path: Path) -> RunConfig:
    """Loads and validates a run configuration from YAML.

    Args:
        path: YAML file path.

    Returns:
        The validated configuration.
    """
    with path.open("r", encoding="utf-8") as f:
        return RunConfig.model_validate(yaml.safe_load(f))
