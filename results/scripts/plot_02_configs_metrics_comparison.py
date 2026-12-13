"""
Compares PDF (4,5,6), Web Tools (7,8,9), optionally JSON Improvement 1 (10,11,12),
and All Tools / JSON Improvement 4 (19,20,21) configurations,
grouping bars by model (llama3.2-3b, qwen3.5-4b, gemini-3.5-flash-lite)
and coloring them by data source / configuration (SOURCE_PALETTES in plot_style.py).

Generates for every metric (including judgeScore, judgePass, supervisedScore, and the composite
overallScore on a 1-10 scale):
1. Overall mean across all queries -> mean/<metric>[_with_imp1].{png,pdf}
2. Filtered mean on queries passing the terminal cutoff threshold
   (prioritizing supervisedScore on a 1-10 scale, otherwise judgeScore on a 0-1 scale compared
   against cutoff/10) -> filtered_mean/<metric>_cutoff_<threshold>[_with_imp1].{png,pdf}

Saves all outputs to \results\graphs\02_configs_metrics_comparison\.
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
    SOURCE_LABELS,
    SOURCE_PALETTES,
    apply_thesis_style,
)

# File prefixes in \results\runs mapped to each source configuration
SOURCE_PREFIXES = {
    "pdf": ("4_", "5_", "6_"),
    "web": ("7_", "8_", "9_"),
    "json_imp1": ("10_", "11_", "12_"),
    "json": ("19_", "20_", "21_"),
}

OVERALL_METRIC_NAME = "overallScore"


def prompt_include_imp1() -> bool:
    """Prompts in terminal whether to include JSON Improvement 1 runs (10, 11, 12)."""
    while True:
        raw = input("Include JSON Improvement 1 runs (10–12) as well? [y/N]: ").strip().lower()
        if raw in {"", "n", "no"}:
            return False
        if raw in {"y", "yes", "s", "si"}:
            return True
        print("[ERROR] Please answer 'y' (yes) or 'n' (no).")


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


def load_runs_for_source(runs_dir: Path, prefixes: tuple[str, ...]) -> dict[str, list[dict]]:
    """Loads runs for the 3 models matching the prefixes of a source configuration."""
    runs_by_model: dict[str, list[dict]] = {}

    for prefix in prefixes:
        matches = sorted(runs_dir.glob(f"{prefix}*.json"))
        if not matches:
            raise FileNotFoundError(f"No file found in {runs_dir} with prefix '{prefix}'")
        if len(matches) > 1:
            print(f"[WARNING] Multiple files found with prefix '{prefix}', using: {matches[-1].name}")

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


def to_numeric_metric(value) -> float | None:
    """Converts numeric or boolean metric values to float (ignores None/strings)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def discover_all_metrics(
    all_data: dict[str, dict[str, list[dict]]],
    active_sources: list[str],
) -> list[str]:
    """
    Collects all numeric/boolean metrics present in the JSON files in order of appearance,
    prepending 'overallScore' at the top of the list.
    """
    ordered_metrics: list[str] = [OVERALL_METRIC_NAME]
    seen: set[str] = {OVERALL_METRIC_NAME}

    for source_key in active_sources:
        for model in MODEL_ORDER:
            for run in all_data.get(source_key, {}).get(model, []):
                metrics = run.get("metrics") or {}
                for m_name, m_val in metrics.items():
                    if m_name not in seen and to_numeric_metric(m_val) is not None:
                        seen.add(m_name)
                        ordered_metrics.append(m_name)

    return ordered_metrics


