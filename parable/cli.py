from __future__ import annotations

import argparse
from pathlib import Path
import numpy as np

from parable.config import load_config
from parable.generators.openlimbtt_adapter import generate_clean_limb
from parable.perturbations.pose import apply_pose_perturbation
from parable.runners.paradigm_adapter import run_paradigm
from parable.evaluation.metrics import evaluate_pose_recovery
from parable.storage.io import write_json, append_manifest_row
from parable.types import CasePaths, GroundTruth, SyntheticCase


def build_case_paths(run_dir: Path, case_id: str, save_bone_mesh: bool) -> CasePaths:
    case_dir = run_dir / "cases" / case_id
    return CasePaths(
        case_dir=case_dir,
        clean_mesh=case_dir / "clean_mesh.stl",
        perturbed_mesh=case_dir / "perturbed_mesh.stl",
        paradigm_result=case_dir / "paradigm_result.json",
        metrics=case_dir / "metrics.json",
        case_json=case_dir / "case.json",
        bone_mesh=(case_dir / "bone_mesh.stl") if save_bone_mesh else None,
    )


def _run_one_case(run_dir: Path, case_id: str, shape_seed: int, pose_seed: int, cfg) -> dict:
    pose_rng = np.random.default_rng(pose_seed)
    paths = build_case_paths(run_dir, case_id, cfg.shape.save_bone_mesh)

    pca_coefficients = generate_clean_limb(paths.clean_mesh, shape_seed, paths.bone_mesh)
    gt = GroundTruth(shape_pca_coefficients=pca_coefficients.tolist())
    gt, defect_report = apply_pose_perturbation(
        paths.clean_mesh,
        paths.perturbed_mesh,
        gt,
        pose_rng,
        cfg.perturbations,
    )

    case = SyntheticCase(
        case_id=case_id,
        shape_seed=shape_seed,
        pose_seed=pose_seed,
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
        "rotation_degrees": defect_report.get("rotation_degrees"),
        "translation_mm": defect_report.get("translation_mm"),
        "success": metrics["success"],
        "origin_error_mm": metrics["origin_error_mm"],
        "axis_error_degrees": metrics["axis_error_degrees"],
        "failure_stage": metrics["failure_stage"],
    }


def run(config_path: Path) -> None:
    cfg = load_config(config_path)
    run_dir = cfg.output_root / cfg.run_id
    manifest_path = run_dir / "manifest.csv"
    master_rng = np.random.default_rng(cfg.base_seed)

    for idx in range(cfg.num_cases):
        case_id = f"case_{idx + 1:06d}"
        shape_seed = int(master_rng.integers(0, 2**31 - 1))
        pose_seed = int(master_rng.integers(0, 2**31 - 1))

        try:
            row = _run_one_case(run_dir, case_id, shape_seed, pose_seed, cfg)
        except Exception as exc:
            # One case's unexpected failure shouldn't abort the rest of the
            # run — record it in the manifest (same columns, failure-shaped
            # values) and move on to the next case.
            row = {
                "case_id": case_id,
                "shape_seed": shape_seed,
                "pose_seed": pose_seed,
                "rotation_degrees": None,
                "translation_mm": None,
                "success": False,
                "origin_error_mm": None,
                "axis_error_degrees": None,
                "failure_stage": "harness",
            }
            print(f"{case_id}: harness error: {exc}")

        append_manifest_row(manifest_path, row)

    print(f"Wrote run: {run_dir}")
    print(f"Manifest: {manifest_path}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="parable")
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()

    if args.command == "run":
        run(args.config)


if __name__ == "__main__":
    main()
