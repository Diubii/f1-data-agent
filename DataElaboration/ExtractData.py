import json
import csv
import glob
from pathlib import Path

def find_query_metrics(node):
    """
    Attraversa ricorsivamente il JSON a qualsiasi profondità
    per trovare ogni blocco che contiene 'queryId' e 'metrics'.
    """
    results = []
    if isinstance(node, dict):
        if "queryId" in node and isinstance(node.get("metrics"), dict):
            row = {
                "queryId": node["queryId"],
                "batchId": node.get("batchId"),  # Utile se unisci più batch
            }
            # Appiattisce tutte le chiavi di 'metrics' come colonne
            row.update(node["metrics"])
            results.append(row)
        
        # Continua a cercare nei figli nel caso ci siano sotto-strutture
        for value in node.values():
            results.extend(find_query_metrics(value))
            
    elif isinstance(node, list):
        for item in node:
            results.extend(find_query_metrics(item))
            
    return results

def export_jsons_to_csv(input_pattern: str, output_csv: str):
    all_rows = []
    
    # Legge tutti i file che corrispondono al pattern (es. "*.json" o "cartella/*.json")
    for file_path in sorted(glob.glob(input_pattern)):
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            extracted = find_query_metrics(data)
            for row in extracted:
                row["sourceFile"] = Path(file_path).name
            all_rows.extend(extracted)

    if not all_rows:
        print("Nessun dato trovato con 'queryId' e 'metrics'.")
        return

    # Ordina le righe per queryId (es. q01, q02, q03...)
    all_rows.sort(key=lambda x: str(x.get("queryId", "")))

    # Costruisce l'intestazione dinamica mantenendo l'ordine di apparizione
    headers = []
    for row in all_rows:
        for key in row.keys():
            if key not in headers:
                headers.append(key)

    # Scrive il file CSV
    with open(output_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"Fatto! Estratte {len(all_rows)} righe in '{output_csv}'.")

# --- ESEMPIO DI UTILIZZO ---
if __name__ == "__main__":
    # Se hai un solo file, metti il suo nome (es. "dati.json")
    # Se hai tanti file in una cartella, usa "*.json" o "percorso/cartella/*.json"
    export_jsons_to_csv(input_pattern="*.json", output_csv="metriche_estratte.csv")