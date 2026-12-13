"""
Compares improvement levels 1, 3, and 4 on the Analytical prompt set (runs 22–30 in \results\runs)
grouping bars by model (llama3.2-3b, qwen3.5-4b, gemini-3.5-flash-lite)
and coloring them using the same progressive improvement palette (IMPROVEMENT_PALETTES in plot_style.py).

Excludes the 4 RAGAS metrics (faithfulness, answerRelevancy, contextUtilization, factualCorrectness),
which are handled in a dedicated script.

Generates for every remaining metric (including judgeScore, judgePass, supervisedScore, and the
composite overallScore on a 1-10 scale):
1. Overall mean across all queries -> mean/<metric>.{png,pdf}
2. Filtered mean on queries passing the terminal cutoff threshold
   (prioritizing supervisedScore on a 1-10 scale, otherwise judgeScore on a 0-1 scale compared
   against cutoff/10) -> filtered_mean/<metric>_cutoff_<threshold>.{png,pdf}

Saves all outputs to \results\graphs\04_analytical_improvements\.
"""

import json
import re
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

from plot_style import (
    MODEL_ORDER,
    MODEL_LABELS,
    IMPROVEMENT_PALETTES,
    apply_thesis_style,
)

# Run IDs included in this comparison (3 runs per improvement level: 22..30)
TARGET_RUN_IDS = tuple(str(i) for i in range(22, 31))

# Improvement levels present in the Analytical prompt set (imp2 was skipped)
ANALYTICAL_IMP_ORDER = ["imp1", "imp3", "imp4"]

ANALYTICAL_IMP_LABELS = {
    "imp1": "Improvement 1 (Runs 22–24)",
    "imp3": "Improvement 3 (Runs 25–27)",
    "imp4": "Improvement 4 (Runs 28–30)",
}

# Normalized names of the 4 RAGAS metrics to exclude from this script
RAGAS_METRICS_NORMALIZED = {
    "faithfulness",
    "answerrelevancy",
    "answerrelevance",
    "contextutilization",
    "factualcorrectness",
}

OVERALL_METRIC_NAME = "overallScore"


def normalize_metric_key(name: str) -> str:
    """Normalizes a metric key (lowercase, alphanumeric only) for robust matching."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def is_ragas_metric(name: str) -> bool:
    """Returns True if the metric belongs to the 4 RAGAS metrics."""
    norm = normalize_metric_key(name)
    return norm in RAGAS_METRICS_NORMALIZED or norm.startswith("ragas")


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


def extract_improvement_from_filename(filename: str) -> str:
    """
    Extracts the improvement level ('imp1', 'imp3', 'imp4') from the filename
    (supports both 'imp1' and 'improvement-1' / 'improvement1' naming patterns).
    """
    stem = Path(filename).stem.lower()
    match = re.search(r"(?:improvement[-_]?|imp)([134])(?:[^0-9]|$)", stem)
    if match:
        return f"imp{match.group(1)}"

    # Fallback based on campaign ID prefix (22-24 -> imp1, 25-27 -> imp3, 28-30 -> imp4)
    id_match = re.match(r"^(\d+)_", stem)
    if id_match:
        run_id = int(id_match.group(1))
        if 22 <= run_id <= 24:
            return "imp1"
        if 25 <= run_id <= 27:
            return "imp3"
        if 28 <= run_id <= 30:
            return "imp4"

    raise ValueError(f"Unable to determine improvement level from file: {filename}")


def load_analytical_runs(runs_dir: Path) -> dict[str, dict[str, list[dict]]]:
    """
    Loads runs 22–30 from \results\runs and indexes them as:
    data[improvement_key][model_name] = list_of_runs
    """
    all_data: dict[str, dict[str, list[dict]]] = {imp: {} for imp in ANALYTICAL_IMP_ORDER}

    for run_id in TARGET_RUN_IDS:
        matches = sorted(runs_dir.glob(f"{run_id}_*.json"))
        if not matches:
            raise FileNotFoundError(f"No file found in {runs_dir} with prefix '{run_id}_'")
        if len(matches) > 1:
            print(f"[WARNING] Multiple files found with prefix '{run_id}_', using: {matches[-1].name}")

        filepath = matches[-1]
        model_name = extract_model_from_filename(filepath.name)
        imp_key = extract_improvement_from_filename(filepath.name)

        with open(filepath, "r", encoding="utf-8") as f:
            payload = json.load(f)

        all_data[imp_key][model_name] = payload.get("runs", [])

    return all_data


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


def to_numeric_metric(value) -> float | None:
    """Converts numeric or boolean metric values to float (ignores None/strings)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def discover_non_ragas_metrics(all_data: dict[str, dict[str, list[dict]]]) -> list[str]:
    """
    Collects all numeric/boolean non-RAGAS metrics present in the JSON files in order of appearance,
    prepending 'overallScore' at the top of the list.
    """
    ordered_metrics: list[str] = [OVERALL_METRIC_NAME]
    seen: set[str] = {OVERALL_METRIC_NAME}

    for imp_key in ANALYTICAL_IMP_ORDER:
        for model in MODEL_ORDER:
            for run in all_data.get(imp_key, {}).get(model, []):
                metrics = run.get("metrics") or {}
                for m_name, m_val in metrics.items():
                    if m_name in seen or is_ragas_metric(m_name):
                        continue
                    if to_numeric_metric(m_val) is not None:
                        seen.add(m_name)
                        ordered_metrics.append(m_name)

    return ordered_metrics


