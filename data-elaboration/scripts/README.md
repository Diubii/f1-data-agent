# Data elaboration scripts

Python scripts that turn the dashboard's Export JSON files (schema `f1-agent-runs/v1`) into charts and tables.

## Index

- [highlightedScoresPlots.py](#highlightedscoresplotspy): per-query charts that flag answers below a score threshold
- [PlotsImprovements.py](#plotsimprovementspy): mean of each metric per improvement, as a CSV and bar charts
- [naming.py](#namingpy): parser of the export file names, used by `PlotsImprovements.py`

Requirements: Python 3.10+, `matplotlib` and `numpy`.

## highlightedScoresPlots.py

```bash
python highlightedScoresPlots.py
```

It asks for the folder that holds the JSON files (Enter means the current folder) and the pass threshold (`0.7` or `7` out of 10). Each answer’s score is `supervisedScore` (0–10, scaled to 0–1) when you set one, otherwise `judgeScore`. For each performance metric (`supervisedScore`, `judgeScore` and `judgePass` are skipped), it writes into the JSON folder:

- `grafici-1-segnalazione-soglia/<metric>_soglia.png`: the value of every query, one panel per file, with the queries below the threshold in red;
- `grafici-2-media-pesata/<metric>_media_pesata.png`: the mean of each file over the answers that pass the threshold only.

## PlotsImprovements.py

```bash
cd ../runs
python ../scripts/PlotsImprovements.py
```

It reads every `*.json` in the **current folder**, recognises it by name (see `naming.py`) and skips the files that do not match. It writes into the current folder:

- `medie-per-improvement.csv`: one row per configuration (query set, tools, model) and improvement, one column per metric;
- `grafici-improvement/improvement_<metric>.png`: one bar chart per metric, with improvements on the x axis and one bar per configuration.

## naming.py

This module has no command line. `parse_name(stem)` splits a file name written by **Export JSON** in the dashboard:

```text
<querySet>_imp<N>_<tools>_<model>[-run<K>].json
```

It returns `{set, imp, tools, model, run}`, or `None` when the name does not follow the convention. `PlotsImprovements.py` first removes the campaign’s `<id>_` prefix (e.g. `12_standard_imp1_json_gemini-3.5-flash-lite`). The convention is defined in `web/src/lib/exportName.ts`: change both together.
