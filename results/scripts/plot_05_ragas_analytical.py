"""
Analyzes the 3 active RAGAS metrics (faithfulness, answerRelevancy, contextUtilization)
on the Analytical prompt set Improvement 4 runs (28, 29, 30 in \results\runs),
and generates per-query breakdown charts for ALL available metrics (RAGAS + operational/quality).
Excludes 'factualCorrectness' (always N/A due to missing ground-truth answers).

Generates:
1. 3 charts in mean/<ragas_metric>.{png,pdf}
2. 3 charts in filtered_mean/<ragas_metric>_cutoff_<threshold>.{png,pdf}
3. 3 x M charts in per_query/<model>_<metric>.{png,pdf} (all models x all active metrics)
"""

import json
import re
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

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

EXCLUDED_PER_QUERY_KEYS = {
    "factualcorrectness",
    "ragasfactualcorrectness",
    "supervisednorm",
}

METRIC_LABELS = {
    "faithfulness": "RAGAS Faithfulness",
    "answerRelevancy": "RAGAS Answer Relevancy",
    "contextUtilization": "RAGAS Context Utilization",
    "finalScore": "Overall Score",
    "judgeScore": "Judge Score",
    "judgePass": "Judge Pass",
    "supervisedScore": "Supervised Score (0–10)",
    "executionAccuracy": "Execution Accuracy",
    "toolSelectionAccuracy": "Tool Selection Accuracy",
    "schemaValidity": "Schema Validity",
    "answerCompleteness": "Answer Completeness",
    "e2eLatencyMs": "End-to-End Latency (s)",
    "latencyMs": "Latency (s)",
    "steps": "Agent Reasoning Steps",
    "toolCalls": "Tool Calls",
    "loopCount": "Loop Count",
    "loops": "Loop Count",
    "tokens": "Total Tokens",
    "totalTokens": "Total Tokens",
    "inputTokens": "Input Tokens",
    "outputTokens": "Output Tokens",
}


def normalize_metric_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _format_metric_label(metric: str) -> str:
    if metric in METRIC_LABELS:
        return METRIC_LABELS[metric]
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", metric).replace("_", " ").title()


def _compact_num(val: float, is_ms: bool = False, is_unit: bool = False) -> str:
    if is_ms:
        return f"{val:.1f}s" if val < 100 else f"{val:.0f}s"
    if is_unit:
        return f"{val:.2f}"
    if abs(val) >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if abs(val) >= 10_000:
        return f"{val / 1_000:.1f}k"
    if abs(val) >= 1_000:
        return f"{val / 1_000:.2f}k"
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val))}"
    return f"{val:.2f}"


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


def extract_metric_value(run: dict, aliases: set[str]) -> float | None:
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