def compute_metric_matrix(
    all_data: dict[str, dict[str, list[dict]]],
    active_sources: list[str],
    metric_name: str,
    cutoff_10: float | None = None,
) -> dict[str, dict[str, tuple[float | None, int]]]:
    """
    Returns matrix[model][source_key] = (mean, valid_query_count).
    When cutoff_10 is set, includes only runs meeting the threshold.
    """
    results: dict[str, dict[str, tuple[float | None, int]]] = {m: {} for m in MODEL_ORDER}

    for model in MODEL_ORDER:
        for source_key in active_sources:
            runs = all_data.get(source_key, {}).get(model, [])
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
                results[model][source_key] = (float(np.mean(values)), len(values))
            else:
                results[model][source_key] = (None, 0)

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
    active_sources: list[str],
    metric_name: str,
    ylabel: str,
    title: str,
    out_base_path: Path,
    show_sample_count: bool = False,
):
    """Generates and saves a grouped bar chart by model and colored by source configuration."""
    n_models = len(MODEL_ORDER)
    n_sources = len(active_sources)

    fig_width = 10.2 if n_sources == 4 else 9.4
    fig, ax = plt.subplots(figsize=(fig_width, 5.5))

    model_x = np.arange(n_models)
    bar_width = 0.19 if n_sources == 4 else 0.24
    spacing = 0.018 if n_sources == 4 else 0.02
    offsets = (np.arange(n_sources) - (n_sources - 1) / 2.0) * (bar_width + spacing)

    valid_vals = [
        val
        for m_dict in matrix.values()
        for (val, _) in m_dict.values()
        if val is not None
    ]

    if metric_name in {"supervisedScore", OVERALL_METRIC_NAME}:
        y_top = 11.6
        ax.set_yticks(range(0, 11, 2))
    elif valid_vals:
        raw_max = max(valid_vals)
        if raw_max <= 1.0:
            y_top = 1.18
        else:
            y_top = raw_max * 1.22 if raw_max > 0 else 1.0
    else:
        y_top = 1.0

    for s_idx, source_key in enumerate(active_sources):
        palette = SOURCE_PALETTES[source_key]

        for m_idx, model in enumerate(MODEL_ORDER):
            mean_val, count = matrix[model][source_key]
            x_pos = model_x[m_idx] + offsets[s_idx]

            if mean_val is None or count == 0:
                ax.text(
                    x_pos,
                    y_top * 0.02,
                    "N/A",
                    ha="center",
                    va="bottom",
                    color=palette["primary"],
                    fontweight="bold",
                    fontsize=8.5 if n_sources == 4 else 9.0,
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
                    linewidth=1.0,
                    zorder=3,
                )

                val_str = format_value_label(mean_val, y_top)
                label_text = f"{val_str}\n(n={count})" if show_sample_count else val_str

                if n_sources == 4:
                    font_size = 7.6 if show_sample_count else 8.6
                else:
                    font_size = 8.6 if show_sample_count else 9.5

                ax.text(
                    x_pos,
                    mean_val + (y_top * 0.015),
                    label_text,
                    ha="center",
                    va="bottom",
                    color="#1E293B",
                    fontweight="bold",
                    fontsize=font_size,
                    zorder=4,
                )

    ax.set_xticks(model_x)
    ax.set_xticklabels([MODEL_LABELS.get(m, m) for m in MODEL_ORDER])
    ax.set_ylabel(ylabel)
    ax.set_title(title, pad=16)
    ax.set_ylim(0, y_top)
    ax.yaxis.grid(True, zorder=0)

    # Legend by source type in exact display order
    legend_handles = [
        Patch(
            facecolor=SOURCE_PALETTES[s]["primary"],
            edgecolor="white",
            label=SOURCE_LABELS.get(s, s),
        )
        for s in active_sources
    ]
    ax.legend(
        handles=legend_handles,
        loc="upper right",
        ncol=2 if n_sources == 4 else 1,
        framealpha=0.95,
    )

    plt.tight_layout()
    plt.savefig(out_base_path.with_suffix(".png"))
    plt.savefig(out_base_path.with_suffix(".pdf"))
    plt.close()


def main():
    apply_thesis_style()

    include_imp1 = prompt_include_imp1()
    cutoff_10 = prompt_cutoff_1_to_10()
    cutoff_str = f"{cutoff_10:g}"

    if include_imp1:
        active_sources = ["pdf", "web", "json_imp1", "json"]
        file_suffix = "_with_imp1"
    else:
        active_sources = ["pdf", "web", "json"]
        file_suffix = ""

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

    # Load data indexed by [source_key][model]
    all_data: dict[str, dict[str, list[dict]]] = {}
    for source_key in active_sources:
        all_data[source_key] = load_runs_for_source(runs_dir, SOURCE_PREFIXES[source_key])

    metrics_list = discover_all_metrics(all_data, active_sources)
    if not metrics_list:
        raise RuntimeError("No numeric metrics found in the loaded JSON files.")

    print(f"\nFound {len(metrics_list)} metrics: {', '.join(metrics_list)}")
    print(
        f"Generating charts ({'4 bars: PDF, Web, Imp 1, Imp 4' if include_imp1 else '3 bars: PDF, Web, Imp 4'}) "
        f"with cutoff = {cutoff_str}/10 (LLM >= {cutoff_10 / 10.0:.2f})...\n"
    )

    for metric_name in metrics_list:
        if metric_name == OVERALL_METRIC_NAME:
            ylabel = "Average Overall Score (1–10 scale)"
            title_mean = "Average Overall Score by Model and Data Source (1–10 scale)"
            title_filt = f"Average Overall Score by Model and Source (Score ≥ {cutoff_str}/10)"
        else:
            ylabel = f"Mean {metric_name}"
            title_mean = f"Mean {metric_name} by Model and Data Source"
            title_filt = f"Mean {metric_name} by Model and Source (Score ≥ {cutoff_str}/10)"

        # 1. Overall mean
        raw_matrix = compute_metric_matrix(all_data, active_sources, metric_name, cutoff_10=None)
        plot_grouped_by_model(
            matrix=raw_matrix,
            active_sources=active_sources,
            metric_name=metric_name,
            ylabel=ylabel,
            title=title_mean,
            out_base_path=mean_dir / f"{metric_name}{file_suffix}",
            show_sample_count=False,
        )

        # 2. Filtered mean by score cutoff
        filt_matrix = compute_metric_matrix(all_data, active_sources, metric_name, cutoff_10=cutoff_10)
        plot_grouped_by_model(
            matrix=filt_matrix,
            active_sources=active_sources,
            metric_name=metric_name,
            ylabel=ylabel,
            title=title_filt,
            out_base_path=filtered_dir / f"{metric_name}_cutoff_{cutoff_str}{file_suffix}",
            show_sample_count=True,
        )

    print("Charts successfully saved in:")
    print(f" - {mean_dir}")
    print(f" - {filtered_dir}")


if __name__ == "__main__":
    main()
    