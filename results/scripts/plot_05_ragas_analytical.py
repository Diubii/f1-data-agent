"""
Analyzes the 3 active RAGAS metrics (faithfulness, answerRelevancy, contextUtilization)
on the Analytical prompt set Improvement 4 runs (28, 29, 30 in \results\runs).
Excludes 'factualCorrectness' (always N/A due to missing ground-truth answers).

Generates:
1. Overall mean across all queries per metric -> mean/<metric>.{png,pdf}
2. Filtered mean on queries passing the terminal cutoff threshold
   (prioritizing supervisedScore on a 1-10 scale, otherwise judgeScore on a 0-1 scale compared
   against cutoff/10) -> filtered_mean/<metric>_cutoff_<threshold>.{png,pdf}
3. Per-query breakdown (Q1..Q6) for each model and each RAGAS metric -> per_query/<model>_<metric>.{png,pdf}

Saves all outputs to \results\graphs\05_ragas_analytical\.
"""

import json
import re
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

from plot_style import (
    MODEL_ORDER,
    MODEL_LABELS,
    MODEL_PALETTES,
    apply_thesis_style,
)

# Run IDs for Analytical Improvement 4 (runs 28, 29, 30)
TARGET_RUN_IDS = ("28", "29", "30")

# Canonical RAGAS metrics to analyze (excluding factualCorrectness)
RAGAS_METRICS_SPEC = [
    {
        "key": "faithfulness",
        "label": "Faithfulness",
        "aliases": {"faithfulness", "ragasfaithfulness"},
    },
    {
        "key": "answerRelevancy",
        "label": "Answer Relevancy",
        "aliases": {"answerrelevancy", "answerrelevance", "ragasanswerrelevancy", "ragasanswerrelevance"},
    },
    {
        "key": "contextUtilization",
        "label": "Context Utilization",
        "aliases": {"contextutilization", "ragascontextutilization"},
    },
]


