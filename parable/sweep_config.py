from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field, model_validator

from parable.config import EvaluationConfig, ParadigmConfig, PerturbationConfig, RunConfig, ShapeConfig

# Sweepable perturbation name -> (PerturbationConfig leaf attr, min field or
# None, max/single field). `min field = None` means the perturbation's
# severity drives a single scalar config field (mesh_hole/
# mesh_duplicate_faces's max_length_mm) rather than a min==max pair.
# isotropic_scale is deliberately absent -- paradigm has no scale-recovery
# mechanism to score against, so nothing would ever read its severity curve.
# See parable/CLAUDE.md's "Validation metrics -- design" for the full
# rationale.
PERTURBATION_FIELD_MAP: dict[str, tuple[str, str | None, str]] = {
    "rotation":                    ("rotation", "min_degrees", "max_degrees"),
    "translation":                 ("translation", "min_abs_mm", "max_abs_mm"),
    "mesh_decimation":             ("mesh_decimation", "min_reduction", "max_reduction"),
    "mesh_hole_count":             ("mesh_hole", "min_count", "max_count"),
    "mesh_hole_length":            ("mesh_hole", None, "max_length_mm"),
    "mesh_duplicate_faces_count":  ("mesh_duplicate_faces", "min_count", "max_count"),
    "mesh_duplicate_faces_length": ("mesh_duplicate_faces", None, "max_length_mm"),
    "gaussian_surface_noise":      ("gaussian_surface_noise", "min_sigma_mm", "max_sigma_mm"),
}


class SeveritySweep(BaseModel):
    enabled: bool = False
    levels: list[float] = Field(default_factory=list)
    seeds_per_level: int = 5
    # secondary knobs on the SAME leaf config, held constant across every
    # level of this marginal sweep -- e.g. {"max_length_mm": 10.0} when the
    # primary axis is mesh_hole_count, or {"min_count": 1, "max_count": 1}
    # when the primary axis is mesh_hole_length.
    fixed_params: dict[str, float | int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self):
        if self.enabled and not self.levels:
            raise ValueError("levels required when enabled")
        if self.seeds_per_level < 1:
            raise ValueError("seeds_per_level must be >= 1")
        return self


class ProfilePerturbationSpec(BaseModel):
    severity_value: float
    params: dict[str, float | int] = Field(default_factory=dict)


class RealisticProfile(BaseModel):
    name: str
    seeds: int = 10
    perturbations: dict[str, ProfilePerturbationSpec]

    @model_validator(mode="after")
    def _check(self):
        if len(self.perturbations) < 2:
            raise ValueError(
                "a realistic profile should combine >=2 perturbations "
                "(a single-perturbation profile is just a marginal-sweep level)"
            )
        for perturbation in self.perturbations:
            if perturbation not in PERTURBATION_FIELD_MAP:
                raise ValueError(f"unknown perturbation {perturbation!r}")
        return self


class SweepConfig(BaseModel):
    run_id: str = "sweep_run"
    output_root: Path = Path("runs")
    base_seed: int = 12345
    shape: ShapeConfig = Field(default_factory=ShapeConfig)
    # Deliberately NOT ParadigmConfig()'s own default (sdf_backend="pysdf") --
    # sweeps are where trustworthy, backend-noise-free per-severity numbers
    # matter most, and the run is already a deliberate, larger batch job, so
    # the extra cost of the deterministic "handrolled" backend is worth it
    # here specifically (unlike a plain RunConfig run, which stays on the
    # fast default). Override explicitly in a SweepConfig YAML if a
    # particular sweep needs the fast backend instead.
    paradigm: ParadigmConfig = Field(default_factory=lambda: ParadigmConfig(sdf_backend="handrolled"))
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)
    perturbations: dict[str, SeveritySweep] = Field(default_factory=dict)
    profiles: list[RealisticProfile] = Field(default_factory=list)
    # The pass/fail cutoff for dr_accuracy_pct (% of the output grid within
    # tolerance of ground truth) used by write_aggregate's threshold_crossing
    # computation for every non-invertible defect perturbation.
    # Rotation/translation keep their own axis_error_degrees/origin_error_mm
    # thresholds at aggregate.py's built-in defaults -- this field only
    # overrides the one metric the viewer's Generate form exposes as a
    # single, user-facing "pass threshold" slider.
    pass_threshold_pct: float = 90.0

    @model_validator(mode="after")
    def _check_perturbation_keys(self):
        for perturbation in self.perturbations:
            if perturbation not in PERTURBATION_FIELD_MAP:
                raise ValueError(f"unknown perturbation {perturbation!r}")
        if not (0 < self.pass_threshold_pct <= 100):
            raise ValueError("pass_threshold_pct must be in (0, 100]")
        return self


@dataclass
class SweepCase:
    case_id: str
    seed_index: int
    sweep_perturbation: str      # "" for a profile case
    sweep_profile_name: str      # "" for a marginal case
    severities: dict[str, float] = dc_field(default_factory=dict)
    run_config: RunConfig = None  # only .shape/.perturbations/.paradigm consumed by _run_one_case


