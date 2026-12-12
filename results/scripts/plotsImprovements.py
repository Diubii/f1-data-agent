import argparse
import json
import csv
import glob
import math
import re
from pathlib import Path
from collections import defaultdict
import matplotlib.pyplot as plt
from naming import parse_name

# ==========================================
# CONFIGURATION
# ==========================================
RESULTS = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser(description="Mean of each metric per improvement: a CSV and one bar plot per metric.")
parser.add_argument("json_folder", nargs="?", default=RESULTS / "runs", type=Path,
                    help="folder with the exported JSON files (default: results/runs)")
parser.add_argument("--out", default=RESULTS / "graphs" / "output", type=Path,
                    help="output folder (default: results/graphs/output)")
args = parser.parse_args()

JSON_FOLDER = args.json_folder
OUTPUT_CSV = args.out / "means-improvements.csv"   # Means per improvement and configuration
PLOT_FOLDER = args.out / "plot-improvement"

# Expected file name (see naming.py): [<number>_]<set>_imp<N>_<tools>_<model>[-run<K>].json
# Each bar/colour of a plot is one configuration: query set, tools and model.

METRIC_ORDER = [
    "e2eLatencyMs",
    "inputTokens",
    "outputTokens",
    "steps",
    "stepEfficiency",
    "executionAccuracy",
    "loops",
    "toolCalls",
    "redundantToolCalls",
    "faithfulness",
    "answerRelevancy",
    "contextUtilization",
    "factualCorrectness",
    "judgeScore",
    "judgePass",
]

# ==========================================
# 1. RECURSIVE EXTRACTION FROM THE JSON
# ==========================================
def find_query_metrics(node):
    """Recursively finds every block with 'queryId' and 'metrics', at any depth."""
    results = []
    if isinstance(node, dict):
        if "queryId" in node and isinstance(node.get("metrics"), dict):
            results.append(dict(node["metrics"]))
        for value in node.values():
            results.extend(find_query_metrics(value))
    elif isinstance(node, list):
        for item in node:
            results.extend(find_query_metrics(item))
    return results

# ==========================================
# 2. LOADING: grouped by (improvement, configuration)
# ==========================================
file_paths = sorted(glob.glob(str(Path(JSON_FOLDER) / "*.json")))
if not file_paths:
    raise FileNotFoundError(f"No .json file found in: {Path(JSON_FOLDER).resolve()}")

# values[metric][configuration][imp] = list of values (every query of every run)
values = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
improvements, configs = set(), set()

def parse_filename(stem):
    """Removes the optional '<number>_' prefix and stray spaces, then applies parse_name."""
    pulito = re.sub(r"^\d+_", "", stem.strip())
    return parse_name(pulito)


print(f"Found {len(file_paths)} JSON files:")
for fp in file_paths:
    stem = Path(fp).stem
    info = parse_filename(stem)
    if not info:
        print(f"  - {Path(fp).name}: name not recognised (expected [<number>_]<set>_imp<N>_<tools>_<model>), skipped")
        continue
    imp = info["imp"]
    config = f"{info['set']}, {info['tools']}, {info['model']}"
    improvements.add(imp)
    configs.add(config)

    with open(fp, "r", encoding="utf-8") as f:
        rows = find_query_metrics(json.load(f))
    for row in rows:
        for metric, val in row.items():
            if val is None or val == "":
                continue
            try:
                number = float(val)
                if math.isfinite(number):
                    values[metric][config][imp].append(number)
            except (ValueError, TypeError):
                pass
    print(f"  - {Path(fp).name}: imp{imp}, {config}, {len(rows)} query")

if not improvements:
    raise ValueError("No file named [<number>_]<set>_imp<N>_<tools>_<model> found.")

improvements = sorted(improvements)
configs = sorted(configs)
metrics = [m for m in METRIC_ORDER if m in values] + sorted(set(values) - set(METRIC_ORDER))

def mean(items):
    return sum(items) / len(items) if items else None

# means[metric][configuration][imp] = float | None
means = {
    m: {mod: {imp: mean(values[m][mod].get(imp, [])) for imp in improvements} for mod in configs}
    for m in metrics
}

# ==========================================
# 3. CSV EXPORT
# ==========================================
args.out.mkdir(parents=True, exist_ok=True)
with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["configuration", "improvement"] + metrics)
    for mod in configs:
        for imp in improvements:
            writer.writerow(
                [mod, f"imp{imp}"]
                + [None if means[m][mod][imp] is None else round(means[m][mod][imp], 6) for m in metrics]
            )
print(f"\nMeans per improvement saved in '{OUTPUT_CSV}'.")

# ==========================================
# 4. ONE BAR PLOT PER METRIC
# ==========================================
out_dir = Path(PLOT_FOLDER)
out_dir.mkdir(parents=True, exist_ok=True)

created = 0
for metric in metrics:
    active_configs = [
        mod for mod in configs
        if any(means[metric][mod][imp] is not None for imp in improvements)
    ]
    if not active_configs:
        continue

    active_improvements = [
        imp for imp in improvements
        if any(means[metric][mod][imp] is not None for mod in active_configs)
    ]
    x_labels = [f"imp{imp}" for imp in active_improvements]
    n_mod = len(active_configs)
    fig_width = max(8, len(active_improvements) * max(1.8, n_mod * 0.65))
    fig, ax = plt.subplots(figsize=(fig_width, 5))

    total_bar_width = 0.8
    single_width = total_bar_width / n_mod

    for idx, mod in enumerate(active_configs):
        xs = []
        ys = []
        for i, imp in enumerate(active_improvements):
            val = means[metric][mod][imp]
            if val is not None:
                xs.append(i - (total_bar_width / 2) + (idx + 0.5) * single_width)
                ys.append(val)

        bars = ax.bar(
            xs,
            ys,
            width=single_width * 0.92,
            label=mod,
            edgecolor="black",
            linewidth=0.6,
            alpha=0.9,
        )
        for bar, y in zip(bars, ys):
            label_str = f"{y:.2f}" if abs(y) < 100 else f"{y:.0f}"
            ax.annotate(
                label_str,
                xy=(bar.get_x() + bar.get_width() / 2, bar.get_height()),
                xytext=(0, 4),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8,
            )

    ax.set_title(f"Mean per improvement: {metric}", fontsize=13, fontweight="bold")
    ax.set_xlabel("Improvement")
    ax.set_ylabel(f"{metric} (mean)")
    ax.set_xticks(range(len(x_labels)))
    ax.set_xticklabels(x_labels)
    ax.set_axisbelow(True)
    ax.grid(axis="y", linestyle="--", alpha=0.5)

    ymin, ymax = ax.get_ylim()
    ax.set_ylim(min(0, ymin), ymax * 1.15 if ymax > 0 else 1)

    ax.legend(title="Query set, tools, model", fontsize=8, bbox_to_anchor=(1.02, 1), loc="upper left")
    fig.tight_layout()
    fig.savefig(out_dir / f"improvement_{metric}.png", dpi=150)
    plt.close(fig)
    created += 1

print(f"Created {created} plots in '{out_dir}/'.")
