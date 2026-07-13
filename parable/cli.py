from __future__ import annotations

import argparse
import shutil
from pathlib import Path
import numpy as np
import yaml

from paradigm.api import write_stl
from parable.config import load_config
from parable.generators.openlimbtt_adapter import generate_clean_limb
from parable.perturbations.pose import apply_pose_perturbation
from parable.perturbations.isotropic_scale import apply_isotropic_scale_perturbation
from parable.perturbations.mesh_decimation import apply_mesh_decimation_perturbation
from parable.perturbations.mesh_hole import apply_mesh_hole_perturbation
from parable.perturbations.mesh_duplicate_faces import apply_mesh_duplicate_faces_perturbation
from parable.perturbations.gaussian_surface_noise import apply_gaussian_surface_noise_perturbation
from parable.runners.paradigm_adapter import run_paradigm
from parable.evaluation.metrics import evaluate_case
from parable.evaluation.field_metrics import load_dr_grid, compute_field_metrics
from parable.evaluation.determinism import check_repeat_determinism
from parable.evaluation.aggregate import write_aggregate
from parable.storage.io import write_json, write_npy, append_manifest_row
from parable.sweep_config import SweepConfig, expand_sweep, _seeds_for_slot
from parable.types import CasePaths, GroundTruth, SyntheticCase


def build_case_paths(run_dir: Path, case_id: str, save_bone_mesh: bool) -> CasePaths:
    case_dir = run_dir / "cases" / case_id
    return CasePaths(
        case_dir=case_dir,
        clean_mesh=case_dir / "clean_mesh.stl",
        pose_mesh=case_dir / "perturbed_pose.stl",
        scale_mesh=case_dir / "perturbed_scale.stl",
        decimation_mesh=case_dir / "perturbed_decimation.stl",
        mesh_hole_mesh=case_dir / "perturbed_mesh_hole.stl",
        mesh_duplicate_faces_mesh=case_dir / "perturbed_mesh_duplicate_faces.stl",
        perturbed_mesh=case_dir / "perturbed_mesh.stl",
        paradigm_result=case_dir / "paradigm_result.json",
        metrics=case_dir / "metrics.json",
        dr_diff=case_dir / "dr_diff.npy",
        case_json=case_dir / "case.json",
        bone_mesh=(case_dir / "bone_mesh.stl") if save_bone_mesh else None,
    )


