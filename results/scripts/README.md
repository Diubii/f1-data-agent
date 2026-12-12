# Data elaboration scripts

Python scripts that turn the dashboard's Export JSON files (schema `f1-agent-runs/v1`) into charts and tables.

## Index

- [highlightedScoresPlots.py](#highlightedscoresplotspy): per-query charts that flag answers below a score threshold
- [plotsImprovements.py](#plotsimprovementspy): mean of each metric per improvement, as a CSV and bar charts
- [naming.py](#namingpy): parser of the export file names, used by `plotsImprovements.py`

Requirements: Python 3.10+, `matplotlib` and `numpy`.

Both scripts take the same arguments, and paths are relative to where you launch them:

```text
python <script> [json_folder] [--out OUT]
```

- `json_folder`: the folder with the exported JSON files. Default `results/runs`.
- `--out`: where the CSV and the plots go. Default `results/graphs/output`; it is created if missing.

## highlightedScoresPlots.py

```bash
python highlightedScoresPlots.py                                    # results/runs -> results/graphs/output
python highlightedScoresPlots.py ../archive/previous-runs --out ../graphs/previous-runs
```

It asks for the pass threshold (`0.7` or `7` out of 10). Each answer’s score is `supervisedScore` (0–10, scaled to 0–1) when you set one, otherwise `judgeScore`. For each performance metric (`supervisedScore`, `judgeScore` and `judgePass` are skipped), it writes into `--out`:

- `plot-1-threshold-alerts/<metric>_threshold.png`: each point shows the metric value on a shared vertical scale, except for latency and tokens where each panel scales independently to keep small differences visible. The query label includes its score and source. Red crosses mark scores below the threshold and grey squares mark unscored answers. Queries and panels without metric values are omitted.
- `plot-2-weighted-mean/<metric>_weighted_mean.png`: the score-weighted mean over answers that pass the threshold. Files with no positive weight are omitted.

## plotsImprovements.py

```bash
python plotsImprovements.py                                         # results/runs -> results/graphs/output
python plotsImprovements.py ../runs --out ../graphs/2a-improvements-standard-v0-mattia
```

It reads every `*.json` in the JSON folder, recognises it by name (see `naming.py`) and skips the files that do not match. It writes into `--out`:

- `means-improvements.csv`: one row per configuration (query set, tools, model) and improvement, one column per metric;
- `plot-improvement/improvement_<metric>.png`: one bar chart per metric, with improvements on the x axis and one bar per configuration. Only improvements with data for that metric appear. Zero counts as data.

## naming.py

This module has no command line. `parse_name(stem)` splits a file name written by **Export JSON** in the dashboard:

```text
<querySet>_imp<N>_<tools>_<model>[-run<K>].json
```

It returns `{set, imp, tools, model, run}`, or `None` when the name does not follow the convention. `plotsImprovements.py` first removes the campaign’s `<id>_` prefix (e.g. `12_standard_imp1_json_gemini-3.5-flash-lite`). The convention is defined in `web/src/lib/exportName.ts`: change both together.
