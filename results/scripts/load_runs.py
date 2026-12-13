import json
import re
from pathlib import Path
import pandas as pd
import naming
from plot_style import MODEL_ORDER, IMPROVEMENT_ORDER

SCRIPTS_DIR = Path(__file__).resolve().parent
RESULTS_DIR = SCRIPTS_DIR.parent
RUNS_DIR = RESULTS_DIR / "runs"
GRAPHS_DIR = RESULTS_DIR / "graphs"


def ensure_out_dir(folder_name: str) -> Path:
    out_dir = GRAPHS_DIR / folder_name
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def _normalize_model_key(raw_label: str | None, model_id: str | None) -> str:
    """Normalizza l'ID modello nelle chiavi canoniche di plot_style.MODEL_ORDER."""
    text = f"{raw_label or ''} {model_id or ''}".lower()
    if "llama" in text:
        return "llama3.2-3b"
    if "qwen" in text:
        return "qwen3.5-4b"
    if "gemini" in text:
        return "gemini-3.5-flash-lite"
    return (model_id or raw_label or "unknown").lower()


def _resolve_source_key(r: dict, meta_tools: str, run_id: int | None = None) -> str:
    """Ricava il DataSource canonico ('pdf' | 'web' | 'json') dando priorità a tools/webSearch."""
    if meta_tools == "web" or r.get("webSearch") or run_id in (7, 8, 9):
        return "web"
    if meta_tools == "pdf" or run_id in (4, 5, 6):
        return "pdf"
    if meta_tools in ("json", "alltools"):
        return "json"

    ds = (r.get("dataSource") or "").strip().lower()
    if ds in ("pdf", "web", "json"):
        return ds
    return ds or "unknown"


def load_all_runs(folder: str | Path | None = None) -> pd.DataFrame:
    runs_path = Path(folder) if folder else RUNS_DIR
    json_files = sorted(runs_path.glob("*.json"))
    if not json_files:
        raise FileNotFoundError(f"No .json files found in: {runs_path}")

    rows = []
    for path in json_files:
        stem = path.stem
        m_id = re.match(r"^(?P<run_id>\d+)_(?P<rest>.+)$", stem)
        run_id = int(m_id.group("run_id")) if m_id else None
        clean_stem = m_id.group("rest") if m_id else stem

        meta = naming.parse_name(clean_stem)
        if not meta:
            continue

        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)

        for r in payload.get("runs", []):
            metrics = r.get("metrics") or {}
            disabled = r.get("disabledTools") or []
            no_math = any(t in disabled for t in ("sum", "avg", "mul", "div"))

            sup_raw = metrics.get("supervisedScore")
            sup_norm = (float(sup_raw) / 10.0) if sup_raw is not None else None
            judge_val = metrics.get("judgeScore")
            final_score = sup_norm if sup_norm is not None else judge_val

            model_key = _normalize_model_key(r.get("modelLabel"), r.get("modelId") or meta["model"])
            imp_key = f"imp{meta['imp']}"
            source_key = _resolve_source_key(r, meta["tools"], run_id)

            rows.append({
                "file": path.name,
                "runId": run_id,
                "set": meta["set"],               # standard | analytic | test
                "imp": imp_key,                   # imp1 | imp2 | imp3 | imp4
                "impNum": meta["imp"],
                "tools": meta["tools"],
                "model": model_key,               # llama3.2-3b | qwen3.5-4b | gemini-3.5-flash-lite
                "source": source_key,             # pdf | web | json
                "noMath": no_math,
                "queryId": r.get("queryId"),
                "status": r.get("status"),
                "judgeScore": judge_val,
                "supervisedScore": sup_raw,
                "supervisedNorm": sup_norm,
                "finalScore": final_score,
                "faithfulness": metrics.get("faithfulness"),
                "answerRelevancy": metrics.get("answerRelevancy"),
                "contextUtilization": metrics.get("contextUtilization"),
                "factualCorrectness": metrics.get("factualCorrectness"),
                "e2eLatencyMs": metrics.get("e2eLatencyMs"),
                "steps": metrics.get("steps"),
            })

    if not rows:
        raise ValueError(f"Found {len(json_files)} .json files in {runs_path}, but none matched naming.py")

    df = pd.DataFrame(rows)
    df["model"] = pd.Categorical(df["model"], categories=MODEL_ORDER, ordered=True)
    df["imp"] = pd.Categorical(df["imp"], categories=IMPROVEMENT_ORDER, ordered=True)
    return df