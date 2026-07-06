from __future__ import annotations

import argparse
from pathlib import Path
import numpy as np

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
from parable.evaluation.metrics import evaluate_pose_recovery
from parable.storage.io import write_json, append_manifest_row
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
        case_json=case_dir / "case.json",
        bone_mesh=(case_dir / "bone_mesh.stl") if save_bone_mesh else None,
    )


def _run_one_case(
    run_dir: Path, case_id: str,
    shape_seed: int, pose_seed: int, scale_seed: int, noise_seed: int, decimation_seed: int, mesh_hole_seed: int,
    mesh_duplicate_faces_seed: int,
    cfg,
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
        output_dir=intermediates_dir,
    )
    write_json(paths.paradigm_result, result.__dict__)

    metrics = evaluate_pose_recovery(gt, result)
    write_json(paths.metrics, metrics)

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
        "success": metrics["success"],
        "origin_error_mm": metrics["origin_error_mm"],
        "axis_error_degrees": metrics["axis_error_degrees"],
        "failure_stage": metrics["failure_stage"],
        "runtime_seconds": metrics["runtime_seconds"],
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
                mesh_duplicate_faces_seed, cfg,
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
            }
            print(f"{case_id}: harness error: {exc}")

        append_manifest_row(manifest_path, row)

        if on_progress is not None:
            on_progress(idx + 1, cfg.num_cases, case_id)

    return run_dir


def run(config_path: Path) -> None:
    cfg = load_config(config_path)
    run_dir = run_config(
        cfg,
        on_progress=lambda done, total, case_id: print(f"{case_id} ({done}/{total})"),
    )
    print(f"Wrote run: {run_dir}")
    print(f"Manifest: {run_dir / 'manifest.csv'}")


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

    viewer_parser = sub.add_parser("viewer")
    viewer_group = viewer_parser.add_mutually_exclusive_group(required=False)
    viewer_group.add_argument("--run", type=Path, help="run directory to open first, e.g. runs/dev_run")
    viewer_group.add_argument("--config", type=Path, help="the config used to generate the run to open first")
    viewer_parser.add_argument("--host", default="127.0.0.1")
    viewer_parser.add_argument("--port", type=int, default=8801)

    args = parser.parse_args()

    if args.command == "run":
        run(args.config)
    elif args.command == "viewer":
        viewer(args.run, args.config, args.host, args.port)


if __name__ == "__main__":
    main()
