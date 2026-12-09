"""Case generation, perturbation, paradigm invocation, and scoring for runs and sweeps."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from paralia_sdk.geometry import write_stl

from parable.config import RunConfig
from parable.evaluation.aggregate import write_aggregate
from parable.evaluation.determinism import check_repeat_determinism
from parable.evaluation.field_metrics import compute_field_metrics, load_dr_grid
from parable.evaluation.metrics import evaluate_case
from parable.generators.openlimbtt_adapter import generate_clean_limb
from parable.perturbations.gaussian_surface_noise import apply_gaussian_surface_noise_perturbation
from parable.perturbations.mesh_decimation import apply_mesh_decimation_perturbation
from parable.perturbations.mesh_discontinuity import apply_mesh_discontinuity_perturbation
from parable.perturbations.mesh_duplicate_boundary import apply_mesh_duplicate_boundary_perturbation
from parable.perturbations.pose import apply_pose_perturbation
from parable.runners.paradigm_adapter import run_paradigm
from parable.storage.io import append_manifest_row, write_json, write_npy
from parable.sweep_config import SweepConfig, _seeds_for_slot, expand_sweep
from parable.types import CasePaths, GroundTruth, SyntheticCase

ProgressCallback = Callable[[int, int, str], None]
CancelCheck = Callable[[], bool]
BaselineCache = dict[tuple[int, int], dict]

_MAX_SEED = 2**31 - 1
_MANIFEST_RESULT_COLUMNS = (
    "rotation_degrees",
    "translation_mm",
    "decimation_reduction",
    "mesh_discontinuity_count",
    "mesh_discontinuity_avg_length_mm",
    "mesh_duplicate_boundary_count",
    "mesh_duplicate_boundary_avg_length_mm",
    "noise_sigma_mm",
    "success",
    "origin_error_mm",
    "axis_error_degrees",
    "failure_stage",
    "runtime_seconds",
    "cap_detected",
    "sdf_backend",
    "dr_rms_mm",
    "dr_max_abs_mm",
    "dr_p95_abs_mm",
    "dr_accuracy_pct",
    "dr_spatial_distal_mm",
    "dr_spatial_shaft_mm",
    "dr_spatial_proximal_mm",
    "repeat_max_abs_diff_mm",
    "repeat_bitwise_identical",
)


@dataclass
class CaseSeeds:
    """Random seed of each generation and perturbation stage of one case."""

    shape_seed: int
    pose_seed: int
    noise_seed: int
    decimation_seed: int
    mesh_discontinuity_seed: int
    mesh_duplicate_boundary_seed: int


def _mean_actual_length_mm(patch_reports: list[dict]) -> float | None:
    """Returns the mean `actual_length_mm` of a case's patches, or None without patches."""
    if not patch_reports:
        return None
    return sum(patch["actual_length_mm"] for patch in patch_reports) / len(patch_reports)


def build_case_paths(run_dir: Path, case_id: str, save_bone_mesh: bool) -> CasePaths:
    """Returns the output file locations of one case.

    Args:
        run_dir: Run directory.
        case_id: Case identifier.
        save_bone_mesh: Whether the case writes a bone mesh.

    Returns:
        The case paths.
    """
    case_dir = run_dir / "cases" / case_id
    return CasePaths(
        case_dir=case_dir,
        clean_mesh=case_dir / "clean_mesh.stl",
        pose_mesh=case_dir / "perturbed_pose.stl",
        decimation_mesh=case_dir / "perturbed_decimation.stl",
        mesh_discontinuity_mesh=case_dir / "perturbed_mesh_discontinuity.stl",
        mesh_duplicate_boundary_mesh=case_dir / "perturbed_mesh_duplicate_boundary.stl",
        perturbed_mesh=case_dir / "perturbed_mesh.stl",
        paradigm_result=case_dir / "paradigm_result.json",
        metrics=case_dir / "metrics.json",
        dr_diff=case_dir / "dr_diff.npy",
        case_json=case_dir / "case.json",
        bone_mesh=(case_dir / "bone_mesh.stl") if save_bone_mesh else None,
    )


