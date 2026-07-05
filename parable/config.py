from __future__ import annotations

from pathlib import Path
from pydantic import BaseModel, Field, model_validator
import yaml


class TranslationConfig(BaseModel):
    enabled: bool = True
    max_abs_mm: float = 100.0


class RotationConfig(BaseModel):
    enabled: bool = True
    max_degrees: float = 30.0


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
    sigma_mm: float = 0.5
    clip_mm: float | None = 2.0

    @model_validator(mode="after")
    def _check_values(self):
        if self.sigma_mm <= 0:
            raise ValueError("sigma_mm must be positive")
        if self.clip_mm is not None and self.clip_mm <= 0:
            raise ValueError("clip_mm must be positive when set")
        return self


class PerturbationConfig(BaseModel):
    translation: TranslationConfig = Field(default_factory=TranslationConfig)
    rotation: RotationConfig = Field(default_factory=RotationConfig)
    isotropic_scale: IsotropicScaleConfig = Field(default_factory=IsotropicScaleConfig)
    gaussian_surface_noise: GaussianSurfaceNoiseConfig = Field(default_factory=GaussianSurfaceNoiseConfig)


class ShapeConfig(BaseModel):
    generator: str = "openlimbtt"
    save_bone_mesh: bool = False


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
