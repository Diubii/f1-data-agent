import argparse
import glob
import json
import os
import re
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

# Score and judge metrics, not plotted as performance metrics
# (remove them from this set to plot them too)
SCORE_METRICS = {"supervisedScore", "judgeScore", "judgePass"}


def sanitize_filename(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_\-]", "_", name)


def get_effective_score(metrics: dict) -> tuple[float | None, str]:
    """
    Returns (score_normalised_0_1, source).
    Priority: supervisedScore (0-10 -> 0-1) > judgeScore (0-1).
    """
    human = metrics.get("supervisedScore")
    if human is not None:
        return float(human) / 10.0, "Human"

    llm = metrics.get("judgeScore")
    if llm is not None:
        return float(llm), "LLM"

    return None, "None"


def load_runs_files(folder: str) -> tuple[list[dict], dict[str, dict]]:
    """
    Loads every JSON file with schema 'f1-agent-runs/v1' in the folder.
    """
    json_paths = sorted(glob.glob(os.path.join(folder, "*.json")))
    datasets = []
    metric_defs = {}

    for path in json_paths:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"[!] Could not read {path}: {e}")
            continue

        if not isinstance(data, dict) or data.get("schema") != "f1-agent-runs/v1":
            continue

        for m in data.get("metricDefinitions", []):
            metric_defs[m["id"]] = m

        datasets.append({
            "file_name": os.path.splitext(os.path.basename(path))[0],
            "runs": data.get("runs", []),
        })

    return datasets, metric_defs


def ask_threshold() -> float:
    """
    Asks for the pass threshold in the terminal (accepts 0-1 or 0-10).
    """
    while True:
        raw = input("Minimum pass threshold (e.g. 0.7 or 7 out of 10): ").strip()
        try:
            val = float(raw.replace(",", "."))
            if 1.0 < val <= 10.0:
                val = val / 10.0
                print(f"-> Threshold read on a 0-10 scale and normalised to: {val:.2f}")
            if 0.0 <= val <= 1.0:
                return val
            print("Value out of range. Enter a number between 0 and 1 (or between 0 and 10).")
        except ValueError:
            print("Invalid input. Enter a number.")