def discover_all_per_query_metrics(runs_by_model: dict[str, list[dict]]) -> list[dict]:
    """
    Discovers all active numeric/boolean metrics across metrics and metrics['ragas'],
    keeping the 3 RAGAS metrics first followed by all other metrics in encounter order.
    """
    specs_by_norm: dict[str, dict] = {}
    ordered_norms: list[str] = []

    # Seed canonical RAGAS metrics first
    for spec in RAGAS_METRICS_SPEC:
        norm = normalize_metric_key(spec["key"])
        specs_by_norm[norm] = {
            "key": spec["key"],
            "label": _format_metric_label(spec["key"]),
            "aliases": set(spec["aliases"]),
            "has_valid_value": False,
        }
        ordered_norms.append(norm)

    # Scan all runs across all models to discover remaining metrics
    for model in MODEL_ORDER:
        for run in runs_by_model.get(model, []):
            metrics = run.get("metrics") or {}
            sources = [metrics]
            if isinstance(metrics.get("ragas"), dict):
                sources.append(metrics["ragas"])

            for src in sources:
                for raw_key, val in src.items():
                    if isinstance(val, dict):
                        continue
                    norm = normalize_metric_key(raw_key)
                    if norm in EXCLUDED_PER_QUERY_KEYS:
                        continue

                    # Match existing alias group if present
                    matched_norm = None
                    for existing_norm, spec in specs_by_norm.items():
                        if norm == existing_norm or norm in {normalize_metric_key(a) for a in spec["aliases"]}:
                            matched_norm = existing_norm
                            break

                    if matched_norm is None:
                        specs_by_norm[norm] = {
                            "key": raw_key,
                            "label": _format_metric_label(raw_key),
                            "aliases": {raw_key, norm},
                            "has_valid_value": False,
                        }
                        ordered_norms.append(norm)
                        matched_norm = norm
                    else:
                        specs_by_norm[matched_norm]["aliases"].add(raw_key)

                    if val is not None and isinstance(val, (bool, int, float)):
                        specs_by_norm[matched_norm]["has_valid_value"] = True

    return [specs_by_norm[n] for n in ordered_norms if specs_by_norm[n]["has_valid_value"]]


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
            val = extract_metric_value(run, metric_spec["aliases"])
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

    m_key = metric_spec["key"]
    is_ms = m_key.lower().endswith("ms")

    raw_vals: list[float | None] = []
    for run in runs:
        val = extract_metric_value(run, metric_spec["aliases"])
        if val is not None and is_ms:
            val = val / 1000.0
        raw_vals.append(val)

    valid_values = [v for v in raw_vals if v is not None]
    max_val = max(valid_values) if valid_values else 1.0
    min_val = min(valid_values) if valid_values else 0.0

    is_unit = (not is_ms) and (min_val >= -1e-6) and (max_val <= 1.0 + 1e-6) and (
        normalize_metric_key(m_key) not in {"steps", "toolcalls", "loopcount", "loops"}
    )
    is_score_10 = normalize_metric_key(m_key) == "supervisedscore"

    if is_unit:
        y_top = 1.15
    elif is_score_10:
        y_top = 11.5
    else:
        y_top = max(max_val * 1.22, 1.0)

    n_queries = len(runs)
    x_positions = np.arange(n_queries)
    q_labels = [f"Q{i + 1}" for i in range(n_queries)]

    for q_idx, val in enumerate(raw_vals):
        if val is None:
            ax.text(
                q_idx, y_top * 0.03, "N/A",
                ha="center", va="bottom", color=palette["primary"],
                fontweight="bold", fontsize=9.5, rotation=90, zorder=4,
            )
        else:
            ax.bar(
                q_idx, val, width=bar_width,
                color=palette["primary"], edgecolor="white", linewidth=1.1, zorder=3,
            )
            lbl = _compact_num(val, is_ms=is_ms, is_unit=is_unit)
            ax.text(
                q_idx, val + y_top * 0.018, lbl,
                ha="center", va="bottom", color="#1E293B",
                fontweight="bold", fontsize=9.2, zorder=4,
            )

    if valid_values:
        mean_val = float(np.mean(valid_values))
        mean_lbl = _compact_num(mean_val, is_ms=is_ms, is_unit=is_unit)
        ax.axhline(
            mean_val, color="#475569", linestyle="--", linewidth=1.2,
            zorder=4, label=f"Mean = {mean_lbl}",
        )
        ax.legend(loc="upper right", framealpha=0.95)

    model_label = MODEL_LABELS.get(model, model)
    metric_label = metric_spec["label"]

    ax.set_xticks(x_positions)
    ax.set_xticklabels(q_labels)
    ax.set_xlabel("Analytical Prompt")
    ax.set_ylabel(metric_label)
    ax.set_title(f"{model_label} — {metric_label} per Prompt (Imp 4)", pad=16)
    ax.set_ylim(0, y_top)

    if is_unit:
        ax.set_yticks(np.arange(0.0, 1.01, 0.2))
    elif is_score_10:
        ax.set_yticks(np.arange(0.0, 10.1, 2.0))
    else:
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _compact_num(v, is_ms=is_ms, is_unit=False)))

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

    # 1. Overall mean across models (3 RAGAS charts)
    for metric_spec in RAGAS_METRICS_SPEC:
        m_key = metric_spec["key"]
        plot_model_summary_metric(
            runs_by_model=runs_by_model,
            metric_spec=metric_spec,
            out_base_path=mean_dir / m_key,
            cutoff_10=None,
        )

    # 2. Filtered mean across models above cutoff (3 RAGAS charts)
    for metric_spec in RAGAS_METRICS_SPEC:
        m_key = metric_spec["key"]
        plot_model_summary_metric(
            runs_by_model=runs_by_model,
            metric_spec=metric_spec,
            out_base_path=filtered_dir / f"{m_key}_cutoff_{cutoff_str}",
            cutoff_10=cutoff_10,
        )

    # 3. Per-query breakdown for each (model, metric) pair across ALL discovered metrics
    all_metrics = discover_all_per_query_metrics(runs_by_model)
    for model in models:
        for metric_spec in all_metrics:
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
    print(f" - per_query/     : {len(list(per_query_dir.glob('*.png')))} PNGs ({len(all_metrics)} metrics x {len(models)} models)")
    for p in sorted(per_query_dir.glob("*.png")):
        print(f"     * {p.name}")


if __name__ == "__main__":
    main()