def _compute_baseline_comparison(
    config: RunConfig,
    case_id: str,
    seeds: CaseSeeds,
    posed_mesh: object,
    paths: CasePaths,
    intermediates_dir: Path,
    perturbed_heatmap_path: Path,
    baseline_cache: BaselineCache | None,
) -> tuple[dict | None, str | None, str | None]:
    """Runs paradigm on the posed mesh and compares its dR with the perturbed run.

    The posed mesh depends only on the shape and pose seeds, so the baseline
    result is cached by those seeds and reused by sweep cases that share them.

    Args:
        config: Case configuration.
        case_id: Case identifier.
        seeds: Case seeds.
        posed_mesh: Mesh after pose perturbation, before defects.
        paths: Case paths.
        intermediates_dir: Directory of paradigm heatmaps.
        perturbed_heatmap_path: Heatmap of the perturbed run.
        baseline_cache: Baseline results by (shape seed, pose seed), or None.

    Returns:
        Field statistics, difference grid path, and baseline heatmap path;
        all None when either run produced no grid.
    """
    baseline_case_id = f"{case_id}_baseline"
    baseline_heatmap_path = intermediates_dir / f"{baseline_case_id}_heatmap.json"
    seed_key = (seeds.shape_seed, seeds.pose_seed)
    cached = baseline_cache.get(seed_key) if baseline_cache is not None else None

    if cached is not None:
        is_baseline_successful = cached["success"]
        baseline_grid = cached["grid"]
        if is_baseline_successful:
            shutil.copy2(cached["heatmap_path"], baseline_heatmap_path)
    else:
        baseline_result = run_paradigm(
            mesh=posed_mesh,
            case_id=baseline_case_id,
            mode="api",
            save_intermediates=True,
            output_dir=intermediates_dir,
            sdf_backend=config.paradigm.sdf_backend,
        )
        is_baseline_successful = baseline_result.success
        baseline_grid = None
        if is_baseline_successful and baseline_heatmap_path.exists():
            baseline_grid, _, _ = load_dr_grid(baseline_heatmap_path)
        if baseline_cache is not None:
            baseline_cache[seed_key] = {
                "success": is_baseline_successful,
                "grid": baseline_grid,
                "heatmap_path": baseline_heatmap_path,
            }

    if not (
        is_baseline_successful
        and baseline_grid is not None
        and perturbed_heatmap_path.exists()
        and baseline_heatmap_path.exists()
    ):
        return None, None, None
    perturbed_grid, _, _ = load_dr_grid(perturbed_heatmap_path)
    field_statistics, difference_grid = compute_field_metrics(
        baseline_grid, perturbed_grid, config.evaluation.dr_tolerance_mm
    )
    write_npy(paths.dr_diff, difference_grid)
    return field_statistics, str(paths.dr_diff), str(baseline_heatmap_path)


