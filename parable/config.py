from __future__ import annotations

from pathlib import Path
from pydantic import BaseModel, Field, model_validator
import yaml


class TranslationConfig(BaseModel):
    enabled: bool = True
    min_abs_mm: float = 0.0
    max_abs_mm: float = 100.0

    @model_validator(mode="after")
    def _check_range(self):
        if self.min_abs_mm < 0:
            raise ValueError("min_abs_mm must be >= 0")
        if self.min_abs_mm > self.max_abs_mm:
            raise ValueError("min_abs_mm must be <= max_abs_mm")
        return self


class RotationConfig(BaseModel):
    enabled: bool = True
    min_degrees: float = 0.0
    max_degrees: float = 30.0

    @model_validator(mode="after")
    def _check_range(self):
        if self.min_degrees < 0:
            raise ValueError("min_degrees must be >= 0")
        if self.min_degrees > self.max_degrees:
            raise ValueError("min_degrees must be <= max_degrees")
        return self


class IsotropicScaleConfig(BaseModel):
    enabled: bool = False
    min_factor: float = 0.95
    max_factor: float = 1.05

    @model_validator(mode="after")
    def _check_range(self):
        if self.min_factor <= 0:
            raise ValueError("min_factor must be positive")
        if self.min_factor > self.max_factor:
            raise ValueError("min_factor must be <= max_factor")
        return self


class GaussianSurfaceNoiseConfig(BaseModel):
    enabled: bool = False
    min_sigma_mm: float = 0.0
    max_sigma_mm: float = 2.0
    clip_mm: float | None = 2.0

    @model_validator(mode="after")
    def _check_values(self):
        if self.min_sigma_mm < 0:
            raise ValueError("min_sigma_mm must be >= 0")
        if self.min_sigma_mm > self.max_sigma_mm:
            raise ValueError("min_sigma_mm must be <= max_sigma_mm")
        if self.clip_mm is not None and self.clip_mm <= 0:
            raise ValueError("clip_mm must be positive when set")
        return self


class MeshDecimationConfig(BaseModel):
    enabled: bool = False
    min_reduction: float = 0.1
    max_reduction: float = 0.5

    @model_validator(mode="after")
    def _check_range(self):
        if self.min_reduction < 0:
            raise ValueError("min_reduction must be >= 0")
        if self.min_reduction > self.max_reduction:
            raise ValueError("min_reduction must be <= max_reduction")
        if self.max_reduction >= 1.0:
            raise ValueError("max_reduction must be < 1.0")
        return self


class MeshHoleConfig(BaseModel):
    enabled: bool = False
    min_count: int = 0
    max_count: int = 3
    max_length_mm: float = 10.0

    @model_validator(mode="after")
    def _check_range(self):
        if self.min_count < 0:
            raise ValueError("min_count must be >= 0")
        if self.min_count > self.max_count:
            raise ValueError("min_count must be <= max_count")
        if self.max_length_mm <= 0:
            raise ValueError("max_length_mm must be positive")
        return self


class MeshDuplicateFacesConfig(BaseModel):
    enabled: bool = False
    min_count: int = 0
    max_count: int = 3
    max_length_mm: float = 10.0

    @model_validator(mode="after")
    def _check_range(self):
        if self.min_count < 0:
            raise ValueError("min_count must be >= 0")
        if self.min_count > self.max_count:
            raise ValueError("min_count must be <= max_count")
        if self.max_length_mm <= 0:
            raise ValueError("max_length_mm must be positive")
        return self


class PerturbationConfig(BaseModel):
    translation: TranslationConfig = Field(default_factory=TranslationConfig)
    rotation: RotationConfig = Field(default_factory=RotationConfig)
    isotropic_scale: IsotropicScaleConfig = Field(default_factory=IsotropicScaleConfig)
    mesh_decimation: MeshDecimationConfig = Field(default_factory=MeshDecimationConfig)
    mesh_hole: MeshHoleConfig = Field(default_factory=MeshHoleConfig)
    mesh_duplicate_faces: MeshDuplicateFacesConfig = Field(default_factory=MeshDuplicateFacesConfig)
    gaussian_surface_noise: GaussianSurfaceNoiseConfig = Field(default_factory=GaussianSurfaceNoiseConfig)


class ShapeConfig(BaseModel):
    generator: str = "openlimbtt"
    save_bone_mesh: bool = False
    # The perturbation chain runs entirely in memory by default (fast path) --
    # set this to also write each stage's mesh to disk (perturbed_pose.stl,
    # perturbed_scale.stl, etc.) for debugging a specific perturbation.
    save_perturbation_intermediates: bool = False


class ParadigmConfig(BaseModel):
    mode: str = "stub"
    save_intermediates: bool = True


class RunConfig(BaseModel):
    run_id: str = "dev_run"
    output_root: Path = Path("runs")
    num_cases: int = 10
    base_seed: int = 12345
    shape: ShapeConfig = Field(default_factory=ShapeConfig)
    perturbations: PerturbationConfig = Field(default_factory=PerturbationConfig)
    paradigm: ParadigmConfig = Field(default_factory=ParadigmConfig)


def load_config(path: Path) -> RunConfig:
    with path.open("r", encoding="utf-8") as f:
        return RunConfig.model_validate(yaml.safe_load(f))
