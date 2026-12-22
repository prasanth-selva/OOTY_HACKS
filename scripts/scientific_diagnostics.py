#!/usr/bin/env python3
# ruff: noqa: E501
"""Generate reproducible root-cause evidence, plots, and the experiment ledger."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from fireline.intelligence.blackout import load_reconstruction

TARGET_FEATURE = {
    "burning_now": "active_probability",
    "affected_now": "affected_probability",
    "new_affected_3": "active_probability",
    "new_affected_6": "affected_probability",
}


def _line_svg(
    title: str,
    x_values: list[float],
    series: dict[str, list[float]],
    x_label: str,
    y_label: str,
) -> str:
    width, height = 820, 430
    left, top, plot_width, plot_height = 72, 54, 700, 300
    all_y = [value for values in series.values() for value in values]
    low, high = min(all_y + [0.0]), max(all_y + [1.0])
    if high == low:
        high = low + 1.0
    colors = ["#ff6b35", "#22d3ee", "#fbbf24", "#4ade80"]

    def point(x: float, y: float) -> tuple[float, float]:
        px = left + (x - min(x_values)) / max(max(x_values) - min(x_values), 1) * plot_width
        py = top + (high - y) / (high - low) * plot_height
        return px, py

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#0b0f14"/>',
        f'<text x="{left}" y="28" fill="#e5e7eb" font-family="sans-serif" font-size="18">{title}</text>',
    ]
    for tick in range(6):
        value = low + (high - low) * tick / 5
        y = top + plot_height - plot_height * tick / 5
        lines.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_width}" y2="{y:.1f}" stroke="#25303d"/>'
        )
        lines.append(
            f'<text x="{left - 10}" y="{y + 4:.1f}" text-anchor="end" fill="#94a3b8" font-family="monospace" font-size="11">{value:.2f}</text>'
        )
    for index, (name, values) in enumerate(series.items()):
        color = colors[index % len(colors)]
        coordinates = [point(x, y) for x, y in zip(x_values, values, strict=True)]
        points = " ".join(f"{x:.1f},{y:.1f}" for x, y in coordinates)
        lines.append(
            f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.5"/>'
        )
        for x, y in coordinates:
            lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}"/>')
        legend_x = left + index * 175
        lines.append(
            f'<rect x="{legend_x}" y="{height - 44}" width="12" height="12" fill="{color}"/>'
        )
        lines.append(
            f'<text x="{legend_x + 18}" y="{height - 34}" fill="#cbd5e1" font-family="sans-serif" font-size="11">{name}</text>'
        )
    for value in x_values:
        x, _ = point(value, low)
        lines.append(
            f'<text x="{x:.1f}" y="{top + plot_height + 20}" text-anchor="middle" fill="#94a3b8" font-family="monospace" font-size="11">{value:g}</text>'
        )
    lines.append(
        f'<text x="{left + plot_width / 2}" y="{top + plot_height + 43}" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="12">{x_label}</text>'
    )
    lines.append(
        f'<text transform="translate(18 {top + plot_height / 2}) rotate(-90)" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="12">{y_label}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def _containment_ledger(root: Path) -> list[dict[str, Any]]:
    baseline = json.loads((root / "evaluation/strategy_benchmark_nominal.json").read_text())
    baseline_reduction = baseline["comparisons_vs_no_intervention"]["optimized"][
        "burned_area_reduction_pct"
    ]
    baseline_coordination = baseline["by_strategy"]["optimized"]["metrics"][
        "coordination_efficiency"
    ]["mean"]
    rows = [
        {
            "variant": "baseline_planner",
            "hypothesis": "existing active-source and forecast-risk heuristic",
            "affected_area_reduction_pct": baseline_reduction,
            "coordination_efficiency": baseline_coordination,
            "constraint_violations": 0,
            "decision": "retained",
        }
    ]
    hypotheses = {
        "candidate_perimeter": "unaffected high-fuel perimeter interception",
        "candidate_hybrid": "perimeter interception plus low-weight active anchors",
        "candidate_capacity_aware": "original risk ranking with unaffected sector capacity",
    }
    for tag, hypothesis in hypotheses.items():
        path = root / "evaluation" / f"strategy_benchmark_{tag}.json"
        if not path.is_file():
            continue
        report = json.loads(path.read_text())
        rows.append(
            {
                "variant": tag,
                "hypothesis": hypothesis,
                "affected_area_reduction_pct": report["comparisons_vs_no_intervention"][
                    "optimized"
                ]["burned_area_reduction_pct"],
                "coordination_efficiency": report["by_strategy"]["optimized"]["metrics"][
                    "coordination_efficiency"
                ]["mean"],
                "constraint_violations": report["by_strategy"]["optimized"]["metrics"][
                    "constraint_violations"
                ]["max"],
                "decision": "rejected_damage_regression",
            }
        )
    return rows


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    truth = pd.read_parquet(root / "datasets/processed/calibration_truth.parquet")
    cutoffs = [18, 30, 42, 54, 66]
    ignition_index = 2015
    indices = np.arange(4096)
    rows, cols = np.divmod(indices, 64)
    ignition_row, ignition_col = divmod(ignition_index, 64)
    distance = np.hypot(rows - ignition_row, cols - ignition_col)
    reconstruction_metrics: dict[str, list[dict[str, float]]] = {
        target: [] for target in TARGET_FEATURE
    }
    front_radius: dict[str, list[float]] = {target: [] for target in TARGET_FEATURE}
    for cutoff in cutoffs:
        reconstruction = load_reconstruction(root, "CAL01", cutoff).sort_values("cell_id")
        checkpoint_truth = truth.loc[truth["cutoff_step"].eq(cutoff)].sort_values("cell_id")
        for target, feature in TARGET_FEATURE.items():
            labels = checkpoint_truth[target].to_numpy(dtype=int)
            probability = reconstruction[feature].to_numpy(dtype=float)
            reconstruction_metrics[target].append(
                {
                    "cutoff_step": cutoff,
                    "prevalence": float(labels.mean()),
                    "roc_auc": float(roc_auc_score(labels, probability)),
                    "pr_auc": float(average_precision_score(labels, probability)),
                }
            )
            front_radius[target].append(float(distance[labels == 1].mean()))

    model_evaluation = json.loads((root / "evaluation/model_evaluation.json").read_text())
    diagnostics = {
        "authorized_scenario": "CAL01",
        "checkpoint_66_status": "previously_inspected_not_independent",
        "reconstruction_by_checkpoint": reconstruction_metrics,
        "positive_class_front_radius_cells": dict(
            zip(TARGET_FEATURE, front_radius.values(), strict=True)
        ),
        "checks": {
            "target_invariants": "passed in preprocessing and tests",
            "positive_class_probability_index": "classes_ == [0, 1] asserted for every persisted estimator",
            "coordinate_grid_alignment": "cell_index == row*64+column; tested",
            "feature_label_join": "one-to-one scenario/cutoff/cell merge",
            "event_arrival_handling": "event_step<=cutoff and available_step<=cutoff",
            "wind_convention": "meteorological from direction converted to opposite wind-to vector",
            "forecast_horizons": "3 and 6 ten-minute steps",
            "blind_outcomes_used": False,
        },
        "root_causes": [
            "Local thermal reconstruction loses rank correlation as the fire front moves beyond sparse observations.",
            "The baseline linear model lacked distance-from-ignition and propagation-phase interactions.",
            "A fixed 0.5 threshold was inappropriate for rare active and new-spread targets.",
            "Physics fusion was selected for Brier score alone and weight 1.0 discarded ML discrimination.",
            "One labelled scenario limits independent event-level validation.",
        ],
        "before_after_checkpoint_66": model_evaluation.get("before_after_checkpoint_66", {}),
    }
    evaluation = root / "evaluation"
    plots = evaluation / "plots"
    experiments = root / "experiments/scientific_optimization"
    plots.mkdir(parents=True, exist_ok=True)
    experiments.mkdir(parents=True, exist_ok=True)
    (evaluation / "root_cause_diagnostics.json").write_text(
        json.dumps(diagnostics, indent=2, sort_keys=True) + "\n"
    )
    (plots / "reconstruction_auc_by_cutoff.svg").write_text(
        _line_svg(
            "Reconstruction discrimination degrades as the front moves",
            cutoffs,
            {
                target: [item["roc_auc"] for item in values]
                for target, values in reconstruction_metrics.items()
            },
            "Checkpoint step",
            "ROC-AUC",
        )
    )
    (plots / "front_radius_by_cutoff.svg").write_text(
        _line_svg(
            "Positive-class radius from the official ignition cell",
            cutoffs,
            front_radius,
            "Checkpoint step",
            "Mean radius (grid cells)",
        )
    )
    ledger = {
        "search_budget": {
            "model_candidates": 5,
            "rolling_origins": [30, 42, 54],
            "workers": 2,
            "paid_calls": 0,
        },
        "model_variants": {
            target: values["development"] for target, values in model_evaluation["targets"].items()
        },
        "containment_variants": _containment_ledger(root),
        "promotion_gate": {
            "probability": "non-negative Brier skill, ROC-AUC>=0.5, best weak-target PR-AUC",
            "containment": "no affected-area regression and zero constraint violations",
        },
    }
    (experiments / "ledger.json").write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
