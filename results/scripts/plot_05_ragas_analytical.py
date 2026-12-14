"""
Analyzes the 3 active RAGAS metrics (faithfulness, answerRelevancy, contextUtilization)
on the Analytical prompt set Improvement 4 runs (28, 29, 30 in \results\runs).
Excludes 'factualCorrectness' (always N/A due to missing ground-truth answers).

Generates 15 charts total (each saved as .png and .pdf):
1. 3 charts in mean/<metric>.{png,pdf}
2. 3 charts in filtered_mean/<metric>_cutoff_<threshold>.{png,pdf}
3. 9 charts in per_query/<model>_<metric>.{png,pdf} (3 models x 3 RAGAS metrics)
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

TARGET_RUN_IDS = ("28", "29", "30")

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
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _natural_query_sort_key(run: dict):
    qid = str(run.get("queryId") or "")
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", qid)]


def prompt_cutoff_1_to_10() -> float:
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
    stem = Path(filename).stem
    for model_name in MODEL_ORDER:
        if model_name in stem:
            return model_name
    raise ValueError(f"Unable to determine model name from file: {filename}")


def load_runs_28_to_30(runs_dir: Path) -> dict[str, list[dict]]:
    runs_by_model: dict[str, list[dict]] = {}

    for run_id in TARGET_RUN_IDS:
        matches = sorted(runs_dir.glob(f"{run_id}_*.json"))
        if not matches:
            raise FileNotFoundError(f"No file found in {runs_dir} with prefix '{run_id}_'")
        filepath = matches[-1]
        model_name = extract_model_from_filename(filepath.name)

        with open(filepath, "r", encoding="utf-8") as f:
            payload = json.load(f)

        runs = payload.get("runs", [])
        runs_by_model[model_name] = sorted(runs, key=_natural_query_sort_key)

    return runs_by_model


def get_overall_score_10(run: dict) -> float | None:
    metrics = run.get("metrics") or {}
    sup = metrics.get("supervisedScore")
    judge = metrics.get("judgeScore")
    if sup is not None:
        return float(sup)
    if judge is not None:
        return float(judge) * 10.0
    return None


def query_passes_cutoff(run: dict, cutoff_10: float) -> bool:
    score_10 = get_overall_score_10(run)
    return score_10 is not None and score_10 >= cutoff_10


def extract_ragas_value(run: dict, aliases: set[str]) -> float | None:
    normalized_aliases = {normalize_metric_key(a) for a in aliases}
    metrics = run.get("metrics") or {}

    sources = [metrics]
    if isinstance(metrics.get("ragas"), dict):
        sources.append(metrics["ragas"])

    for src in sources:
        for k, v in src.items():
            if normalize_metric_key(k) in normalized_aliases and v is not None:
                if isinstance(v, bool):
                    return 1.0 if v else 0.0
                if isinstance(v, (int, float)):
                    return float(v)
    return None


def _save_figure(fig, out_base_path: Path):
    """Appends .png and .pdf safely without stripping dots in model names (e.g. 3.2, 3.5)."""
    fig.savefig(f"{out_base_path}.png")
    fig.savefig(f"{out_base_path}.pdf")
    plt.close(fig)


def plot_model_summary_metric(
    runs_by_model: dict[str, list[dict]],
    metric_spec: dict,
    out_base_path: Path,
    cutoff_10: float | None = None,
):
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
                idx, y_top * 0.03, "N/A",
                ha="center", va="bottom", color=palette["primary"],
                fontweight="bold", fontsize=10, rotation=90, zorder=4,
            )
        else:
            mean_val = float(np.mean(values))
            ax.bar(
                idx, mean_val, width=bar_width,
                color=palette["primary"], edgecolor="white", linewidth=1.2, zorder=3,
            )
            label_text = (
                f"{mean_val:.2f}\n(n={len(values)})"
                if cutoff_10 is not None
                else f"{mean_val:.2f}"
            )
            ax.text(
                idx, mean_val + 0.02, label_text,
                ha="center", va="bottom", color="#1E293B",
                fontweight="bold", fontsize=9.5 if cutoff_10 is not None else 10.5, zorder=4,
            )

    metric_label = metric_spec["label"]
    title = (
        f"RAGAS {metric_label} — Mean by Model (Analytical Imp 4)"
        if cutoff_10 is None
        else f"RAGAS {metric_label} — Mean by Model (Score ≥ {cutoff_10:g}/10)"
    )

    ax.set_xticks(x_positions)
    ax.set_xticklabels(x_labels)
    ax.set_ylabel(f"Mean {metric_label}")
    ax.set_title(title, pad=16)
    ax.set_ylim(0, y_top)
    ax.set_yticks(np.arange(0.0, 1.01, 0.2))
    ax.yaxis.grid(True, zorder=0)

    plt.tight_layout()
    _save_figure(fig, out_base_path)


def plot_per_query_metric(
    model: str,
    runs: list[dict],
    metric_spec: dict,
    out_base_path: Path,
):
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
                q_idx, y_top * 0.03, "N/A",
                ha="center", va="bottom", color=palette["primary"],
                fontweight="bold", fontsize=9.5, rotation=90, zorder=4,
            )
        else:
            valid_values.append(val)
            ax.bar(
                q_idx, val, width=bar_width,
                color=palette["primary"], edgecolor="white", linewidth=1.1, zorder=3,
            )
            ax.text(
                q_idx, val + 0.02, f"{val:.2f}",
                ha="center", va="bottom", color="#1E293B",
                fontweight="bold", fontsize=9.5, zorder=4,
            )

    if valid_values:
        mean_val = float(np.mean(valid_values))
        ax.axhline(
            mean_val, color="#475569", linestyle="--", linewidth=1.2,
            zorder=4, label=f"Mean = {mean_val:.2f}",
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
    _save_figure(fig, out_base_path)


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

    # 1. Overall mean across models (3 charts)
    for metric_spec in RAGAS_METRICS_SPEC:
        m_key = metric_spec["key"]
        plot_model_summary_metric(
            runs_by_model=runs_by_model,
            metric_spec=metric_spec,
            out_base_path=mean_dir / m_key,
            cutoff_10=None,
        )

    # 2. Filtered mean across models above cutoff (3 charts)
    for metric_spec in RAGAS_METRICS_SPEC:
        m_key = metric_spec["key"]
        plot_model_summary_metric(
            runs_by_model=runs_by_model,
            metric_spec=metric_spec,
            out_base_path=filtered_dir / f"{m_key}_cutoff_{cutoff_str}",
            cutoff_10=cutoff_10,
        )

    # 3. Per-query breakdown for each (model, metric) pair (9 charts)
    for model in models:
        for metric_spec in RAGAS_METRICS_SPEC:
            m_key = metric_spec["key"]
            plot_per_query_metric(
                model=model,
                runs=runs_by_model[model],
                metric_spec=metric_spec,
                out_base_path=per_query_dir / f"{model}_{m_key}",
            )

    print(f"\n[SUMMARY] Generated files:")
    print(f" - mean/          : {len(list(mean_dir.glob('*.png')))} PNGs")
    print(f" - filtered_mean/ : {len(list(filtered_dir.glob('*.png')))} PNGs")
    print(f" - per_query/     : {len(list(per_query_dir.glob('*.png')))} PNGs")
    for p in sorted(per_query_dir.glob("*.png")):
        print(f"     * {p.name}")


if __name__ == "__main__":
    main()