def compute_metric_matrix(
    all_data: dict[str, dict[str, list[dict]]],
    metric_name: str,
    cutoff_10: float | None = None,
) -> dict[str, dict[str, tuple[float | None, int]]]:
    """
    Returns matrix[model][imp_key] = (mean, valid_query_count).
    When cutoff_10 is set, includes only runs meeting the threshold.
    """
    results: dict[str, dict[str, tuple[float | None, int]]] = {m: {} for m in MODEL_ORDER}

    for model in MODEL_ORDER:
        for imp_key in ANALYTICAL_IMP_ORDER:
            runs = all_data.get(imp_key, {}).get(model, [])
            values: list[float] = []

            for run in runs:
                if cutoff_10 is not None and not query_passes_cutoff(run, cutoff_10):
                    continue

                if metric_name == OVERALL_METRIC_NAME:
                    num_val = get_overall_score_10(run)
                else:
                    metrics = run.get("metrics") or {}
                    num_val = to_numeric_metric(metrics.get(metric_name))

                if num_val is not None:
                    values.append(num_val)

            if values:
                results[model][imp_key] = (float(np.mean(values)), len(values))
            else:
                results[model][imp_key] = (None, 0)

    return results


def format_value_label(val: float, max_y: float) -> str:
    """Formats the numeric label above each bar according to the metric's magnitude."""
    if max_y <= 1.2:
        return f"{val:.2f}"
    if max_y <= 12.0:
        return f"{val:.2f}"
    if max_y >= 100:
        return f"{val:.0f}"
    return f"{val:.1f}"


