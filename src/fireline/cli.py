"""Standalone FIRELINE command line workflows (independent of the web application)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from fireline.data import prepare_dataset
from fireline.intelligence.prediction import export_blind_predictions, train_models

DEFAULT_WIND_SHIFT = {"at_offset": 12, "wind_from_deg": 270.0, "wind_speed_ms": 12.0}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fireline", description="FIRELINE offline CLI")
    commands = parser.add_subparsers(dest="command", required=True)

    prepare = commands.add_parser("prepare", help="validate and preprocess the official archive")
    prepare.add_argument("--archive", type=Path, required=True)
    prepare.add_argument("--project-root", type=Path, default=Path.cwd())

    train = commands.add_parser("train", help="train CAL01 models and calibrate physics fusion")
    train.add_argument("--project-root", type=Path, default=Path.cwd())

    infer = commands.add_parser("infer", help="generate provisional blind probability export")
    infer.add_argument("--project-root", type=Path, default=Path.cwd())
    infer.add_argument("--output", type=Path)

    simulate = commands.add_parser("simulate", help="run one containment strategy simulation")
    simulate.add_argument("--project-root", type=Path, default=Path.cwd())
    simulate.add_argument("--scenario", default="CAL01")
    simulate.add_argument("--cutoff", type=int, default=42)
    simulate.add_argument(
        "--strategy", default="optimized", choices=["none", "conventional", "optimized"]
    )
    simulate.add_argument("--seed", type=int, default=2026)
    simulate.add_argument("--steps", type=int, default=30)
    simulate.add_argument("--initial-mode", default="truth", choices=["truth", "reconstruction"])
    simulate.add_argument("--weather-source", default="reference", choices=["reference", "packets"])
    simulate.add_argument(
        "--wind-shift", action="store_true", help="inject a wind shift at step 12"
    )
    simulate.add_argument("--output", type=Path)

    benchmark = commands.add_parser("benchmark", help="compare intervention strategies")
    benchmark.add_argument("--project-root", type=Path, default=Path.cwd())
    benchmark.add_argument("--cutoff", type=int, default=42)
    benchmark.add_argument("--steps", type=int, default=30)
    benchmark.add_argument("--seeds", type=int, default=5)
    benchmark.add_argument("--tag", default="nominal")
    benchmark.add_argument("--wind-shift", action="store_true")
    benchmark.add_argument("--all", action="store_true", help="nominal, wind-shift, and blackout")

    verify = commands.add_parser("verify", help="verify required artifacts and invariants")
    verify.add_argument("--project-root", type=Path, default=Path.cwd())

    package = commands.add_parser("package", help="build the submission evidence package")
    package.add_argument("--project-root", type=Path, default=Path.cwd())

    adaption = commands.add_parser("adaption-status", help="report Adaption AI integration state")
    adaption.add_argument("--project-root", type=Path, default=Path.cwd())
    return parser


def _calibration_payload(project_root: Path) -> dict[str, Any]:
    from fireline.intelligence.forecast import calibrate_physics_fusion

    artifact = calibrate_physics_fusion(project_root)
    return {
        "physics_config": artifact["physics_config"],
        "transition_kernel": artifact["transition_kernel"],
        "fusion_weights": artifact["fusion_weights"],
        "holdout": {
            target: {
                "brier_physics_calibrated": values["physics_calibrated"]["brier_score"],
                "brier_fused": values["fused_selected"]["brier_score"],
                "brier_baseline": values["reconstruction_baseline"]["brier_score"],
                "improvement_pct": values["brier_improvement_vs_baseline_pct"],
            }
            for target, values in artifact["holdout"].items()
        },
    }


def _run_simulate(args: argparse.Namespace) -> dict[str, Any]:
    from fireline.intelligence.benchmark import run_strategy

    wind_shift = DEFAULT_WIND_SHIFT if args.wind_shift else None
    result = run_strategy(
        args.project_root,
        scenario_id=args.scenario,
        cutoff_step=args.cutoff,
        strategy=args.strategy,
        seed=args.seed,
        horizon_steps=args.steps,
        initial_mode=args.initial_mode,
        weather_source=args.weather_source,
        wind_shift=wind_shift,
        record_trace=False,
    )
    summary = {
        key: value for key, value in result.items() if key not in {"weather", "steps", "units"}
    }
    summary["final_units"] = result["units"]
    if args.output:
        destination = args.output.resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return summary


def _run_benchmark(args: argparse.Namespace) -> dict[str, Any]:
    from fireline.intelligence.benchmark import benchmark_strategies

    seeds = tuple(2026 + index for index in range(args.seeds))
    reports: dict[str, Any] = {}
    scenarios: list[tuple[str, dict[str, Any] | None]] = []
    if args.all:
        scenarios.append(("nominal", None))
        scenarios.append(("wind_shift", DEFAULT_WIND_SHIFT))
    else:
        scenarios.append(
            (
                args.tag if not args.wind_shift else f"{args.tag}_wind_shift",
                DEFAULT_WIND_SHIFT if args.wind_shift else None,
            )
        )
    for tag, shift in scenarios:
        report = benchmark_strategies(
            args.project_root,
            cutoff_step=args.cutoff,
            horizon_steps=args.steps,
            seeds=seeds,
            wind_shift=shift,
            tag=tag,
        )
        reports[tag] = {
            "by_strategy": {
                strategy: {metric: values["mean"] for metric, values in payload["metrics"].items()}
                for strategy, payload in report["by_strategy"].items()
            },
            "comparisons_vs_no_intervention": report["comparisons_vs_no_intervention"],
            "total_elapsed_seconds": report["total_elapsed_seconds"],
        }
    return reports


def _adaption_status(project_root: Path) -> dict[str, Any]:
    import os

    evidence_dir = project_root.resolve() / "experiments" / "adaption"
    runs = []
    if evidence_dir.is_dir():
        for manifest in sorted(evidence_dir.glob("*/manifest.json")):
            try:
                runs.append(json.loads(manifest.read_text()))
            except json.JSONDecodeError:
                continue
    completed = [run for run in runs if run.get("status") == "completed"]
    return {
        "status": "completed" if completed else "blocked",
        "completed_experiments": len(completed),
        "recorded_manifests": len(runs),
        "api_key_configured": bool(os.environ.get("ADAPTION_API_KEY")),
        "sdk_installed": _module_available("adaption"),
        "reason": None
        if completed
        else "Adaption AI requires owner authentication (ADAPTION_API_KEY) and a completed "
        "verified experiment before integration can be marked complete.",
        "evidence_directory": str(evidence_dir),
    }


def _module_available(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


def main() -> None:
    args = _parser().parse_args()
    root = Path(getattr(args, "project_root", Path.cwd())).resolve()
    if args.command == "prepare":
        result = prepare_dataset(args.archive, args.project_root)
        print(json.dumps({"status": "ok", **result.__dict__}, indent=2, sort_keys=True))
    elif args.command == "train":
        result = train_models(root)
        payload = {"status": "ok", **result.__dict__}
        fusion_path = root / "models" / "physics_fusion.json"
        if fusion_path.is_file():
            artifact = json.loads(fusion_path.read_text())
            payload["physics_fusion"] = {
                "fusion_weights": artifact["fusion_weights"],
                "holdout": {
                    target: {
                        "brier_fused": values["fused_selected"]["brier_score"],
                        "brier_ml": values["ml_selected"]["brier_score"],
                        "pr_auc_fused": values["fused_selected"]["pr_auc"],
                        "roc_auc_fused": values["fused_selected"]["roc_auc"],
                    }
                    for target, values in artifact["holdout"].items()
                },
            }
        print(json.dumps(payload, indent=2, sort_keys=True))
    elif args.command == "infer":
        output = export_blind_predictions(root, args.output)
        print(json.dumps({"status": "ok", "output": str(output)}, indent=2, sort_keys=True))
    elif args.command == "simulate":
        print(json.dumps({"status": "ok", **_run_simulate(args)}, indent=2, sort_keys=True))
    elif args.command == "benchmark":
        print(json.dumps({"status": "ok", **_run_benchmark(args)}, indent=2, sort_keys=True))
    elif args.command == "verify":
        from fireline.evaluation import verify_project

        report = verify_project(root)
        print(json.dumps(report, indent=2, sort_keys=True))
        raise SystemExit(0 if report["status"] == "ok" else 1)
    elif args.command == "package":
        from fireline.evaluation import build_submission_package

        manifest = build_submission_package(root)
        print(json.dumps({"status": "ok", **manifest}, indent=2, sort_keys=True))
    elif args.command == "adaption-status":
        print(json.dumps(_adaption_status(root), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
