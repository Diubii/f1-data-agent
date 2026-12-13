import numpy as np
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from plot_style import (
    apply_thesis_style,
    MODEL_ORDER,
    MODEL_LABELS,
    SOURCE_ORDER,
    SOURCE_PALETTES,
    STATUS_PALETTE,
)
from load_runs import load_all_runs, ensure_out_dir

OUT_DIR = ensure_out_dir("07_heatmap_datasource")

# Comparable runs at Imp-4 on queries.json:
# Runs 4-6 (PDF), Runs 7-9 (WEB), Runs 19-21 (JSON)
TARGET_RUN_IDS = {4, 5, 6, 7, 8, 9, 19, 20, 21}

CLEAN_SOURCE_LABELS = {
    "pdf": "PDF",
    "web": "WEB",
    "json": "JSON",
}


def plot_datasource_heatmap(df, metric: str = "finalScore"):
    apply_thesis_style()

    sub = df[
        df["runId"].isin(TARGET_RUN_IDS)
        & (df[metric].notna())
    ].copy()

    if sub.empty:
        print(f"[SKIP] No data found for runs {sorted(TARGET_RUN_IDS)} and metric='{metric}'")
        return

    n_rows = len(MODEL_ORDER)
    n_cols = len(SOURCE_ORDER)
    mean_mat = np.full((n_rows, n_cols), np.nan)
    cell_texts = [["" for _ in range(n_cols)] for _ in range(n_rows)]

    for i, model_key in enumerate(MODEL_ORDER):
        for j, src_key in enumerate(SOURCE_ORDER):
            cell_df = sub[(sub["model"] == model_key) & (sub["source"] == src_key)]
            vals = cell_df[metric].dropna().to_numpy()

            if len(vals) == 0:
                cell_texts[i][j] = "N/A"
                continue

            mean_v = float(np.mean(vals))
            med_v = float(np.median(vals))
            iqr_v = float(np.percentile(vals, 75) - np.percentile(vals, 25))
            zeros = int((vals == 0).sum())

            mean_mat[i, j] = mean_v
            cell_texts[i][j] = (
                f"Mean: {mean_v:.2f}\n"
                f"Med: {med_v:.2f} | IQR: {iqr_v:.2f}\n"
                f"0s: {zeros}/{len(vals)}"
            )

    cmap = LinearSegmentedColormap.from_list(
        "thesis_score_seq",
        ["#FEE2E2", STATUS_PALETTE["partial"], SOURCE_PALETTES["json_imp1"]["primary"], SOURCE_PALETTES["json"]["primary"]]
    )
    cmap.set_bad(color="#E2E8F0")

    fig, ax = plt.subplots(figsize=(8.6, 4.8))
    im = ax.imshow(mean_mat, cmap=cmap, vmin=0.0, vmax=1.0, aspect="auto")

    # White grid between cells
    ax.set_xticks(np.arange(n_cols + 1) - 0.5, minor=True)
    ax.set_yticks(np.arange(n_rows + 1) - 0.5, minor=True)
    ax.grid(which="minor", color="white", linestyle="-", linewidth=2.5)
    ax.tick_params(which="minor", bottom=False, left=False)

    # Adaptive contrast cell text
    for i in range(n_rows):
        for j in range(n_cols):
            val = mean_mat[i, j]
            if np.isnan(val):
                txt_color = "#334155"
            else:
                r, g, b, _ = cmap(val)
                luminance = 0.299 * r + 0.587 * g + 0.114 * b
                txt_color = "#0F172A" if luminance > 0.50 else "white"
            ax.text(
                j, i, cell_texts[i][j],
                ha="center", va="center",
                color=txt_color, fontsize=9.5, fontweight="medium", linespacing=1.35
            )

    ax.set_xticks(range(n_cols))
    ax.set_xticklabels([CLEAN_SOURCE_LABELS[s] for s in SOURCE_ORDER], fontweight="bold")
    ax.set_yticks(range(n_rows))
    ax.set_yticklabels([MODEL_LABELS[m] for m in MODEL_ORDER], fontweight="bold")
    ax.set_xlabel("Data Source", labelpad=8)

    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label("Mean Score")

    ax.set_title("Reliability & Dispersion by Data Source", pad=12)
    ax.spines[:].set_visible(False)

    plt.tight_layout()
    out_path = OUT_DIR / f"heatmap_datasource_{metric}.png"
    plt.savefig(out_path, bbox_inches="tight")
    plt.close()
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    df = load_all_runs()
    plot_datasource_heatmap(df, metric="finalScore")