def plot_metric_threshold_alerts(
    datasets: list[dict],
    metric_id: str,
    metric_info: dict,
    threshold: float,
    out_dir: str,
):
    """
    Plot 1: for each metric, shows the value of every query and flags in red
    the queries whose score (Human first, otherwise LLM) is below the threshold.
    """
    n_files = len(datasets)
    fig, axes = plt.subplots(
        n_files, 1,
        figsize=(max(10, 0.9 * max(len(d["runs"]) for d in datasets)), 4.2 * n_files),
        squeeze=False,
    )

    label = metric_info.get("label", metric_id)
    unit = metric_info.get("unit", "")
    has_any_data = False

    for idx, ds in enumerate(datasets):
        ax = axes[idx, 0]
        runs = ds["runs"]

        x_labels = []
        values = []
        scores = []
        sources = []

        for r in runs:
            m = r.get("metrics", {})
            val = m.get(metric_id)
            score, src = get_effective_score(m)

            q_id = r.get("queryId", "?")
            x_labels.append(q_id)
            values.append(np.nan if val is None else float(val))
            scores.append(score)
            sources.append(src)

        values_arr = np.array(values, dtype=float)
        if np.all(np.isnan(values_arr)):
            ax.set_visible(False)
            continue

        has_any_data = True
        x = np.arange(len(x_labels))

        # Connecting line to follow the trend across queries
        ax.plot(x, values_arr, color="#888888", linestyle="--", linewidth=1, alpha=0.6, zorder=1)

        for i, (val, sc, src) in enumerate(zip(values_arr, scores, sources)):
            if np.isnan(val):
                continue

            is_below = (sc is not None) and (sc < threshold)
            color = "#d62728" if is_below else "#1f77b4"
            marker = "X" if is_below else "o"
            size = 110 if is_below else 65

            ax.scatter(x[i], val, color=color, marker=marker, s=size, zorder=3, edgecolors="black", linewidths=0.7)

            # Score label (and flag when below the threshold)
            sc_txt = f"{sc:.2f} ({src})" if sc is not None else "N/A"
            if is_below:
                ax.annotate(
                    f"BELOW THRESHOLD\n{sc_txt}",
                    xy=(x[i], val),
                    xytext=(0, 10),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8,
                    fontweight="bold",
                    color="#d62728",
                )
            else:
                ax.annotate(
                    sc_txt,
                    xy=(x[i], val),
                    xytext=(0, 7),
                    textcoords="offset points",
                    ha="center",
                    fontsize=7.5,
                    color="#333333",
                )

        ax.set_xticks(x)
        ax.set_xticklabels(x_labels, rotation=30, ha="right")
        ax.set_ylabel(f"{label} [{unit}]" if unit else label)
        ax.set_title(f"{ds['file_name']} — {label} (score threshold: {threshold:.2f})", fontsize=11, fontweight="bold")
        ax.grid(True, linestyle=":", alpha=0.5)

        # Extra vertical margin so labels are not cut
        ymin, ymax = ax.get_ylim()
        ax.set_ylim(ymin, ymax + (ymax - ymin) * 0.18 if ymax > ymin else ymax + 1)

    if not has_any_data:
        plt.close(fig)
        return

    legend_elements = [
        Line2D([0], [0], marker="o", color="w", label=f"Passed (score ≥ {threshold:.2f})",
               markerfacecolor="#1f77b4", markeredgecolor="black", markersize=8),
        Line2D([0], [0], marker="X", color="w", label=f"Flagged (score < {threshold:.2f})",
               markerfacecolor="#d62728", markeredgecolor="black", markersize=10),
    ]
    fig.legend(handles=legend_elements, loc="upper right", frameon=True)
    fig.tight_layout(rect=[0, 0, 1, 0.96])

    out_path = os.path.join(out_dir, f"{sanitize_filename(metric_id)}_threshold.png")
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_metric_weighted_mean(
    datasets: list[dict],
    metric_id: str,
    metric_info: dict,
    threshold: float,
    out_dir: str,
):
    """
    Plot 2: for each metric, shows the mean weighted by the score
    (Human first, then LLM), leaving out the queries that did not pass
    (score < threshold).
    """
    labels = []
    weighted_means = []
    counts_info = []

    for ds in datasets:
        num = 0.0
        den = 0.0
        approved_count = 0
        valid_metric_count = 0

        for r in ds["runs"]:
            m = r.get("metrics", {})
            val = m.get(metric_id)
            if val is None:
                continue

            valid_metric_count += 1
            score, _ = get_effective_score(m)

            # Leave out the queries that did not pass (score < threshold or missing)
            if score is None or score < threshold:
                continue

            num += float(val) * score
            den += score
            approved_count += 1

        if valid_metric_count == 0:
            continue

        w_mean = (num / den) if den > 0 else np.nan
        labels.append(ds["file_name"])
        weighted_means.append(w_mean)
        counts_info.append(f"{approved_count}/{valid_metric_count} passed")

    if not labels or np.all(np.isnan(weighted_means)):
        return

    label = metric_info.get("label", metric_id)
    unit = metric_info.get("unit", "")
    better = metric_info.get("better", "")

    fig, ax = plt.subplots(figsize=(max(8, 1.4 * len(labels)), 5.2))
    x = np.arange(len(labels))
    bars = ax.bar(x, weighted_means, width=0.55, color="#2ca02c", edgecolor="black", alpha=0.85)

    for bar, w_val, c_txt in zip(bars, weighted_means, counts_info):
        if np.isnan(w_val):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                0,
                f"None passed\n({c_txt})",
                ha="center",
                va="bottom",
                fontsize=8.5,
                color="#d62728",
            )
        else:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                f"{w_val:.3f}\n({c_txt})",
                ha="center",
                va="bottom",
                fontsize=9,
                fontweight="bold",
            )

    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=25, ha="right")
    ax.set_ylabel(f"Weighted mean — {label} [{unit}]" if unit else f"Weighted mean — {label}")
    subtitle = f" (better: {better})" if better else ""
    ax.set_title(
        f"Weighted mean (only queries with score ≥ {threshold:.2f}) — {label}{subtitle}",
        fontsize=11,
        fontweight="bold",
    )
    ax.grid(True, axis="y", linestyle=":", alpha=0.5)

    ymin, ymax = ax.get_ylim()
    ax.set_ylim(0, ymax * 1.18 if ymax > 0 else 1)

    fig.tight_layout()
    out_path = os.path.join(out_dir, f"{sanitize_filename(metric_id)}_weighted_mean.png")
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


RESULTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    parser = argparse.ArgumentParser(description="Per-query plots that flag answers below a score threshold, and weighted means.")
    parser.add_argument("json_folder", nargs="?", default=os.path.join(RESULTS, "runs"),
                        help="folder with the exported JSON files (default: results/runs)")
    parser.add_argument("--out", default=os.path.join(RESULTS, "graphs", "output"),
                        help="output folder (default: results/graphs/output)")
    args = parser.parse_args()

    folder = args.json_folder
    datasets, metric_defs = load_runs_files(folder)

    if not datasets:
        print("No compatible JSON file (schema 'f1-agent-runs/v1') found.")
        return

    print(f"Found {len(datasets)} JSON files:")
    for ds in datasets:
        print(f"  - {ds['file_name']} ({len(ds['runs'])} query)")

    threshold = ask_threshold()

    out_dir_1 = os.path.join(args.out, "plot-1-threshold-alerts")
    out_dir_2 = os.path.join(args.out, "plot-2-weighted-mean")
    os.makedirs(out_dir_1, exist_ok=True)
    os.makedirs(out_dir_2, exist_ok=True)

    # Collect every metric id found in the files
    all_metric_ids = list(metric_defs.keys())
    for ds in datasets:
        for r in ds["runs"]:
            for m_id in r.get("metrics", {}).keys():
                if m_id not in all_metric_ids:
                    all_metric_ids.append(m_id)

    for metric_id in all_metric_ids:
        if metric_id in SCORE_METRICS:
            continue

        info = metric_defs.get(metric_id, {"id": metric_id, "label": metric_id})
        plot_metric_threshold_alerts(datasets, metric_id, info, threshold, out_dir_1)
        plot_metric_weighted_mean(datasets, metric_id, info, threshold, out_dir_2)

    print("\nDone!")
    print(f"1. Plots flagging the queries below the threshold saved in: {out_dir_1}")
    print(f"2. Weighted mean plots (passed queries only) saved in: {out_dir_2}")


if __name__ == "__main__":
    main()