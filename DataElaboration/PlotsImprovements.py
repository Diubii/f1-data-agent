import json
import csv
import glob
import re
from pathlib import Path
from collections import defaultdict
import matplotlib.pyplot as plt
from naming import parse_name

# ==========================================
# CONFIGURAZIONE
# ==========================================
CARTELLA_JSON = "."                          # "." = cartella corrente
OUTPUT_CSV = "medie_per_improvement.csv"     # Medie per improvement e modello
CARTELLA_GRAFICI = "grafici_improvement"

# Nome file atteso (vedi naming.py): [<numero>_]<set>_imp<N>_<tools>_<modello>[-run<K>].json
# Ogni barra/colore del grafico è una configurazione: set di query, tool e modello.

ORDINE_METRICHE = [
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
# 1. ESTRAZIONE RICORSIVA DAI JSON (come Plots.py)
# ==========================================
def find_query_metrics(node):
    """Cerca ricorsivamente ogni blocco con 'queryId' e 'metrics' a qualsiasi profondità."""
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
# 2. CARICAMENTO: raggruppa per (improvement, modello)
# ==========================================
file_paths = sorted(glob.glob(str(Path(CARTELLA_JSON) / "*.json")))
if not file_paths:
    raise FileNotFoundError(f"Nessun file .json trovato in: {Path(CARTELLA_JSON).resolve()}")

# valori[metrica][configurazione][imp] = lista di valori (tutte le query di tutti i run)
valori = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
improvements, modelli = set(), set()

def parse_filename(stem):
    """Rimuove l'eventuale prefisso '<numero>_' e spazi superflui, poi applica parse_name."""
    pulito = re.sub(r"^\d+_", "", stem.strip())
    return parse_name(pulito)


print(f"Trovati {len(file_paths)} file JSON:")
for fp in file_paths:
    nome = Path(fp).stem
    info = parse_filename(nome)
    if not info:
        print(f"  - {Path(fp).name}: nome non riconosciuto (atteso [<numero>_]<set>_imp<N>_<tools>_<modello>), saltato")
        continue
    imp = info["imp"]
    modello = f"{info['set']}, {info['tools']}, {info['model']}"
    improvements.add(imp)
    modelli.add(modello)

    with open(fp, "r", encoding="utf-8") as f:
        righe = find_query_metrics(json.load(f))
    for riga in righe:
        for metrica, val in riga.items():
            if val is None or val == "":
                continue
            try:
                valori[metrica][modello][imp].append(float(val))
            except (ValueError, TypeError):
                pass
    print(f"  - {Path(fp).name}: imp{imp}, {modello}, {len(righe)} query")

if not improvements:
    raise ValueError("Nessun file con nome [<numero>_]<set>_imp<N>_<tools>_<modello> trovato.")

improvements = sorted(improvements)
modelli = sorted(modelli)
metriche = [m for m in ORDINE_METRICHE if m in valori] + sorted(set(valori) - set(ORDINE_METRICHE))

def media(lista):
    return sum(lista) / len(lista) if lista else None

# medie[metrica][modello][imp] = float | None
medie = {
    m: {mod: {imp: media(valori[m][mod].get(imp, [])) for imp in improvements} for mod in modelli}
    for m in metriche
}

# ==========================================
# 3. ESPORTAZIONE CSV
# ==========================================
with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["configuration", "improvement"] + metriche)
    for mod in modelli:
        for imp in improvements:
            writer.writerow(
                [mod, f"imp{imp}"]
                + [None if medie[m][mod][imp] is None else round(medie[m][mod][imp], 6) for m in metriche]
            )
print(f"\nMedie per improvement salvate in '{OUTPUT_CSV}'.")

# ==========================================
# 4. UN ISTOGRAMMA (BAR PLOT) PER METRICA
# ==========================================
out_dir = Path(CARTELLA_GRAFICI)
out_dir.mkdir(exist_ok=True)
etichette_x = [f"imp{imp}" for imp in improvements]

creati = 0
for metrica in metriche:
    modelli_attivi = [
        mod for mod in modelli
        if any(medie[metrica][mod][imp] is not None for imp in improvements)
    ]
    if not modelli_attivi:
        continue

    n_mod = len(modelli_attivi)
    fig_width = max(8, len(improvements) * max(1.8, n_mod * 0.65))
    fig, ax = plt.subplots(figsize=(fig_width, 5))

    total_bar_width = 0.8
    single_width = total_bar_width / n_mod

    for idx, mod in enumerate(modelli_attivi):
        xs_mod = []
        ys_mod = []
        for i, imp in enumerate(improvements):
            val = medie[metrica][mod][imp]
            if val is not None:
                xs_mod.append(i - (total_bar_width / 2) + (idx + 0.5) * single_width)
                ys_mod.append(val)

        bars = ax.bar(
            xs_mod,
            ys_mod,
            width=single_width * 0.92,
            label=mod,
            edgecolor="black",
            linewidth=0.6,
            alpha=0.9,
        )
        for bar, y in zip(bars, ys_mod):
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

    ax.set_title(f"Media per improvement: {metrica}", fontsize=13, fontweight="bold")
    ax.set_xlabel("Improvement")
    ax.set_ylabel(f"{metrica} (media)")
    ax.set_xticks(range(len(etichette_x)))
    ax.set_xticklabels(etichette_x)
    ax.set_axisbelow(True)
    ax.grid(axis="y", linestyle="--", alpha=0.5)

    ymin, ymax = ax.get_ylim()
    ax.set_ylim(min(0, ymin), ymax * 1.15 if ymax > 0 else 1)

    ax.legend(title="Query set, tool, modello", fontsize=8, bbox_to_anchor=(1.02, 1), loc="upper left")
    fig.tight_layout()
    fig.savefig(out_dir / f"improvement_{metrica}.png", dpi=150)
    plt.close(fig)
    creati += 1

print(f"Creati {creati} grafici nella cartella '{out_dir}/'.")
