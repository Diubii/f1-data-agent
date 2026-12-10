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
CARTELLA_JSON = "."                  # "." = cartella corrente, oppure es. "risultati_json"
OUTPUT_CSV = "metriche_unite.csv"    # File CSV riepilogativo
CARTELLA_GRAFICI = "grafici_confronto"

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
# 1. ESTRAZIONE RICORSIVA DAI JSON
# ==========================================
def find_query_metrics(node):
    """Cerca ricorsivamente ogni blocco con 'queryId' e 'metrics' a qualsiasi profondità."""
    results = []
    if isinstance(node, dict):
        if "queryId" in node and isinstance(node.get("metrics"), dict):
            row = {
                "queryId": str(node["queryId"]),
                "batchId": node.get("batchId"),
            }
            row.update(node["metrics"])
            results.append(row)
        for value in node.values():
            results.extend(find_query_metrics(value))
    elif isinstance(node, list):
        for item in node:
            results.extend(find_query_metrics(item))
    return results

def query_sort_key(q_id):
    """Ordina q01, q02, ..., q10 in modo naturale."""
    nums = re.sub(r"\D", "", str(q_id))
    return (int(nums) if nums else 0, str(q_id))

# ==========================================
# 2. CARICAMENTO DI TUTTI I FILE NELLA CARTELLA
# ==========================================
pattern = str(Path(CARTELLA_JSON) / "*.json")
file_paths = sorted(glob.glob(pattern))

if not file_paths:
    raise FileNotFoundError(f"Nessun file .json trovato in: {Path(CARTELLA_JSON).resolve()}")

print(f"Trovati {len(file_paths)} file JSON:")
all_rows = []
file_names = []

for fp in file_paths:
    nome_pulito = Path(fp).stem
    # Solo i file con la naming convention dell'export (vedi naming.py)
    if not parse_name(nome_pulito):
        print(f"  - {Path(fp).name}: nome non riconosciuto (atteso <set>_imp<N>_<tools>_<modello>), saltato")
        continue
    file_names.append(nome_pulito)
    with open(fp, "r", encoding="utf-8") as f:
        data = json.load(f)
    extracted = find_query_metrics(data)
    for row in extracted:
        row["sourceFile"] = nome_pulito
    all_rows.extend(extracted)
    print(f"  - {Path(fp).name}: {len(extracted)} query estratte")

if not all_rows:
    raise ValueError("Nessun oggetto con 'queryId' e 'metrics' trovato nei file JSON.")

# ==========================================
# 3. CALCOLO MEDIE PER FILE E METRICA
# ==========================================
all_queries = sorted({r["queryId"] for r in all_rows}, key=query_sort_key)

chiavi_presenti = set()
for r in all_rows:
    chiavi_presenti.update(r.keys())

colonne_meta = {"queryId", "batchId", "sourceFile"}
metriche_trovate = [m for m in ORDINE_METRICHE if m in chiavi_presenti]
metriche_extra = sorted(chiavi_presenti - colonne_meta - set(metriche_trovate))
tutte_le_metriche = metriche_trovate + metriche_extra

# Struttura dati: valori[metrica][nome_file][queryId] = float
valori = defaultdict(lambda: defaultdict(dict))
# Medie: medie[metrica][nome_file] = float
medie = defaultdict(dict)
metriche_valide = []

for metrica in tutte_le_metriche:
    ha_dati = False
    for r in all_rows:
        val = r.get(metrica)
        if val is not None and val != "":
            try:
                valori[metrica][r["sourceFile"]][r["queryId"]] = float(val)
                ha_dati = True
            except (ValueError, TypeError):
                pass
    if ha_dati:
        metriche_valide.append(metrica)
        for fname in file_names:
            vals_file = list(valori[metrica][fname].values())
            if vals_file:
                medie[metrica][fname] = sum(vals_file) / len(vals_file)
    else:
        print(f"[Info] Metrica '{metrica}' saltata perché tutti i valori sono null.")

# ==========================================
# 4. ESPORTAZIONE CSV CON RIGHE 'AVERAGE'
# ==========================================
csv_headers = ["queryId", "sourceFile", "batchId"] + tutte_le_metriche
all_rows_sorted = sorted(all_rows, key=lambda r: (query_sort_key(r["queryId"]), r["sourceFile"]))