def _leaf_config_with_level(sweep: SweepConfig, perturbation: str, level: float,
                            fixed_params: dict[str, float | int]):
    """Builds the PerturbationConfig for a marginal sweep case: every
    perturbation disabled except `perturbation`, whose primary field(s) are
    pinned to `level` (min==max, or the single scalar field, per
    PERTURBATION_FIELD_MAP) with any secondary knobs from fixed_params
    applied on top."""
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
    for other_perturbation, (other_attr, _, _) in PERTURBATION_FIELD_MAP.items():
        if other_attr == leaf_attr:
            continue
        disabled_kwargs.setdefault(other_attr, getattr(base_perturbations, other_attr).model_copy(update={"enabled": False}))
    disabled_kwargs[leaf_attr] = leaf
    # isotropic_scale isn't in PERTURBATION_FIELD_MAP -- keep it at its own
    # default (disabled by default; see config.py), not force-disabled here.
    return PerturbationConfig(**disabled_kwargs)


def _leaf_config_for_profile(profile: RealisticProfile) -> PerturbationConfig:
    """Builds the PerturbationConfig for a realistic-profile case: every
    perturbation in profile.perturbations enabled at its severity_value,
    everything else disabled."""
    base_perturbations = PerturbationConfig()
    disabled_kwargs = {
        attr: getattr(base_perturbations, attr).model_copy(update={"enabled": False})
        for attr in {a for a, _, _ in PERTURBATION_FIELD_MAP.values()}
    }
    for perturbation, spec in profile.perturbations.items():
        leaf_attr, min_field, max_field = PERTURBATION_FIELD_MAP[perturbation]
        update = dict(spec.params)
        update["enabled"] = True
        if min_field is None:
            update[max_field] = spec.severity_value
        else:
            update[min_field] = spec.severity_value
            update[max_field] = spec.severity_value
        # Two perturbations sharing one leaf (mesh_hole_count +
        # mesh_hole_length, e.g.) compose onto the same leaf rather than
        # overwriting it.
        current = disabled_kwargs[leaf_attr]
        disabled_kwargs[leaf_attr] = current.model_copy(update=update)
    return PerturbationConfig(**disabled_kwargs)


def _seeds_for_slot(base_seed: int, seed_index: int) -> dict[str, int]:
    """One deterministic 7-tuple of stage seeds per sweep "slot" seed_index,
    independent of perturbation/level/profile -- SeedSequence([base_seed,
    seed_index]) rather than a single continuing master_rng, so adding a new
    perturbation later doesn't reshuffle every subsequent case's seeds.

    This is a blocked/paired seeding design: every perturbation's marginal
    sweep, and every severity level within one perturbation, gets the SAME
    base synthetic limb (shape_seed) and the SAME perturbation-direction
    draws at a given seed_index -- only the swept perturbation's magnitude
    changes across levels. rng.normal(scale=sigma) = sigma *
    standard_normal_draw, and the standard-normal draw sequence from a fixed
    seed is identical regardless of the requested scale, so reusing
    noise_seed across severity levels gives a perfectly-scaled noise field
    (level 2 = 2x level 1 pointwise), not a coincidentally-different random
    pattern -- this sharply cuts variance in the resulting severity curve
    vs. independently reseeding every case.
    """
    ss = np.random.SeedSequence([base_seed, seed_index])
    rng = np.random.default_rng(ss)
    names = ["shape", "pose", "scale", "noise", "decimation", "mesh_hole", "mesh_duplicate_faces"]
    return {f"{n}_seed": int(rng.integers(0, 2**31 - 1)) for n in names}


def expand_sweep(sweep: SweepConfig) -> list[SweepCase]:
    """Expands a SweepConfig into the full ordered list of cases: marginal
    sweeps (one perturbation varied at a time, every level x seed
    combination), then realistic-profile cases (multiple perturbations
    varied together). Sequential case_ids continue the existing case_NNNNNN
    scheme -- no new directory layout; tagging lives in
    SweepCase.sweep_perturbation/sweep_profile_name/severities, surfaced as
    manifest columns by run_sweep.
    """
    cases: list[SweepCase] = []
    seed_index = 0
    case_num = 1

    for perturbation, spec in sweep.perturbations.items():
        if not spec.enabled:
            continue
        for level in spec.levels:
            for _ in range(spec.seeds_per_level):
                perturbations = _leaf_config_with_level(sweep, perturbation, level, spec.fixed_params)
                run_cfg = RunConfig(
                    run_id=sweep.run_id, output_root=sweep.output_root, base_seed=sweep.base_seed,
                    shape=sweep.shape, perturbations=perturbations, paradigm=sweep.paradigm,
                    evaluation=sweep.evaluation,
                )
                cases.append(SweepCase(
                    case_id=f"case_{case_num:06d}", seed_index=seed_index,
                    sweep_perturbation=perturbation, sweep_profile_name="",
                    severities={perturbation: level}, run_config=run_cfg,
                ))
                seed_index += 1
                case_num += 1

    for profile in sweep.profiles:
        perturbations = _leaf_config_for_profile(profile)
        for _ in range(profile.seeds):
            run_cfg = RunConfig(
                run_id=sweep.run_id, output_root=sweep.output_root, base_seed=sweep.base_seed,
                shape=sweep.shape, perturbations=perturbations, paradigm=sweep.paradigm,
                evaluation=sweep.evaluation,
            )
            severities = {perturbation: spec.severity_value for perturbation, spec in profile.perturbations.items()}
            cases.append(SweepCase(
                case_id=f"case_{case_num:06d}", seed_index=seed_index,
                sweep_perturbation="", sweep_profile_name=profile.name,
                severities=severities, run_config=run_cfg,
            ))
            seed_index += 1
            case_num += 1

    return cases
