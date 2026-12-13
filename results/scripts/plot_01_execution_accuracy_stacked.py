"""
Generates a simple bar chart showing the number of passed queries (executionAccuracy == 1)
comparing the 3 models (files 1_*, 2_*, 3_* in \results\runs).
Saves outputs to \results\graphs\01_execution_accuracy\.
"""

import json
import re
from pathlib import Path
import matplotlib.pyplot as plt

from plot_style import (
    MODEL_ORDER,
    MODEL_LABELS,
    MODEL_PALETTES,
    apply_thesis_style,
)


def extract_model_from_filename(filename: str) -> str:
    """
    Extracts the model name from the pattern:
    <n>_<dataset>_<model>_<timestamp>.json
    """
    stem = Path(filename).stem
    for model_name in MODEL_ORDER:
        if model_name in stem:
            return model_name
    match = re.match(r"^\d+_[^_]+_(.+)_\d{4}-\d{2}-\d{2}T", stem)
    if match:
        return match.group(1)
    raise ValueError(f"Unable to determine model name from file: {filename}")


def count_passed_runs(runs: list[dict]) -> dict[str, int]:
    """
    Counts fully passed queries (status == 'ok' and executionAccuracy == 1).
    """
    passed = 0
    for run in runs:
        status = run.get("status", "error")
        metrics = run.get("metrics") or {}
        acc = metrics.get("executionAccuracy")

        if status == "ok" and acc is not None and acc >= 1.0:
            passed += 1

    return {"passed": passed, "total": len(runs)}


def load_experiment_files(runs_dir: Path, prefixes: tuple[str, ...] = ("1_", "2_", "3_")) -> dict[str, dict]:
    """Loads the JSON files matching the given prefixes from \results\runs."""
    data_by_model = {}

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

        runs = payload.get("runs", [])
        stats = count_passed_runs(runs)
        stats["filename"] = filepath.name
        data_by_model[model_name] = stats

    return data_by_model


def main():
    apply_thesis_style()

    script_path = Path(__file__).resolve()
    scripts_dir = script_path.parent
    results_dir = scripts_dir.parent
    runs_dir = results_dir / "runs"

    # Creates a dedicated subfolder inside \results\graphs\
    # e.g., plot_01_execution_accuracy.py -> \results\graphs\01_execution_accuracy\
    script_folder_name = script_path.stem.removeprefix("plot_")
    output_dir = results_dir / "graphs" / script_folder_name
    output_dir.mkdir(parents=True, exist_ok=True)

    data_by_model = load_experiment_files(runs_dir, prefixes=("1_", "2_", "3_"))

    models = [m for m in MODEL_ORDER if m in data_by_model]
    x_positions = range(len(models))
    x_labels = [MODEL_LABELS.get(m, m) for m in models]

    fig, ax = plt.subplots(figsize=(7.8, 5.0))
    bar_width = 0.50

    max_total = max(data_by_model[m]["total"] for m in models)

    for idx, model in enumerate(models):
        stats = data_by_model[model]
        palette = MODEL_PALETTES[model]
        passed = stats["passed"]

        ax.bar(
            idx,
            passed,
            width=bar_width,
            color=palette["primary"],
            edgecolor="white",
            linewidth=1.2,
            zorder=3,
        )

        # Exact count centered inside the bar
        if passed > 0:
            ax.text(
                idx,
                passed / 2,
                f"{passed}",
                ha="center",
                va="center",
                color="white",
                fontweight="bold",
                fontsize=12,
                zorder=4,
            )

    ax.set_xticks(list(x_positions))
    ax.set_xticklabels(x_labels)
    ax.set_ylabel("Passed Queries")
    ax.set_title(
        f"Passed Queries by Model (executionAccuracy = 1, out of {max_total} queries)",
        pad=16,
    )
    ax.set_ylim(0, max_total + 2.0)
    ax.set_yticks(range(0, max_total + 1, 4))
    ax.yaxis.grid(True, zorder=0)

    plt.tight_layout()

    out_png = output_dir / f"{script_folder_name}.png"
    out_pdf = output_dir / f"{script_folder_name}.pdf"
    plt.savefig(out_png)
    plt.savefig(out_pdf)
    plt.close()

    print("Chart successfully saved:")
    print(f" - {out_png}")
    print(f" - {out_pdf}")


if __name__ == "__main__":
    main()