# Aggiunge in coda una riga AVERAGE per ogni file
average_rows = []
for fname in file_names:
    avg_row = {
        "queryId": "AVERAGE",
        "sourceFile": fname,
        "batchId": "-",
    }
    for metrica in tutte_le_metriche:
        if fname in medie[metrica]:
            avg_row[metrica] = round(medie[metrica][fname], 6)
        else:
            avg_row[metrica] = None
    average_rows.append(avg_row)

with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=csv_headers, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(all_rows_sorted)
    writer.writerows(average_rows)

print(f"\nTabella unificata (con righe AVERAGE) salvata in '{OUTPUT_CSV}'.")

# ==========================================
# 5. GENERAZIONE GRAFICI CON COLONNA AVERAGE
# ==========================================
out_dir = Path(CARTELLA_GRAFICI)
out_dir.mkdir(exist_ok=True)

# +1 sull'asse X per ospitare la colonna AVERAGE nel barplot
queries_con_avg = all_queries + ["AVERAGE"]
fig_width = max(11, len(queries_con_avg) * 0.78)

for metrica in metriche_valide:
    # --- GRAFICO A: LINEPLOT + LINEA MEDIA ORIZZONTALE ---
    plt.figure(figsize=(fig_width, 5))
    for fname in file_names:
        y_vals = [valori[metrica][fname].get(q, None) for q in all_queries]
        line, = plt.plot(all_queries, y_vals, marker="o", linewidth=2, markersize=6, label=fname)
        
        # Linea orizzontale tratteggiata per la media dello stesso file
        if fname in medie[metrica]:
            avg_val = medie[metrica][fname]
            plt.axhline(
                y=avg_val,
                color=line.get_color(),
                linestyle=":",
                linewidth=1.5,
                alpha=0.85,
                label=f"{fname} (Avg: {avg_val:.2f})"
            )

    plt.title(f"Andamento e Media: {metrica}", fontsize=13, fontweight="bold")
    plt.xlabel("Query ID")
    plt.ylabel(metrica)
    plt.xticks(rotation=45)
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend(title="Configurazione / File", bbox_to_anchor=(1.02, 1), loc="upper left")
    plt.tight_layout()
    plt.savefig(out_dir / f"lineplot_{metrica}.png", dpi=150)
    plt.close()

    # --- GRAFICO B: BARPLOT CON COLONNA FINALE 'AVERAGE' ---
    plt.figure(figsize=(fig_width, 5))
    x = list(range(len(queries_con_avg)))
    n_files = len(file_names)
    total_bar_width = 0.82
    single_width = total_bar_width / max(n_files, 1)

    for idx, fname in enumerate(file_names):
        y_vals = [valori[metrica][fname].get(q, 0.0) for q in all_queries]
        # Aggiunge il valore medio in coda per la colonna AVERAGE
        y_vals.append(medie[metrica].get(fname, 0.0))

        offsets = [i - (total_bar_width / 2) + (idx + 0.5) * single_width for i in x]
        bars = plt.bar(offsets, y_vals, width=single_width, label=fname)

        # Evidenzia leggermente la barra AVERAGE (bordo scuro e valore numerico sopra)
        avg_bar = bars[-1]
        avg_bar.set_edgecolor("black")
        avg_bar.set_linewidth(1.2)
        val_avg = y_vals[-1]
        label_str = f"{val_avg:.2f}" if val_avg < 100 else f"{val_avg:.0f}"
        plt.text(
            avg_bar.get_x() + avg_bar.get_width() / 2,
            avg_bar.get_height(),
            label_str,
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
            rotation=90 if n_files > 2 else 0
        )

    # Linea verticale di separazione prima della colonna AVERAGE
    plt.axvline(x=len(all_queries) - 0.5, color="gray", linestyle="--", linewidth=1.2)

    plt.title(f"Confronto per Query e Media Finale: {metrica}", fontsize=13, fontweight="bold")
    plt.xlabel("Query ID")
    plt.ylabel(metrica)
    plt.xticks(x, queries_con_avg, rotation=45)
    # Mette in grassetto l'etichetta AVERAGE sull'asse X
    plt.gca().get_xticklabels()[-1].set_fontweight("bold")
    plt.grid(axis="y", linestyle="--", alpha=0.5)
    plt.legend(title="Configurazione / File")
    plt.tight_layout()
    plt.savefig(out_dir / f"barplot_{metrica}.png", dpi=150)
    plt.close()

print(f"Creati {len(metriche_valide) * 2} grafici nella cartella '{out_dir}/'.")