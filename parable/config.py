from __future__ import annotations

from pathlib import Path
from pydantic import BaseModel, Field
import yaml


class TranslationConfig(BaseModel):
    enabled: bool = True
    max_abs_mm: float = 100.0


class RotationConfig(BaseModel):
    enabled: bool = True
    max_degrees: float = 30.0


class PerturbationConfig(BaseModel):
    translation: TranslationConfig = Field(default_factory=TranslationConfig)
    rotation: RotationConfig = Field(default_factory=RotationConfig)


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