def plot_grouped_by_model(
    matrix: dict[str, dict[str, tuple[float | None, int]]],
    metric_name: str,
    ylabel: str,
    title: str,
    out_base_path: Path,
    show_sample_count: bool = False,
):
    """Generates and saves a grouped bar chart by model and colored by improvement level."""
    fig, ax = plt.subplots(figsize=(9.6, 5.4))

    n_models = len(MODEL_ORDER)
    n_imps = len(ANALYTICAL_IMP_ORDER)
    model_x = np.arange(n_models)
    bar_width = 0.24
    offsets = (np.arange(n_imps) - (n_imps - 1) / 2.0) * (bar_width + 0.02)

    valid_vals = [
        val
        for m_dict in matrix.values()
        for (val, _) in m_dict.values()
        if val is not None
    ]

    if metric_name in {"supervisedScore", OVERALL_METRIC_NAME}:
        y_top = 11.4
        ax.set_yticks(range(0, 11, 2))
    elif valid_vals:
        raw_max = max(valid_vals)
        if raw_max <= 1.0:
            y_top = 1.16
        else:
            y_top = raw_max * 1.20 if raw_max > 0 else 1.0
    else:
        y_top = 1.0

    for i_idx, imp_key in enumerate(ANALYTICAL_IMP_ORDER):
        palette = IMPROVEMENT_PALETTES[imp_key]

        for m_idx, model in enumerate(MODEL_ORDER):
            mean_val, count = matrix[model][imp_key]
            x_pos = model_x[m_idx] + offsets[i_idx]

            if mean_val is None or count == 0:
                ax.text(
                    x_pos,
                    y_top * 0.02,
                    "N/A",
                    ha="center",
                    va="bottom",
                    color=palette["primary"],
                    fontweight="bold",
                    fontsize=9,
                    rotation=90,
                    zorder=4,
                )
            else:
                ax.bar(
                    x_pos,
                    mean_val,
                    width=bar_width,
                    color=palette["primary"],
                    edgecolor="white",
                    linewidth=1.1,
                    zorder=3,
                )

                val_str = format_value_label(mean_val, y_top)
                label_text = f"{val_str}\n(n={count})" if show_sample_count else val_str

                ax.text(
                    x_pos,
                    mean_val + (y_top * 0.015),
                    label_text,
                    ha="center",
                    va="bottom",
                    color="#1E293B",
                    fontweight="bold",
                    fontsize=8.6 if show_sample_count else 9.5,
                    zorder=4,
                )

    ax.set_xticks(model_x)
    ax.set_xticklabels([MODEL_LABELS.get(m, m) for m in MODEL_ORDER])
    ax.set_ylabel(ylabel)
    ax.set_title(title, pad=16)
    ax.set_ylim(0, y_top)
    ax.yaxis.grid(True, zorder=0)

    # Legend by improvement level (reusing the progressive colors of imp1, imp3, imp4)
    legend_handles = [
        Patch(
            facecolor=IMPROVEMENT_PALETTES[imp]["primary"],
            edgecolor="white",
            label=ANALYTICAL_IMP_LABELS.get(imp, imp),
        )
        for imp in ANALYTICAL_IMP_ORDER
    ]
    ax.legend(
        handles=legend_handles,
        loc="upper right",
        framealpha=0.95,
    )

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

    mean_dir.mkdir(parents=True, exist_ok=True)
    filtered_dir.mkdir(parents=True, exist_ok=True)

    # Load data indexed by [imp_key][model]
    all_data = load_analytical_runs(runs_dir)

    metrics_list = discover_non_ragas_metrics(all_data)
    if not metrics_list:
        raise RuntimeError("No numeric non-RAGAS metrics found in the loaded JSON files.")

    print(f"\nFound {len(metrics_list)} non-RAGAS metrics: {', '.join(metrics_list)}")
    print(f"Generating Analytical charts with cutoff = {cutoff_str}/10 (LLM >= {cutoff_10 / 10.0:.2f})...\n")

    for metric_name in metrics_list:
        if metric_name == OVERALL_METRIC_NAME:
            ylabel = "Average Overall Score (1–10 scale)"
            title_mean = "Analytical Set: Average Overall Score by Model & Improvement (1–10)"
            title_filt = f"Analytical Set: Average Overall Score (Score ≥ {cutoff_str}/10)"
        else:
            ylabel = f"Mean {metric_name}"
            title_mean = f"Analytical Set: Mean {metric_name} by Model & Improvement"
            title_filt = f"Analytical Set: Mean {metric_name} (Score ≥ {cutoff_str}/10)"

        # 1. Overall mean
        raw_matrix = compute_metric_matrix(all_data, metric_name, cutoff_10=None)
        plot_grouped_by_model(
            matrix=raw_matrix,
            metric_name=metric_name,
            ylabel=ylabel,
            title=title_mean,
            out_base_path=mean_dir / metric_name,
            show_sample_count=False,
        )

        # 2. Filtered mean by score cutoff
        filt_matrix = compute_metric_matrix(all_data, metric_name, cutoff_10=cutoff_10)
        plot_grouped_by_model(
            matrix=filt_matrix,
            metric_name=metric_name,
            ylabel=ylabel,
            title=title_filt,
            out_base_path=filtered_dir / f"{metric_name}_cutoff_{cutoff_str}",
            show_sample_count=True,
        )

    print("Charts successfully saved in:")
    print(f" - {mean_dir}")
    print(f" - {filtered_dir}")


if __name__ == "__main__":
    main()