def _run_one_case(
    run_dir: Path,
    case_id: str,
    seeds: CaseSeeds,
    config: RunConfig,
    case_index: int = 0,
    baseline_cache: BaselineCache | None = None,
) -> dict:
    """Generates, perturbs, runs paradigm on, and scores one case, writing its files.

    Perturbations run in memory in a fixed order: pose, decimation,
    discontinuity, duplicate boundary, noise. A clean-baseline comparison runs
    in "api" mode with intermediates when any defect perturbation applied.

    Args:
        run_dir: Run directory.
        case_id: Case identifier.
        seeds: Case seeds.
        config: Case configuration.
        case_index: Zero-based index, used to sample determinism checks.
        baseline_cache: Shared baseline results for sweeps, or None.

    Returns:
        The manifest row.
    """
    paths = build_case_paths(run_dir, case_id, config.shape.save_bone_mesh)
    perturbations = config.perturbations

    clean_mesh, pca_coefficients = generate_clean_limb(
        paths.clean_mesh, seeds.shape_seed, paths.bone_mesh
    )
    ground_truth = GroundTruth(shape_pca_coefficients=pca_coefficients.tolist())
    posed_mesh, ground_truth, pose_report = apply_pose_perturbation(
        clean_mesh, ground_truth, np.random.default_rng(seeds.pose_seed), perturbations
    )
    decimated_mesh, ground_truth, decimation_report = apply_mesh_decimation_perturbation(
        posed_mesh, ground_truth, np.random.default_rng(seeds.decimation_seed), perturbations
    )
    holed_mesh, ground_truth, discontinuity_report = apply_mesh_discontinuity_perturbation(
        decimated_mesh,
        ground_truth,
        np.random.default_rng(seeds.mesh_discontinuity_seed),
        perturbations,
    )
    duplicated_mesh, ground_truth, duplicate_boundary_report = (
        apply_mesh_duplicate_boundary_perturbation(
            holed_mesh,
            ground_truth,
            np.random.default_rng(seeds.mesh_duplicate_boundary_seed),
            perturbations,
        )
    )
    final_mesh, ground_truth, noise_report = apply_gaussian_surface_noise_perturbation(
        duplicated_mesh, ground_truth, np.random.default_rng(seeds.noise_seed), perturbations
    )

    write_stl(final_mesh, str(paths.perturbed_mesh))
    if config.shape.save_perturbation_intermediates:
        write_stl(posed_mesh, str(paths.pose_mesh))
        write_stl(decimated_mesh, str(paths.decimation_mesh))
        write_stl(holed_mesh, str(paths.mesh_discontinuity_mesh))
        write_stl(duplicated_mesh, str(paths.mesh_duplicate_boundary_mesh))

    case = SyntheticCase(
        case_id=case_id,
        **asdict(seeds),
        paths=paths,
        ground_truth=ground_truth,
        defect_report={
            "pose": pose_report,
            "mesh_decimation": decimation_report,
            "mesh_discontinuity": discontinuity_report,
            "mesh_duplicate_boundary": duplicate_boundary_report,
            "gaussian_surface_noise": noise_report,
        },
    )
    write_json(paths.case_json, case.to_json_dict())

    intermediates_dir = paths.case_dir / "paradigm_intermediates"
    result = run_paradigm(
        paths.perturbed_mesh,
        case_id=case_id,
        mode=config.paradigm.mode,
        save_intermediates=config.paradigm.save_intermediates,
        output_dir=intermediates_dir,
        sdf_backend=config.paradigm.sdf_backend,
    )
    write_json(paths.paradigm_result, result.__dict__)

    field_statistics = dr_diff_grid_path = dr_baseline_heatmap_json_path = repeat_check = None
    if config.paradigm.mode == "api" and config.paradigm.save_intermediates and result.success:
        perturbed_heatmap_path = intermediates_dir / f"{case_id}_heatmap.json"
        # Disabled perturbations return empty reports; a sweep's severity-0 level does not.
        has_defects = any(
            [decimation_report, discontinuity_report, duplicate_boundary_report, noise_report]
        )
        if has_defects:
            field_statistics, dr_diff_grid_path, dr_baseline_heatmap_json_path = (
                _compute_baseline_comparison(
                    config,
                    case_id,
                    seeds,
                    posed_mesh,
                    paths,
                    intermediates_dir,
                    perturbed_heatmap_path,
                    baseline_cache,
                )
            )
        check_interval = config.evaluation.determinism_check_every_n_cases
        if (
            check_interval is not None
            and case_index % check_interval == 0
            and perturbed_heatmap_path.exists()
        ):
            repeat_check = check_repeat_determinism(
                mesh_path=paths.perturbed_mesh,
                case_id=case_id,
                sdf_backend=config.paradigm.sdf_backend,
                first_heatmap_json_path=perturbed_heatmap_path,
                output_dir=intermediates_dir,
            )

    evaluation = evaluate_case(
        ground_truth,
        result,
        config.paradigm.sdf_backend,
        field_metrics=field_statistics,
        dr_diff_grid_path=dr_diff_grid_path,
        dr_baseline_heatmap_json_path=dr_baseline_heatmap_json_path,
        repeat_check=repeat_check,
    )
    write_json(paths.metrics, evaluation.to_json_dict())

    spatial_breakdown = evaluation.dr_spatial_breakdown or {}
    return {
        "case_id": case_id,
        **asdict(seeds),
        "rotation_degrees": pose_report.get("rotation_degrees"),
        "translation_mm": pose_report.get("translation_mm"),
        "decimation_reduction": decimation_report.get("reduction"),
        "mesh_discontinuity_count": discontinuity_report.get("num_discontinuities"),
        "mesh_discontinuity_avg_length_mm": _mean_actual_length_mm(
            discontinuity_report.get("discontinuities", [])
        ),
        "mesh_duplicate_boundary_count": duplicate_boundary_report.get("num_duplicate_boundaries"),
        "mesh_duplicate_boundary_avg_length_mm": _mean_actual_length_mm(
            duplicate_boundary_report.get("duplicate_boundaries", [])
        ),
        "noise_sigma_mm": noise_report.get("sigma_mm"),
        "success": evaluation.success,
        "origin_error_mm": evaluation.origin_error_mm,
        "axis_error_degrees": evaluation.axis_error_degrees,
        "failure_stage": evaluation.failure_stage,
        "runtime_seconds": evaluation.runtime_seconds,
        "cap_detected": evaluation.cap_detected,
        "sdf_backend": evaluation.sdf_backend,
        "dr_rms_mm": evaluation.dr_rms_mm,
        "dr_max_abs_mm": evaluation.dr_max_abs_mm,
        "dr_p95_abs_mm": evaluation.dr_p95_abs_mm,
        "dr_accuracy_pct": evaluation.dr_accuracy_pct,
        "dr_spatial_distal_mm": spatial_breakdown.get("distal"),
        "dr_spatial_shaft_mm": spatial_breakdown.get("shaft"),
        "dr_spatial_proximal_mm": spatial_breakdown.get("proximal"),
        "repeat_max_abs_diff_mm": evaluation.repeat_max_abs_diff_mm,
        "repeat_bitwise_identical": evaluation.repeat_bitwise_identical,
    }


