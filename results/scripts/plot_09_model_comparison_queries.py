import re
import numpy as np
import matplotlib.pyplot as plt
from plot_style import (
    apply_thesis_style,
    MODEL_ORDER,
    MODEL_LABELS,
    MODEL_PALETTES,
)
from load_runs import load_all_runs, ensure_out_dir

OUT_DIR = ensure_out_dir("09_model_comparison_queries")


def _natural_sort_key(qid: str):
    """Ordina naturalmente 'q01', 'q02', ..., 'q10' e 'q01-eff', 'q02-effdeep', ..."""
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", str(qid))]


def plot_model_comparison_per_query(
    df,
    run_ids: set[int],
    title: str,
    filename: str,
    metric: str = "finalScore",
):
    apply_thesis_style()

    sub = df[df["runId"].isin(run_ids) & df[metric].notna()].copy()
    if sub.empty:
        print(f"[SKIP] No data found for runs {sorted(run_ids)} and metric='{metric}'")
        return

    queries = sorted(sub["queryId"].unique(), key=_natural_sort_key)
    piv = sub.pivot_table(index="queryId", columns="model", values=metric, observed=False)
    piv = piv.reindex(index=queries, columns=MODEL_ORDER)

    y_pos = np.arange(len(queries))

    fig_height = max(4.8, len(queries) * 0.46)
    fig, ax = plt.subplots(figsize=(9.6, fig_height))

    # 1. Range bar (min -> max across the 3 models)
    for idx, qid in enumerate(queries):
        row_vals = piv.loc[qid].dropna().to_numpy()
        if len(row_vals) >= 2:
            ax.plot(
                [row_vals.min(), row_vals.max()],
                [idx, idx],
                color="#CBD5E1",
                lw=3.0,
                solid_capstyle="round",
                zorder=1,
            )

    # 2. Distinct markers per model
    markers = {
        "llama3.2-3b": "o",
        "qwen3.5-4b": "s",
        "gemini-3.5-flash-lite": "D",
    }
    offsets = {
        "llama3.2-3b": -0.09,
        "qwen3.5-4b": 0.0,
        "gemini-3.5-flash-lite": 0.09,
    }

    for model_key in MODEL_ORDER:
        vals = piv[model_key].to_numpy()
        y_shifted = y_pos + offsets[model_key]
        ax.scatter(
            vals,
            y_shifted,
            label=MODEL_LABELS[model_key],
            color=MODEL_PALETTES[model_key]["primary"],
            marker=markers[model_key],
            s=64,
            edgecolors="white",
            linewidths=0.75,
            zorder=3,
        )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(queries)
    ax.set_ylabel("Query ID")
    ax.invert_yaxis()  # Mette q01 in alto e q10 in basso
    ax.set_xlim(-0.06, 1.06)
    ax.set_xticks([0.0, 0.25, 0.5, 0.75, 1.0])
    ax.set_xlabel("Score")
    ax.grid(axis="x")
    ax.grid(axis="y", alpha=0.35)

    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 1.11),
        ncol=len(MODEL_ORDER),
        frameon=True,
    )
    ax.set_title(title, pad=36)

    plt.tight_layout()
    out_path = OUT_DIR / filename
    plt.savefig(out_path, bbox_inches="tight")
    plt.close()
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    df = load_all_runs()

    # 1. Standard Queries at Imp 4 (Runs 19-21)
    plot_model_comparison_per_query(
        df,
        run_ids={19, 20, 21},
        title="Model Comparison per Query — Standard Queries (Imp 4)",
        filename="model_comparison_standard_imp4.png",
    )

    # 2. Analytic Queries at Imp 4 (Runs 28-30)
    plot_model_comparison_per_query(
        df,
        run_ids={28, 29, 30},
        title="Model Comparison per Query — Analytic Queries (Imp 4)",
        filename="model_comparison_analytic_imp4.png",
    )