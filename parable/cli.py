"""Command-line interface: `parable run`, `sweep`, `aggregate`, and `viewer`."""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from parable.config import load_config
from parable.evaluation.aggregate import write_aggregate
from parable.pipeline import run_config, run_sweep
from parable.sweep_config import SweepConfig
from parable.viewer.server import serve


def _print_progress(completed: int, total: int, case_id: str) -> None:
    """Prints one progress line per finished case."""
    print(f"{case_id} ({completed}/{total})")


def run(config_path: Path) -> None:
    """Runs a configuration file and prints the output locations.

    Args:
        config_path: RunConfig YAML file.
    """
    run_dir = run_config(load_config(config_path), on_progress=_print_progress)
    print(f"Wrote run: {run_dir}")
    print(f"Manifest: {run_dir / 'manifest.csv'}")


def sweep(config_path: Path) -> None:
    """Runs a sweep configuration file and prints the output locations.

    Args:
        config_path: SweepConfig YAML file.
    """
    with config_path.open("r", encoding="utf-8") as f:
        sweep_config = SweepConfig.model_validate(yaml.safe_load(f))
    run_dir = run_sweep(sweep_config, on_progress=_print_progress)
    print(f"Wrote sweep run: {run_dir}")
    print(f"Manifest: {run_dir / 'manifest.csv'}")
    print(f"Aggregate: {run_dir / 'aggregate.json'}")


def aggregate(run_dir: Path, threshold_overrides: list[str]) -> None:
    """Rewrites a run's aggregate.json.

    Args:
        run_dir: Run directory.
        threshold_overrides: Entries of the form "metric=value".
    """
    thresholds = {}
    for override in threshold_overrides:
        metric, _, value = override.partition("=")
        thresholds[metric] = float(value)
    print(f"Wrote {write_aggregate(run_dir, thresholds or None)}")


def viewer(run_dir: Path | None, config_path: Path | None, host: str, port: int) -> None:
    """Serves the viewer over the output root of a run, a config, or `runs/`.

    Args:
        run_dir: Run to open first; its parent is the output root.
        config_path: Config whose run opens first; its output root is used.
        host: Bind address.
        port: Bind port.
    """
    if config_path is not None:
        config = load_config(config_path)
        output_root, initial_run_id = config.output_root, config.run_id
    elif run_dir is not None:
        output_root, initial_run_id = run_dir.parent, run_dir.name
    else:
        output_root, initial_run_id = Path("runs"), None
    serve(output_root, initial_run_id, host=host, port=port)


def main() -> None:
    """Parses arguments and runs the selected command."""
    parser = argparse.ArgumentParser(prog="parable")
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run")
    run_parser.add_argument("--config", type=Path, required=True)

    sweep_parser = commands.add_parser("sweep")
    sweep_parser.add_argument("--config", type=Path, required=True)

    aggregate_parser = commands.add_parser("aggregate")
    aggregate_parser.add_argument(
        "--run", type=Path, required=True, help="run directory, e.g. runs/sweep_001"
    )
    aggregate_parser.add_argument(
        "--threshold",
        action="append",
        default=[],
        metavar="METRIC=VALUE",
        help="override a default acceptance threshold, e.g. --threshold dr_accuracy_pct=85",
    )

    viewer_parser = commands.add_parser("viewer")
    initial_run = viewer_parser.add_mutually_exclusive_group(required=False)
    initial_run.add_argument(
        "--run", type=Path, help="run directory to open first, e.g. runs/dev_run"
    )
    initial_run.add_argument(
        "--config", type=Path, help="the config used to generate the run to open first"
    )
    viewer_parser.add_argument("--host", default="127.0.0.1")
    viewer_parser.add_argument("--port", type=int, default=8801)

    arguments = parser.parse_args()
    if arguments.command == "run":
        run(arguments.config)
    elif arguments.command == "sweep":
        sweep(arguments.config)
    elif arguments.command == "aggregate":
        aggregate(arguments.run, arguments.threshold)
    elif arguments.command == "viewer":
        viewer(arguments.run, arguments.config, arguments.host, arguments.port)


if __name__ == "__main__":
    main()