def _harness_failure_row(case_id: str, seeds: CaseSeeds, sdf_backend: str) -> dict:
    """Returns the manifest row of a case that raised outside paradigm."""
    row = {"case_id": case_id, **asdict(seeds)}
    row.update(dict.fromkeys(_MANIFEST_RESULT_COLUMNS))
    row.update({"success": False, "failure_stage": "harness", "sdf_backend": sdf_backend})
    return row


def _run_case_or_record_failure(
    run_dir: Path,
    case_id: str,
    seeds: CaseSeeds,
    config: RunConfig,
    case_index: int,
    baseline_cache: BaselineCache | None = None,
) -> dict:
    """Runs one case; an exception becomes a harness failure row so the run continues."""
    try:
        return _run_one_case(
            run_dir, case_id, seeds, config, case_index=case_index, baseline_cache=baseline_cache
        )
    except Exception as e:
        print(f"{case_id}: harness error: {e}")
        return _harness_failure_row(case_id, seeds, config.paradigm.sdf_backend)


def run_config(
    config: RunConfig,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancelCheck | None = None,
) -> Path:
    """Runs every case of a run and writes the manifest and aggregate.

    Stage seeds are drawn from `base_seed` in a fixed order per case, so
    enabling a stage does not change other stages' seeds.

    Args:
        config: Run configuration.
        on_progress: Called with (completed, total, case_id) after each case.
        should_cancel: Checked before each case; True stops the run.

    Returns:
        The run directory.
    """
    run_dir = config.output_root / config.run_id
    manifest_path = run_dir / "manifest.csv"
    master_rng = np.random.default_rng(config.base_seed)
    write_json(
        run_dir / "run_meta.json",
        {
            "run_id": config.run_id,
            "paradigm_mode": config.paradigm.mode,
            "num_cases": config.num_cases,
            "base_seed": config.base_seed,
        },
    )

    for case_index in range(config.num_cases):
        if should_cancel is not None and should_cancel():
            break
        case_id = f"case_{case_index + 1:06d}"
        seeds = CaseSeeds(*(int(master_rng.integers(0, _MAX_SEED)) for _ in range(6)))
        append_manifest_row(
            manifest_path,
            _run_case_or_record_failure(run_dir, case_id, seeds, config, case_index),
        )
        if on_progress is not None:
            on_progress(case_index + 1, config.num_cases, case_id)

    write_aggregate(run_dir)
    return run_dir


def run_sweep(
    sweep: SweepConfig,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancelCheck | None = None,
) -> Path:
    """Runs every case of a sweep and writes the manifest and aggregate.

    Adds a `sweep_perturbation` manifest column. Baseline results are shared
    across all cases with equal shape and pose seeds.

    Args:
        sweep: Sweep configuration.
        on_progress: Called with (completed, total, case_id) after each case.
        should_cancel: Checked before each case; True stops the sweep.

    Returns:
        The run directory.
    """
    cases = expand_sweep(sweep)
    run_dir = sweep.output_root / sweep.run_id
    manifest_path = run_dir / "manifest.csv"
    baseline_cache: BaselineCache = {}
    write_json(
        run_dir / "run_meta.json",
        {
            "run_id": sweep.run_id,
            "paradigm_mode": sweep.paradigm.mode,
            "num_cases": len(cases),
            "base_seed": sweep.base_seed,
            "is_sweep": True,
            "sweep_perturbations": [
                name
                for name, severity_sweep in sweep.perturbations.items()
                if severity_sweep.enabled
            ],
        },
    )

    for case_index, case in enumerate(cases):
        if should_cancel is not None and should_cancel():
            break
        seeds = CaseSeeds(**_seeds_for_slot(sweep.base_seed, case.seed_index))
        row = _run_case_or_record_failure(
            run_dir, case.case_id, seeds, case.run_config, case_index, baseline_cache
        )
        row["sweep_perturbation"] = case.sweep_perturbation
        append_manifest_row(manifest_path, row)
        if on_progress is not None:
            on_progress(case_index + 1, len(cases), case.case_id)

    write_aggregate(run_dir, {"dr_accuracy_pct": sweep.pass_threshold_pct})
    return run_dir