def normalize_metric_key(name: str) -> str:
    """Normalizes a metric key (lowercase, alphanumeric only) for robust matching."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def prompt_cutoff_1_to_10() -> float:
    """Prompts in terminal for the minimum score cutoff on a 1–10 scale."""
    while True:
        raw = input("Enter minimum score cutoff (scale 1 - 10, e.g., 7 or 7.5): ").strip()
        raw = raw.replace(",", ".")
        try:
            val = float(raw)
            if 1.0 <= val <= 10.0:
                return val
            print("[ERROR] Please enter a value between 1 and 10.")
        except ValueError:
            print("[ERROR] Invalid input. Please enter a number (e.g., 7 or 7.5).")


def extract_model_from_filename(filename: str) -> str:
    """Extracts the model name from the JSON filename."""
    stem = Path(filename).stem
    for model_name in MODEL_ORDER:
        if model_name in stem:
            return model_name
    match = re.match(r"^\d+_[^_]+_(.+)_\d{4}-\d{2}-\d{2}T", stem)
    if match:
        return match.group(1)
    raise ValueError(f"Unable to determine model name from file: {filename}")


def load_runs_28_to_30(runs_dir: Path) -> dict[str, list[dict]]:
    """Loads runs 28, 29, and 30 from \results\runs and indexes them by model."""
    runs_by_model: dict[str, list[dict]] = {}

    for run_id in TARGET_RUN_IDS:
        matches = sorted(runs_dir.glob(f"{run_id}_*.json"))
        if not matches:
            raise FileNotFoundError(f"No file found in {runs_dir} with prefix '{run_id}_'")
        if len(matches) > 1:
            print(f"[WARNING] Multiple files found with prefix '{run_id}_', using: {matches[-1].name}")

        filepath = matches[-1]
        model_name = extract_model_from_filename(filepath.name)

        with open(filepath, "r", encoding="utf-8") as f:
            payload = json.load(f)

        runs_by_model[model_name] = payload.get("runs", [])

    return runs_by_model


def get_overall_score_10(run: dict) -> float | None:
    """
    Returns the unified score on a 1-10 scale:
    - Prioritizes 'supervisedScore' (already 1-10) when present.
    - Falls back to 'judgeScore' (0-1 scale) rescaled to 0-10 (* 10.0).
    - Returns None if both are missing.
    """
    metrics = run.get("metrics") or {}
    sup = metrics.get("supervisedScore")
    judge = metrics.get("judgeScore")

    if sup is not None:
        return float(sup)
    if judge is not None:
        return float(judge) * 10.0
    return None


def query_passes_cutoff(run: dict, cutoff_10: float) -> bool:
    """Checks whether a query meets or exceeds the 1-10 cutoff threshold."""
    score_10 = get_overall_score_10(run)
    return score_10 is not None and score_10 >= cutoff_10


def extract_ragas_value(run: dict, aliases: set[str]) -> float | None:
    """Extracts a numeric RAGAS metric value from a run matching any of the given aliases."""
    metrics = run.get("metrics") or {}
    for k, v in metrics.items():
        if normalize_metric_key(k) in aliases and v is not None:
            if isinstance(v, bool):
                return 1.0 if v else 0.0
            if isinstance(v, (int, float)):
                return float(v)
    return None


def plot_model_summary_metric(
    runs_by_model: dict[str, list[dict]],
    metric_spec: dict,
    out_base_path: Path,
    cutoff_10: float | None = None,
):
    """
    Generates a bar chart comparing the 3 models on a single RAGAS metric
    (either overall mean or filtered mean above cutoff_10).
    """
    fig, ax = plt.subplots(figsize=(7.8, 5.0))
    bar_width = 0.50
    y_top = 1.15

    models = [m for m in MODEL_ORDER if m in runs_by_model]
    x_positions = np.arange(len(models))
    x_labels = [MODEL_LABELS.get(m, m) for m in models]

    for idx, model in enumerate(models):
        palette = MODEL_PALETTES[model]
        runs = runs_by_model[model]
        values: list[float] = []

        for run in runs:
            if cutoff_10 is not None and not query_passes_cutoff(run, cutoff_10):
                continue
            val = extract_ragas_value(run, metric_spec["aliases"])
            if val is not None:
                values.append(val)

        if not values:
            ax.text(
                idx,
                y_top * 0.03,
                "N/A",
                ha="center",
                va="bottom",
                color=palette["primary"],
                fontweight="bold",
                fontsize=10,
                rotation=90,
                zorder=4,
            )
        else:
            mean_val = float(np.mean(values))
            ax.bar(
                idx,
                mean_val,
                width=bar_width,
                color=palette["primary"],
                edgecolor="white",
                linewidth=1.2,
                zorder=3,
            )

            label_text = (
                f"{mean_val:.2f}\n(n={len(values)})"
                if cutoff_10 is not None
                else f"{mean_val:.2f}"
            )
            ax.text(
                idx,
                mean_val + 0.02,
                label_text,
                ha="center",
                va="bottom",
                color="#1E293B",
                fontweight="bold",
                fontsize=9.5 if cutoff_10 is not None else 10.5,
                zorder=4,
            )

    metric_label = metric_spec["label"]
    if cutoff_10 is None:
        title = f"RAGAS {metric_label} — Mean by Model (Analytical Imp 4)"
    else:
        cutoff_str = f"{cutoff_10:g}"
        title = f"RAGAS {metric_label} — Mean by Model (Score ≥ {cutoff_str}/10)"

    ax.set_xticks(x_positions)
    ax.set_xticklabels(x_labels)
    ax.set_ylabel(f"Mean {metric_label}")
    ax.set_title(title, pad=16)
    ax.set_ylim(0, y_top)
    ax.set_yticks(np.arange(0.0, 1.01, 0.2))
    ax.yaxis.grid(True, zorder=0)

    plt.tight_layout()
    plt.savefig(out_base_path.with_suffix(".png"))
    plt.savefig(out_base_path.with_suffix(".pdf"))
    plt.close()


def plot_per_query_metric(
    model: str,
    runs: list[dict],
    metric_spec: dict,
    out_base_path: Path,
):
    """
    Generates a per-query bar chart (Q1..Q6) for a single model and a single RAGAS metric,
    including a dashed horizontal reference line for the model's mean across valid queries.
    """
    fig, ax = plt.subplots(figsize=(8.2, 5.0))
    palette = MODEL_PALETTES[model]
    bar_width = 0.52
    y_top = 1.15

    n_queries = len(runs)
    x_positions = np.arange(n_queries)
    q_labels = [f"Q{i + 1}" for i in range(n_queries)]

    valid_values: list[float] = []

    for q_idx, run in enumerate(runs):
        val = extract_ragas_value(run, metric_spec["aliases"])

        if val is None:
            ax.text(
                q_idx,
                y_top * 0.03,
                "N/A",
                ha="center",
                va="bottom",
                color=palette["primary"],
                fontweight="bold",
                fontsize=9.5,
                rotation=90,
                zorder=4,
            )
        else:
            valid_values.append(val)
            ax.bar(
                q_idx,
                val,
                width=bar_width,
                color=palette["primary"],
                edgecolor="white",
                linewidth=1.1,
                zorder=3,
            )
            ax.text(
                q_idx,
                val + 0.02,
                f"{val:.2f}",
                ha="center",
                va="bottom",
                color="#1E293B",
                fontweight="bold",
                fontsize=9.5,
                zorder=4,
            )

    if valid_values:
        mean_val = float(np.mean(valid_values))
        ax.axhline(
            mean_val,
            color="#475569",
            linestyle="--",
            linewidth=1.2,
            zorder=4,
            label=f"Mean = {mean_val:.2f}",
        )
        ax.legend(loc="upper right", framealpha=0.95)

    model_label = MODEL_LABELS.get(model, model)
    metric_label = metric_spec["label"]

    ax.set_xticks(x_positions)
    ax.set_xticklabels(q_labels)
    ax.set_xlabel("Analytical Prompt")
    ax.set_ylabel(metric_label)
    ax.set_title(f"{model_label} — RAGAS {metric_label} per Prompt (Imp 4)", pad=16)
    ax.set_ylim(0, y_top)
    ax.set_yticks(np.arange(0.0, 1.01, 0.2))
    ax.yaxis.grid(True, zorder=0)

    plt.tight_layout()
    plt.savefig(out_base_path.with_suffix(".png"))
    plt.savefig(out_base_path.with_suffix(".pdf"))
    plt.close()


def main():
    apply_thesis_style()

    cutoff_10 = prompt_cutoff_1_to_10()
    cutoff_str = f"{cutoff_10:g}"

    script_path = Path(__file__).resolve()
    scripts_dir = script_path.parent
    results_dir = scripts_dir.parent
    runs_dir = results_dir / "runs"

    script_folder_name = script_path.stem.removeprefix("plot_")
    output_dir = results_dir / "graphs" / script_folder_name
    mean_dir = output_dir / "mean"
    filtered_dir = output_dir / "filtered_mean"
    per_query_dir = output_dir / "per_query"

    mean_dir.mkdir(parents=True, exist_ok=True)
    filtered_dir.mkdir(parents=True, exist_ok=True)
    per_query_dir.mkdir(parents=True, exist_ok=True)

    runs_by_model = load_runs_28_to_30(runs_dir)
    models = [m for m in MODEL_ORDER if m in runs_by_model]

    print(
        f"\nGenerating RAGAS charts (Runs 28–30) with cutoff = {cutoff_str}/10 "
        f"(LLM >= {cutoff_10 / 10.0:.2f})...\n"
    )

    for metric_spec in RAGAS_METRICS_SPEC:
        m_key = metric_spec["key"]

        # 1. Overall mean across models
        plot_model_summary_metric(
            runs_by_model=runs_by_model,
            metric_spec=metric_spec,
            out_base_path=mean_dir / m_key,
            cutoff_10=None,
        )

        # 2. Filtered mean across models above score cutoff
        plot_model_summary_metric(
            runs_by_model=runs_by_model,
            metric_spec=metric_spec,
            out_base_path=filtered_dir / f"{m_key}_cutoff_{cutoff_str}",
            cutoff_10=cutoff_10,
        )

        # 3. Per-query breakdown (Q1..Q6) for each model
        for model in models:
            plot_per_query_metric(
                model=model,
                runs=runs_by_model[model],
                metric_spec=metric_spec,
                out_base_path=per_query_dir / f"{model}_{m_key}",
            )

    print("RAGAS charts successfully saved in:")
    print(f" - {mean_dir}")
    print(f" - {filtered_dir}")
    print(f" - {per_query_dir}")


if __name__ == "__main__":
    main()