def _run_one_case(
    run_dir: Path, case_id: str,
    shape_seed: int, pose_seed: int, scale_seed: int, noise_seed: int, decimation_seed: int, mesh_hole_seed: int,
    mesh_duplicate_faces_seed: int,
    cfg,
    case_index: int = 0,
    baseline_cache: dict[tuple[int, int, int], dict] | None = None,
) -> dict:
    pose_rng = np.random.default_rng(pose_seed)
    scale_rng = np.random.default_rng(scale_seed)
    noise_rng = np.random.default_rng(noise_seed)
    decimation_rng = np.random.default_rng(decimation_seed)
    mesh_hole_rng = np.random.default_rng(mesh_hole_seed)
    mesh_duplicate_faces_rng = np.random.default_rng(mesh_duplicate_faces_seed)
    paths = build_case_paths(run_dir, case_id, cfg.shape.save_bone_mesh)

    clean_mesh, pca_coefficients = generate_clean_limb(paths.clean_mesh, shape_seed, paths.bone_mesh)
    gt = GroundTruth(shape_pca_coefficients=pca_coefficients.tolist())

    posed, gt, pose_report = apply_pose_perturbation(clean_mesh, gt, pose_rng, cfg.perturbations)
    scaled, gt, scale_report = apply_isotropic_scale_perturbation(posed, gt, scale_rng, cfg.perturbations)
    decimated, gt, decimation_report = apply_mesh_decimation_perturbation(
        scaled, gt, decimation_rng, cfg.perturbations,
    )
    holed, gt, mesh_hole_report = apply_mesh_hole_perturbation(decimated, gt, mesh_hole_rng, cfg.perturbations)
    duplicated, gt, mesh_duplicate_faces_report = apply_mesh_duplicate_faces_perturbation(
        holed, gt, mesh_duplicate_faces_rng, cfg.perturbations,
    )
    final_mesh, gt, noise_report = apply_gaussian_surface_noise_perturbation(
        duplicated, gt, noise_rng, cfg.perturbations,
    )

    # The perturbation chain above runs entirely in memory -- only the final
    # mesh is written by default. Each stage's own mesh is written too when
    # cfg.shape.save_perturbation_intermediates is set, for debugging a
    # specific perturbation.
    write_stl(final_mesh, str(paths.perturbed_mesh))
    if cfg.shape.save_perturbation_intermediates:
        write_stl(posed, str(paths.pose_mesh))
        write_stl(scaled, str(paths.scale_mesh))
        write_stl(decimated, str(paths.decimation_mesh))
        write_stl(holed, str(paths.mesh_hole_mesh))
        write_stl(duplicated, str(paths.mesh_duplicate_faces_mesh))

    defect_report = {
        "pose": pose_report,
        "isotropic_scale": scale_report,
        "mesh_decimation": decimation_report,
        "mesh_hole": mesh_hole_report,
        "mesh_duplicate_faces": mesh_duplicate_faces_report,
        "gaussian_surface_noise": noise_report,
    }

    case = SyntheticCase(
        case_id=case_id,
        shape_seed=shape_seed,
        pose_seed=pose_seed,
        scale_seed=scale_seed,
        noise_seed=noise_seed,
        decimation_seed=decimation_seed,
        mesh_hole_seed=mesh_hole_seed,
        mesh_duplicate_faces_seed=mesh_duplicate_faces_seed,
        paths=paths,
        ground_truth=gt,
        defect_report=defect_report,
    )
    write_json(paths.case_json, case.to_json_dict())

    intermediates_dir = paths.case_dir / "paradigm_intermediates"
    result = run_paradigm(
        paths.perturbed_mesh, case_id=case_id, mode=cfg.paradigm.mode,
        save_intermediates=cfg.paradigm.save_intermediates,
        output_dir=intermediates_dir, sdf_backend=cfg.paradigm.sdf_backend,
    )
    write_json(paths.paradigm_result, result.__dict__)

    # Field self-consistency + determinism are only computable in real mode,
    # with intermediates on disk to read the dr array from (paradigm.api
    # never returns the full dr array directly -- see field_metrics.py).
    # Stub mode never writes a heatmap.json, so both stay None there, same
    # as any other real-paradigm-only signal.
    field_stats = None
    dr_diff_grid_path = None
    dr_baseline_heatmap_json_path = None
    repeat_check = None

    if cfg.paradigm.mode == "api" and cfg.paradigm.save_intermediates and result.success:
        perturbed_heatmap_path = intermediates_dir / f"{case_id}_heatmap.json"

        # Skip the baseline invocation entirely when no non-invertible
        # perturbation actually touched the mesh -- an empty report dict is
        # exactly what a disabled perturbation returns (see perturbations/
        # *.py's established convention), so this means `scaled` and
        # `final_mesh` are byte-identical, and a second full pipeline
        # invocation would just recompute an already-known, uninformative
        # zero-diff result. parable's own default PerturbationConfig has
        # every non-invertible perturbation disabled, so this is the common case
        # for a plain `parable run` -- paying for a second paradigm
        # invocation there for no signal is what made runs catastrophically
        # slow. A severity-0 case in a SweepConfig marginal sweep still has
        # enabled=True (report non-empty, sigma recorded as 0.0), so this
        # still correctly computes that dose-response curve's zero point.
        non_invertible_applied = bool(decimation_report) or bool(mesh_hole_report) or bool(mesh_duplicate_faces_report) or bool(noise_report)

        if non_invertible_applied:
            # The clean baseline for field-consistency comparison is `scaled`
            # -- the mesh after pose+scale but before any non-invertible
            # defect -- not the original pre-perturbation mesh. paradigm
            # PCA-realigns every mesh to a canonical frame as its own first
            # pipeline stage, so dR lives in that canonical frame already;
            # `scaled` is what isolates exactly the non-invertible defects'
            # effect on the field. See parable/CLAUDE.md's "Validation
            # metrics -- implemented".
            #
            # `scaled` depends only on shape_seed/pose_seed/scale_seed (and
            # the pose/scale perturbation config, unchanged across one
            # perturbation's whole sweep) -- so for a sweep, sibling cases at
            # the same seed_index (sweep_config.py's blocked/paired seeding)
            # produce a byte-identical `scaled` mesh and therefore a
            # byte-identical baseline result. baseline_cache, when given,
            # lets those siblings skip the second run_paradigm call entirely
            # -- the expensive part -- and just copy the already-computed
            # heatmap.json into their own expected path instead.
            baseline_case_id = f"{case_id}_baseline"
            baseline_heatmap_path = intermediates_dir / f"{baseline_case_id}_heatmap.json"
            seed_key = (shape_seed, pose_seed, scale_seed)
            cached = baseline_cache.get(seed_key) if baseline_cache is not None else None

            if cached is not None:
                baseline_success = cached["success"]
                baseline_grid = cached["grid"]
                if baseline_success:
                    shutil.copy2(cached["heatmap_path"], baseline_heatmap_path)
            else:
                baseline_result = run_paradigm(
                    mesh=scaled, case_id=baseline_case_id, mode="api",
                    save_intermediates=True, output_dir=intermediates_dir,
                    sdf_backend=cfg.paradigm.sdf_backend,
                )
                baseline_success = baseline_result.success
                baseline_grid = None
                if baseline_success and baseline_heatmap_path.exists():
                    baseline_grid, _, _ = load_dr_grid(baseline_heatmap_path)
                if baseline_cache is not None:
                    baseline_cache[seed_key] = {
                        "success": baseline_success, "grid": baseline_grid,
                        "heatmap_path": baseline_heatmap_path,
                    }

            if baseline_success and baseline_grid is not None and perturbed_heatmap_path.exists() and baseline_heatmap_path.exists():
                perturbed_grid, _, _ = load_dr_grid(perturbed_heatmap_path)
                field_stats, diff_grid = compute_field_metrics(
                    baseline_grid, perturbed_grid, cfg.evaluation.dr_tolerance_mm,
                )
                write_npy(paths.dr_diff, diff_grid)
                dr_diff_grid_path = str(paths.dr_diff)
                dr_baseline_heatmap_json_path = str(baseline_heatmap_path)

        every_n = cfg.evaluation.determinism_check_every_n_cases
        if every_n is not None and case_index % every_n == 0 and perturbed_heatmap_path.exists():
            repeat_check = check_repeat_determinism(
                mesh_path=paths.perturbed_mesh, case_id=case_id,
                sdf_backend=cfg.paradigm.sdf_backend,
                first_heatmap_json_path=perturbed_heatmap_path,
                output_dir=intermediates_dir,
            )

    evaluation = evaluate_case(
        gt, result, cfg.paradigm.sdf_backend,
        field_metrics=field_stats,
        dr_diff_grid_path=dr_diff_grid_path,
        dr_baseline_heatmap_json_path=dr_baseline_heatmap_json_path,
        repeat_check=repeat_check,
    )
    write_json(paths.metrics, evaluation.to_json_dict())

    spatial = evaluation.dr_spatial_breakdown or {}
    return {
        "case_id": case_id,
        "shape_seed": shape_seed,
        "pose_seed": pose_seed,
        "scale_seed": scale_seed,
        "noise_seed": noise_seed,
        "decimation_seed": decimation_seed,
        "mesh_hole_seed": mesh_hole_seed,
        "mesh_duplicate_faces_seed": mesh_duplicate_faces_seed,
        "rotation_degrees": pose_report.get("rotation_degrees"),
        "translation_mm": pose_report.get("translation_mm"),
        "scale_factor": scale_report.get("scale_factor"),
        "decimation_reduction": decimation_report.get("reduction"),
        "mesh_hole_count": mesh_hole_report.get("num_holes"),
        "mesh_hole_max_length_mm": max(
            (h["actual_length_mm"] for h in mesh_hole_report.get("holes", [])), default=None,
        ),
        "mesh_duplicate_faces_count": mesh_duplicate_faces_report.get("num_duplicates"),
        "mesh_duplicate_faces_max_length_mm": max(
            (d["actual_length_mm"] for d in mesh_duplicate_faces_report.get("duplicates", [])), default=None,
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
        "dr_spatial_distal_mm": spatial.get("distal"),
        "dr_spatial_shaft_mm": spatial.get("shaft"),
        "dr_spatial_proximal_mm": spatial.get("proximal"),
        "repeat_max_abs_diff_mm": evaluation.repeat_max_abs_diff_mm,
        "repeat_bitwise_identical": evaluation.repeat_bitwise_identical,
    }


def run_config(cfg, on_progress=None, should_cancel=None) -> Path:
    """Run a full generate -> perturb -> paradigm -> evaluate batch for `cfg`.

    `on_progress(completed, total, case_id)`, if given, fires after each case
    (success or harness failure alike). `should_cancel()`, if given, is
    checked before starting each case — generation can't be interrupted
    mid-case, but stops before starting the next one. Returns the run
    directory. Shared by the CLI (`run()` below), the local devserver's
    background job worker, and the hosted API — all three just need a
    RunConfig plus optional progress/cancel hooks, not a YAML file on disk.
    """
    run_dir = cfg.output_root / cfg.run_id
    manifest_path = run_dir / "manifest.csv"
    master_rng = np.random.default_rng(cfg.base_seed)

    # Run-level metadata the viewer needs up front (e.g. whether every case in
    # this run used a fake paradigm result) that doesn't belong as a per-case
    # manifest column, since it's the same value for every row in one run.
    write_json(run_dir / "run_meta.json", {
        "run_id": cfg.run_id,
        "paradigm_mode": cfg.paradigm.mode,
        "num_cases": cfg.num_cases,
        "base_seed": cfg.base_seed,
    })

    for idx in range(cfg.num_cases):
        if should_cancel is not None and should_cancel():
            break

        case_id = f"case_{idx + 1:06d}"
        shape_seed = int(master_rng.integers(0, 2**31 - 1))
        pose_seed = int(master_rng.integers(0, 2**31 - 1))
        scale_seed = int(master_rng.integers(0, 2**31 - 1))
        noise_seed = int(master_rng.integers(0, 2**31 - 1))
        decimation_seed = int(master_rng.integers(0, 2**31 - 1))
        mesh_hole_seed = int(master_rng.integers(0, 2**31 - 1))
        mesh_duplicate_faces_seed = int(master_rng.integers(0, 2**31 - 1))

        try:
            row = _run_one_case(
                run_dir, case_id, shape_seed, pose_seed, scale_seed, noise_seed, decimation_seed, mesh_hole_seed,
                mesh_duplicate_faces_seed, cfg, case_index=idx,
            )
        except Exception as exc:
            # One case's unexpected failure shouldn't abort the rest of the
            # run — record it in the manifest (same columns, failure-shaped
            # values) and move on to the next case.
            row = {
                "case_id": case_id,
                "shape_seed": shape_seed,
                "pose_seed": pose_seed,
                "scale_seed": scale_seed,
                "noise_seed": noise_seed,
                "decimation_seed": decimation_seed,
                "mesh_hole_seed": mesh_hole_seed,
                "mesh_duplicate_faces_seed": mesh_duplicate_faces_seed,
                "rotation_degrees": None,
                "translation_mm": None,
                "scale_factor": None,
                "decimation_reduction": None,
                "mesh_hole_count": None,
                "mesh_hole_max_length_mm": None,
                "mesh_duplicate_faces_count": None,
                "mesh_duplicate_faces_max_length_mm": None,
                "noise_sigma_mm": None,
                "success": False,
                "origin_error_mm": None,
                "axis_error_degrees": None,
                "failure_stage": "harness",
                "runtime_seconds": None,
                "cap_detected": None,
                "sdf_backend": cfg.paradigm.sdf_backend,
                "dr_rms_mm": None,
                "dr_max_abs_mm": None,
                "dr_p95_abs_mm": None,
                "dr_accuracy_pct": None,
                "dr_spatial_distal_mm": None,
                "dr_spatial_shaft_mm": None,
                "dr_spatial_proximal_mm": None,
                "repeat_max_abs_diff_mm": None,
                "repeat_bitwise_identical": None,
            }
            print(f"{case_id}: harness error: {exc}")

        append_manifest_row(manifest_path, row)

        if on_progress is not None:
            on_progress(idx + 1, cfg.num_cases, case_id)

    # Any run's cases -- not just a sweep's -- can already carry recorded
    # per-perturbation severities and a dr_accuracy_pct score (whenever
    # mode="api" and a non-invertible defect had an effect); write_aggregate
    # builds the operating-envelope chart's case list from exactly that, so
    # a plain run needs this call too, not just run_sweep. Safe to call
    # unconditionally -- it's a correct, cheap no-op section when there's
    # nothing scored yet (e.g. mode="stub").
    write_aggregate(run_dir)
    return run_dir


def run_sweep(sweep: SweepConfig, on_progress=None, should_cancel=None) -> Path:
    """Runs a structured severity-level x seed-count sweep (see
    parable/sweep_config.py). Reuses _run_one_case verbatim per case -- it's
    already agnostic to run_id/num_cases/base_seed -- so this is purely an
    orchestration layer on top of the same per-case execution path
    run_config() uses. Writes 1 extra manifest column (sweep_perturbation;
    empty for a plain RunConfig run) and, at the end, writes
    runs/<run_id>/aggregate.json via evaluation/aggregate.py -- the one
    computed artifact both this run's severity curves and the viewer read,
    so they can't drift apart.
    """
    cases = expand_sweep(sweep)
    run_dir = sweep.output_root / sweep.run_id
    manifest_path = run_dir / "manifest.csv"
    # Keyed by (shape_seed, pose_seed, scale_seed) -- see _run_one_case's own
    # comment on baseline_cache. Shared across the whole sweep, not per
    # perturbation: blocked/paired seeding reuses the same seed_index (and
    # therefore the same seed tuple) across every perturbation's sweep at a
    # given replicate slot, not just within one perturbation's own levels.
    baseline_cache: dict[tuple[int, int, int], dict] = {}

    write_json(run_dir / "run_meta.json", {
        "run_id": sweep.run_id,
        "paradigm_mode": sweep.paradigm.mode,
        "num_cases": len(cases),
        "base_seed": sweep.base_seed,
        "is_sweep": True,
        "sweep_perturbations": [p for p, spec in sweep.perturbations.items() if spec.enabled],
    })

    for i, case in enumerate(cases):
        if should_cancel is not None and should_cancel():
            break

        seeds = _seeds_for_slot(sweep.base_seed, case.seed_index)
        try:
            row = _run_one_case(
                run_dir, case.case_id, seeds["shape_seed"], seeds["pose_seed"], seeds["scale_seed"],
                seeds["noise_seed"], seeds["decimation_seed"], seeds["mesh_hole_seed"],
                seeds["mesh_duplicate_faces_seed"], case.run_config, case_index=i,
                baseline_cache=baseline_cache,
            )
        except Exception as exc:
            row = {
                "case_id": case.case_id, "shape_seed": seeds["shape_seed"], "pose_seed": seeds["pose_seed"],
                "scale_seed": seeds["scale_seed"], "noise_seed": seeds["noise_seed"],
                "decimation_seed": seeds["decimation_seed"], "mesh_hole_seed": seeds["mesh_hole_seed"],
                "mesh_duplicate_faces_seed": seeds["mesh_duplicate_faces_seed"],
                "rotation_degrees": None, "translation_mm": None, "scale_factor": None,
                "decimation_reduction": None, "mesh_hole_count": None, "mesh_hole_max_length_mm": None,
                "mesh_duplicate_faces_count": None, "mesh_duplicate_faces_max_length_mm": None,
                "noise_sigma_mm": None, "success": False, "origin_error_mm": None,
                "axis_error_degrees": None, "failure_stage": "harness", "runtime_seconds": None,
                "cap_detected": None, "sdf_backend": sweep.paradigm.sdf_backend,
                "dr_rms_mm": None, "dr_max_abs_mm": None, "dr_p95_abs_mm": None, "dr_accuracy_pct": None,
                "dr_spatial_distal_mm": None, "dr_spatial_shaft_mm": None, "dr_spatial_proximal_mm": None,
                "repeat_max_abs_diff_mm": None, "repeat_bitwise_identical": None,
            }
            print(f"{case.case_id}: harness error: {exc}")

        row["sweep_perturbation"] = case.sweep_perturbation
        append_manifest_row(manifest_path, row)

        if on_progress is not None:
            on_progress(i + 1, len(cases), case.case_id)

    write_aggregate(run_dir, {"dr_accuracy_pct": sweep.pass_threshold_pct})
    return run_dir


def run(config_path: Path) -> None:
    cfg = load_config(config_path)
    run_dir = run_config(
        cfg,
        on_progress=lambda done, total, case_id: print(f"{case_id} ({done}/{total})"),
    )
    print(f"Wrote run: {run_dir}")
    print(f"Manifest: {run_dir / 'manifest.csv'}")


def sweep(config_path: Path) -> None:
    with config_path.open("r", encoding="utf-8") as f:
        sweep_cfg = SweepConfig.model_validate(yaml.safe_load(f))
    run_dir = run_sweep(
        sweep_cfg,
        on_progress=lambda done, total, case_id: print(f"{case_id} ({done}/{total})"),
    )
    print(f"Wrote sweep run: {run_dir}")
    print(f"Manifest: {run_dir / 'manifest.csv'}")
    print(f"Aggregate: {run_dir / 'aggregate.json'}")


def aggregate_cmd(run_dir: Path, threshold_overrides: list[str]) -> None:
    thresholds = {}
    for item in threshold_overrides:
        key, _, value = item.partition("=")
        thresholds[key] = float(value)
    out_path = write_aggregate(run_dir, thresholds or None)
    print(f"Wrote {out_path}")


def viewer(run_dir: Path | None, config_path: Path | None, host: str, port: int) -> None:
    # Deferred import: server.py -> jobs.py -> cli.py (for run_config) would
    # be a circular import if this were a top-level import instead.
    from parable.viewer.server import serve as serve_viewer

    # --run/--config just pick which run (if any) opens as the first tab —
    # the server always operates against the whole output_root, listing and
    # generating alongside whatever's opened initially. Neither flag given
    # is valid too: an empty output_root, no run open yet, generate from
    # the browser.
    if config_path is not None:
        cfg = load_config(config_path)
        output_root = cfg.output_root
        initial_run_id = cfg.run_id
    elif run_dir is not None:
        output_root = run_dir.parent
        initial_run_id = run_dir.name
    else:
        output_root = Path("runs")
        initial_run_id = None
    serve_viewer(output_root, initial_run_id, host=host, port=port)


def main() -> None:
    parser = argparse.ArgumentParser(prog="parable")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run")
    run_parser.add_argument("--config", type=Path, required=True)

    sweep_parser = sub.add_parser("sweep")
    sweep_parser.add_argument("--config", type=Path, required=True)

    aggregate_parser = sub.add_parser("aggregate")
    aggregate_parser.add_argument("--run", type=Path, required=True, help="run directory, e.g. runs/sweep_001")
    aggregate_parser.add_argument(
        "--threshold", action="append", default=[], metavar="METRIC=VALUE",
        help="override a default acceptance threshold, e.g. --threshold dr_accuracy_pct=85",
    )

    viewer_parser = sub.add_parser("viewer")
    viewer_group = viewer_parser.add_mutually_exclusive_group(required=False)
    viewer_group.add_argument("--run", type=Path, help="run directory to open first, e.g. runs/dev_run")
    viewer_group.add_argument("--config", type=Path, help="the config used to generate the run to open first")
    viewer_parser.add_argument("--host", default="127.0.0.1")
    viewer_parser.add_argument("--port", type=int, default=8801)

    args = parser.parse_args()

    if args.command == "run":
        run(args.config)
    elif args.command == "sweep":
        sweep(args.config)
    elif args.command == "aggregate":
        aggregate_cmd(args.run, args.threshold)
    elif args.command == "viewer":
        viewer(args.run, args.config, args.host, args.port)


if __name__ == "__main__":
    main()
