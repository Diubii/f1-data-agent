# Data elaboration scripts

Python scripts that turn the dashboard's Export JSON files (schema `f1-agent-runs/v1`) into charts and tables.

## Index

- [highlightedScoresPlots.py](#highlightedscoresplotspy): per-query charts that flag answers below a score threshold
- [plotsImprovements.py](#plotsimprovementspy): mean of each metric per improvement, as a CSV and bar charts
- [naming.py](#namingpy): parser of the export file names, used by `plotsImprovements.py` and `load_runs.py`
- [plot_style.py](#plot_stylepy): shared color palettes, model/source/improvement labels, and Matplotlib thesis styling configuration
- [load_runs.py](#load_runspy): unified run loader, model/source normalizer, and score resolver used by `plot_06_*` through `plot_09_*`
- [plot_01_execution_accuracy.py](#plot_01_execution_accuracypy): bar chart comparing the number of fully passed queries across the three baseline models (runs 1–3)
- [plot_02_configs_metrics_comparison.py](#plot_02_configs_metrics_comparisonpy): grouped bar charts comparing PDF (runs 4–6), Web Tools (runs 7–9), and All Tools / JSON (runs 19–21) across models
- [plot_03_improvements_comparison.py](#plot_03_improvements_comparisonpy): grouped bar charts comparing improvement levels 1 to 4 (runs 10–21) across models
- [plot_04_analytical_improvements.py](#plot_04_analytical_improvementspy): grouped bar charts comparing improvement levels 1, 3, and 4 on the Analytical prompt set (runs 22–30), excluding RAGAS metrics
- [plot_05_ragas_analytical.py](#plot_05_ragas_analyticalpy): summary and per-query (`Q1`–`Q6`) bar charts for the active RAGAS metrics on Analytical Improvement 4 (runs 28–30)
- [plot_06_raincloud_improvements.py](#plot_06_raincloud_improvementspy): three-panel raincloud plots tracking score distribution, density, and zero-score failures from Improvement 1 to 4 (runs 10–21)
- [plot_07_heatmap_datasource.py](#plot_07_heatmap_datasourcepy): annotated `3 Models × 3 Data Sources` heatmap comparing PDF, WEB, and JSON reliability and dispersion at Improvement 4 (runs 4–9 and 19–21)
- [plot_08_dumbbell_recovery.py](#plot_08_dumbbell_recoverypy): per-query dumbbell variation plots showing score recovery from Improvement 1 to Improvement 4 on Standard (runs 10–12 vs 19–21) and Analytical (runs 22–24 vs 28–30) prompt sets
- [plot_09_model_comparison_queries.py](#plot_09_model_comparison_queriespy): multi-model Cleveland range dot plots comparing all three models per query at Improvement 4 on Standard (runs 19–21) and Analytical (runs 28–30) prompt sets

Requirements: Python 3.10+, `matplotlib`, `numpy`, and `pandas` (required by `load_runs.py` and `plot_06_*` through `plot_09_*`; no `scipy` or `seaborn` dependency).

The exploratory scripts (`highlightedScoresPlots.py` and `plotsImprovements.py`) take the same arguments, and paths are relative to where you launch them:

```text
python <script> [json_folder] [--out OUT]
```

- `json_folder`: the folder with the exported JSON files. Default `results/runs`.
- `--out`: where the CSV and the plots go. Default `results/graphs/output`; it is created if missing.

The thesis figure scripts (`plot_01_*` through `plot_09_*`) are self-contained inside `results/scripts/`, take no command-line arguments, read directly from `results/runs/`, and write 300 DPI outputs into dedicated per-script subfolders under `results/graphs/<script_name_without_plot_prefix>/` (`plot_01_*`–`plot_05_*` export both `.png` and vector `.pdf`; `plot_06_*`–`plot_09_*` export `.png`).

---

## highlightedScoresPlots.py

```bash
python highlightedScoresPlots.py                                    # results/runs -> results/graphs/output
python highlightedScoresPlots.py ../archive/previous-runs --out ../graphs/previous-runs
```

It asks for the pass threshold (`0.7` or `7` out of 10). Each answer’s score is `supervisedScore` (0–10, scaled to 0–1) when you set one, otherwise `judgeScore`. For each performance metric (`supervisedScore`, `judgeScore` and `judgePass` are skipped), it writes into `--out`:

- `plot-1-threshold-alerts/<metric>_threshold.png`: the value of every query, one panel per file, with the queries below the threshold in red;
- `plot-2-weighted-mean/<metric>_weighted_mean.png`: the mean of each file over the answers that pass the threshold only.

## plotsImprovements.py

```bash
python plotsImprovements.py                                         # results/runs -> results/graphs/output
python plotsImprovements.py ../runs --out ../graphs/2a-improvements-standard-v0-mattia
```

It reads every `*.json` in the JSON folder, recognises it by name (see `naming.py`) and skips the files that do not match. It writes into `--out`:

- `means-improvements.csv`: one row per configuration (query set, tools, model) and improvement, one column per metric;
- `plot-improvement/improvement_<metric>.png`: one bar chart per metric, with improvements on the x axis and one bar per configuration.

## naming.py

This module has no command line. `parse_name(stem)` splits a file name written by **Export JSON** in the dashboard:

```text
<querySet>_imp<N>_<tools>_<model>[-run<K>].json
```

It returns `{set, imp, tools, model, run}`, or `None` when the name does not follow the convention. `plotsImprovements.py` and `load_runs.py` first remove the campaign’s `<id>_` prefix (e.g. `12_standard_imp1_json_gemini-3.5-flash-lite`). The convention is defined in `web/src/lib/exportName.ts`: change both together.

---

## plot_style.py

This module has no command line and is imported by all thesis plotting scripts (`plot_01_*` through `plot_09_*`) to enforce consistent typography, layout, and color coding across every figure in the thesis. It defines:

- `MODEL_ORDER`, `MODEL_LABELS`, `MODEL_PALETTES`: canonical ordering (`["llama3.2-3b", "qwen3.5-4b", "gemini-3.5-flash-lite"]`), clean display names (`Llama 3.2 (3B)`, `Qwen 3.5 (4B)`, `Gemini 3.5 Flash-Lite`), and distinct model color identities—blue (`#1D4ED8`) for Llama 3.2, violet (`#6D28D9`) for Qwen 3.5, and teal (`#0F766E`) for Gemini 3.5 Flash-Lite;
- `SOURCE_ORDER`, `SOURCE_LABELS`, `SOURCE_PALETTES`: ordering, labels, and color palettes for data source configurations (`pdf` in amber `#D97706`, `web` in sky blue `#0284C7`, and `json` in emerald green `#15803D`), used by `plot_02_configs_metrics_comparison.py` and `plot_07_heatmap_datasource.py`;
- `IMPROVEMENT_ORDER`, `IMPROVEMENT_LABELS`, `IMPROVEMENT_PALETTES`: ordering (`imp1` to `imp4`), labels, and progressive blue-to-indigo intensity palette (`#93C5FD` $\rightarrow$ `#3B82F6` $\rightarrow$ `#1D4ED8` $\rightarrow$ `#1E1B4B`), used by `plot_03_improvements_comparison.py`, `plot_04_analytical_improvements.py`, `plot_06_raincloud_improvements.py`, and `plot_08_dumbbell_recovery.py`;
- `STATUS_PALETTE`: semantic color mapping (`passed`, `partial`, `failed`) for outcome-based charts;
- `apply_thesis_style()`: global helper that updates `matplotlib.rcParams` with publication-grade defaults (150 DPI preview, 300 DPI export, sans-serif typography, hidden top/right spines, and subtle dashed horizontal gridlines).

---

## load_runs.py

This shared data-loading module has no command line and is imported by `plot_06_*` through `plot_09_*`. It reads all `*.json` campaign files from `results/runs/`, parses campaign prefixes and metadata via `naming.py`, and returns a normalized `pandas.DataFrame`:

- `load_all_runs()`: normalizes model identifiers into `plot_style.MODEL_ORDER` (`llama3.2-3b`, `qwen3.5-4b`, `gemini-3.5-flash-lite`), resolves canonical data sources (`pdf`, `web`, `json`) across all run configurations, and computes the unified `finalScore` (`supervisedScore / 10.0` when available, falling back to `judgeScore`);
- `ensure_out_dir(folder_name)`: resolves and creates the target subfolder inside `results/graphs/` regardless of the working directory from which a script is launched.

---

## plot_01_execution_accuracy.py

```bash
python plot_01_execution_accuracy.py
```

This script takes no command-line arguments. It scans `results/runs/` for the three baseline campaign JSON files prefixed with `1_`, `2_`, and `3_`, identifies each model (`llama3.2-3b`, `qwen3.5-4b`, `gemini-3.5-flash-lite`) from the filename, and counts the number of completely passed queries (`status == "ok"` and `metrics.executionAccuracy >= 1.0`).

Each model is plotted as a single bar colored with its `primary` color from `MODEL_PALETTES`, with the exact passed count centered inside the bar in bold white text and the evaluation criterion stated in the English chart title (no legend). It writes into `results/graphs/01_execution_accuracy/`:

- `01_execution_accuracy.png`: 300 DPI raster bar chart;
- `01_execution_accuracy.pdf`: vector graphics version for LaTeX inclusion.

---

## plot_02_configs_metrics_comparison.py

```bash
python plot_02_configs_metrics_comparison.py
```

This script compares the three data source / tool configurations across models by loading runs `4`–`6` (**PDF**), `7`–`9` (**Web Tools**), and `19`–`21` (**All Tools / JSON**) from `results/runs/`. Bars are grouped by model along the x-axis and colored by source configuration using `SOURCE_PALETTES`.

At startup, it prompts in the terminal for a minimum score cutoff on a `1–10` scale. For each query, the unified score (`overallScore`) uses `supervisedScore` (`1–10` scale) when available, otherwise `judgeScore` (`0–1` scale) rescaled to `0–10` (`judgeScore * 10`). For every numeric/boolean metric in `metrics`—including `judgeScore`, `judgePass`, `supervisedScore`, and the composite `overallScore` (`1–10` scale)—it writes both `.png` and `.pdf` files into `results/graphs/02_configs_metrics_comparison/`:

- `mean/<metric>.{png,pdf}`: overall mean across all queries per model and source;
- `filtered_mean/<metric>_cutoff_<threshold>.{png,pdf}`: mean computed only over queries meeting or exceeding the terminal score cutoff (displaying sample counts `(n=...)`, or `N/A` when zero queries pass).

---

## plot_03_improvements_comparison.py

```bash
python plot_03_improvements_comparison.py
```

This script evaluates iterative prompt/pipeline refinements across improvement levels 1 to 4 (`imp1` through `imp4`) by loading runs `10`–`21` (three models per improvement level) from `results/runs/`. Bars are grouped by model along the x-axis and colored with progressively increasing intensity using `IMPROVEMENT_PALETTES`.

It prompts for the `1–10` score cutoff in the terminal and computes both overall means and filtered means for every numeric/boolean metric (including `judgeScore`, `judgePass`, `supervisedScore`, and the composite `overallScore` on a `1–10` scale), writing into `results/graphs/03_improvements_comparison/`:

- `mean/<metric>.{png,pdf}`: overall mean per model and improvement level;
- `filtered_mean/<metric>_cutoff_<threshold>.{png,pdf}`: filtered mean above the score threshold with valid query counts `(n=...)` or `N/A`.

---

## plot_04_analytical_improvements.py

```bash
python plot_04_analytical_improvements.py
```

This script performs the same improvement progression analysis on the **Analytical** prompt set by loading runs `22`–`30` from `results/runs/`, which cover improvement levels `imp1` (runs `22`–`24`), `imp3` (runs `25`–`27`), and `imp4` (runs `28`–`30`), reusing the corresponding progressive colors from `IMPROVEMENT_PALETTES`.

It automatically filters out the four RAGAS metrics (`faithfulness`, `answerRelevancy`, `contextUtilization`, `factualCorrectness`), prompts for the `1–10` score cutoff, and generates both overall and filtered grouped bar charts for all remaining metrics (including `judgeScore`, `judgePass`, `supervisedScore`, and `overallScore`), writing into `results/graphs/04_analytical_improvements/`:

- `mean/<metric>.{png,pdf}`: overall mean per model and Analytical improvement level;
- `filtered_mean/<metric>_cutoff_<threshold>.{png,pdf}`: filtered mean above the score threshold with `(n=...)` annotations or `N/A`.

---

## plot_05_ragas_analytical.py

```bash
python plot_05_ragas_analytical.py
```

This script focuses exclusively on the RAGAS evaluation metrics for the final **Analytical Improvement 4** runs (`28`, `29`, and `30` in `results/runs/`). It analyzes the three active RAGAS metrics—**Faithfulness** (`faithfulness`), **Answer Relevancy** (`answerRelevancy`), and **Context Utilization** (`contextUtilization`)—while excluding `factualCorrectness` (always `N/A` because analytical prompts do not have ground-truth expected answers).

It prompts for the `1–10` score cutoff (using `supervisedScore` with fallback to `judgeScore * 10`) and writes `.png` and `.pdf` charts into `results/graphs/05_ragas_analytical/`:

- `mean/<metric>.{png,pdf}`: overall mean across all six analytical prompts per model (colored with `MODEL_PALETTES`);
- `filtered_mean/<metric>_cutoff_<threshold>.{png,pdf}`: mean computed only over queries meeting or exceeding the terminal score cutoff, with `(n=...)` annotations or `N/A`;
- `per_query/<model>_<metric>.{png,pdf}`: nine per-prompt breakdown charts (3 models $\times$ 3 RAGAS metrics) plotting individual scores for `Q1` through `Q6` alongside a dashed horizontal line indicating the model's mean.

---

## plot_06_raincloud_improvements.py

```bash
python plot_06_raincloud_improvements.py
```

This script takes no command-line arguments and visualizes the full distribution of `finalScore` (`supervisedScore / 10` with fallback to `judgeScore`) across improvement levels `Imp 1` to `Imp 4` strictly on runs `10`–`21` (`queries.json`, `JSON` data source) so all columns compare the exact same 10 queries.

For each model panel (styled with `IMPROVEMENT_PALETTES`), it combines a pure-NumPy 1D Gaussian half-KDE curve, a central boxplot, jittered individual query dots (highlighting `0.0` failures in red via `STATUS_PALETTE["failed"]`), and a bottom zero-failure counter (`0s: X/10`). It writes into `results/graphs/06_raincloud_improvements/`:

- `raincloud_runs10_21_finalScore.png`: 300 DPI three-panel raincloud chart.

---

## plot_07_heatmap_datasource.py

```bash
python plot_07_heatmap_datasource.py
```

This script compares data source reliability and score dispersion at `Imp 4` on `queries.json` by loading runs `4`–`6` (**PDF**), `7`–`9` (**WEB**), and `19`–`21` (**JSON**). It renders an annotated `3 Models × 3 Data Sources` heatmap (`PDF`, `WEB`, `JSON`) with adaptive text contrast where each cell displays the **Mean**, **Median**, **Interquartile Range (IQR)**, and **zero-score count** (`0s: X/10`). It writes into `results/graphs/07_heatmap_datasource/`:

- `heatmap_datasource_finalScore.png`: 300 DPI annotated heatmap.

---

## plot_08_dumbbell_recovery.py

```bash
python plot_08_dumbbell_recovery.py
```

This script tracks per-query `finalScore` progression between `Imp 1` and `Imp 4` across three model subplots, with queries ordered naturally from `q01` (top) to `q10` / `q06` (bottom). Connecting segments are color-coded using `STATUS_PALETTE` to distinguish **Improved** (green), **Unchanged** (slate gray), and **Degraded** (red) queries. It writes into `results/graphs/08_dumbbell_recovery/`:

- `dumbbell_standard_imp1_vs_imp4.png`: Standard prompt set (`queries.json`, runs `10`–`12` vs `19`–`21`);
- `dumbbell_analytic_imp1_vs_imp4.png`: Analytical prompt set (`queries.analytic.json`, runs `22`–`24` vs `28`–`30`).

---

## plot_09_model_comparison_queries.py

```bash
python plot_09_model_comparison_queries.py
```

This script compares all three models side-by-side on each individual query at `Imp 4`, ordered naturally from `q01` (top) to `q10` / `q06` (bottom). For every query row, a horizontal range bar spans the minimum-to-maximum inter-model spread, overlaid with distinct model markers colored via `MODEL_PALETTES`. It writes into `results/graphs/09_model_comparison_queries/`:

- `model_comparison_standard_imp4.png`: Standard prompt set at `Imp 4` (runs `19`–`21`);
- `model_comparison_analytic_imp4.png`: Analytical prompt set at `Imp 4` (runs `28`–`30`).