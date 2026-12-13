import re
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from plot_style import (
    apply_thesis_style,
    MODEL_ORDER,
    MODEL_LABELS,
    IMPROVEMENT_PALETTES,
    STATUS_PALETTE,
)
from load_runs import load_all_runs, ensure_out_dir

OUT_DIR = ensure_out_dir("08_dumbbell_recovery")


def _natural_sort_key(qid: str):
    """Ordina naturalmente 'q01', 'q02', ..., 'q10' e 'q01-eff', 'q02-effdeep', ..."""
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", str(qid))]


def plot_dumbbell_recovery(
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

    query_order = sorted(sub["queryId"].unique(), key=_natural_sort_key)

    fig_height = max(4.6, len(query_order) * 0.44)
    fig, axes = plt.subplots(1, len(MODEL_ORDER), figsize=(15, fig_height), sharey=True)

    c_imp1 = IMPROVEMENT_PALETTES["imp1"]["primary"]
    c_imp4 = IMPROVEMENT_PALETTES["imp4"]["primary"]
    c_gain = STATUS_PALETTE["passed"]
    c_drop = STATUS_PALETTE["failed"]
    c_same = "#94A3B8"

    for ax, model_key in zip(axes, MODEL_ORDER):
        m_df = sub[sub["model"] == model_key]
        piv = m_df.pivot_table(index="queryId", columns="imp", values=metric, observed=False)
        piv = piv.reindex(query_order)

        for y_idx, qid in enumerate(query_order):
            v1 = piv.loc[qid, "imp1"] if "imp1" in piv.columns else np.nan
            v4 = piv.loc[qid, "imp4"] if "imp4" in piv.columns else np.nan

            if np.isnan(v1) or np.isnan(v4):
                continue

            delta = v4 - v1
            if delta > 1e-6:
                seg_color = c_gain
            elif delta < -1e-6:
                seg_color = c_drop
            else:
                seg_color = c_same

            ax.plot([v1, v4], [y_idx, y_idx], color=seg_color, lw=2.2, alpha=0.85, zorder=2)

        y_pos = np.arange(len(query_order))
        if "imp1" in piv.columns:
            ax.scatter(
                piv["imp1"], y_pos,
                color=c_imp1, edgecolor="#1E3A8A", linewidth=0.8, s=58, zorder=3, label="Imp 1"
            )
        if "imp4" in piv.columns:
            ax.scatter(
                piv["imp4"], y_pos,
                color=c_imp4, edgecolor="white", linewidth=0.7, s=64, zorder=4, label="Imp 4"
            )

        ax.set_title(MODEL_LABELS[model_key], pad=10)
        ax.set_xlim(-0.06, 1.06)
        ax.set_xticks([0.0, 0.25, 0.5, 0.75, 1.0])
        ax.set_xlabel("Score")
        ax.grid(axis="x")

    axes[0].set_yticks(np.arange(len(query_order)))
    axes[0].set_yticklabels(query_order)
    axes[0].set_ylabel("Query ID")
    axes[0].invert_yaxis()  # Mette q01 in alto e q10 in basso

    legend_handles = [
        Line2D([0], [0], marker="o", color="w", label="Imp 1", markerfacecolor=c_imp1, markeredgecolor="#1E3A8A", markersize=8),
        Line2D([0], [0], marker="o", color="w", label="Imp 4", markerfacecolor=c_imp4, markeredgecolor="white", markersize=8.5),
        Line2D([0], [0], color=c_gain, lw=2.2, label="Improved"),
        Line2D([0], [0], color=c_same, lw=2.2, label="Unchanged"),
        Line2D([0], [0], color=c_drop, lw=2.2, label="Degraded"),
    ]
    fig.legend(
        handles=legend_handles, loc="upper center", bbox_to_anchor=(0.5, 0.94),
        ncol=5, frameon=True
    )

    fig.suptitle(title, fontsize=13.5, fontweight="bold", y=1.01)
    plt.tight_layout(rect=[0, 0, 1, 0.90])

    out_path = OUT_DIR / filename
    plt.savefig(out_path, bbox_inches="tight")
    plt.close()
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    df = load_all_runs()

    # 1. Standard Queries: Imp 1 (Runs 10-12) vs Imp 4 (Runs 19-21)
    plot_dumbbell_recovery(
        df,
        run_ids={10, 11, 12, 19, 20, 21},
        title="Per-Query Score Recovery: Imp 1 vs Imp 4 (Standard Queries)",
        filename="dumbbell_standard_imp1_vs_imp4.png",
    )

    # 2. Analytic Queries: Imp 1 (Runs 22-24) vs Imp 4 (Runs 28-30)
    plot_dumbbell_recovery(
        df,
        run_ids={22, 23, 24, 28, 29, 30},
        title="Per-Query Score Recovery: Imp 1 vs Imp 4 (Analytic Queries)",
        filename="dumbbell_analytic_imp1_vs_imp4.png",
    )