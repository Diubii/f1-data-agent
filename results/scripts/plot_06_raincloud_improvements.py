import numpy as np
import matplotlib.pyplot as plt
from plot_style import (
    apply_thesis_style,
    MODEL_ORDER,
    MODEL_LABELS,
    IMPROVEMENT_ORDER,
    IMPROVEMENT_PALETTES,
    STATUS_PALETTE,
)
from load_runs import load_all_runs, ensure_out_dir

OUT_DIR = ensure_out_dir("06_raincloud_improvements")


def compute_kde_1d(vals: np.ndarray, y_grid: np.ndarray, bw: float = 0.08) -> np.ndarray:
    """Compute a 1D Gaussian KDE in pure NumPy without external dependencies."""
    diffs = (y_grid[:, None] - vals[None, :]) / bw
    return np.exp(-0.5 * diffs ** 2).sum(axis=1)


def plot_raincloud_runs_10_21(df, metric: str = "finalScore"):
    apply_thesis_style()

    sub = df[
        df["runId"].between(10, 21)
        & (df["source"] == "json")
        & (df[metric].notna())
    ].copy()

    if sub.empty:
        print(f"[SKIP] No data found for runs 10..21 and metric='{metric}'")
        return

    fig, axes = plt.subplots(1, len(MODEL_ORDER), figsize=(15, 5.2), sharey=True)
    rng = np.random.default_rng(42)
    fail_color = STATUS_PALETTE["failed"]

    for ax, model_key in zip(axes, MODEL_ORDER):
        m_df = sub[sub["model"] == model_key]
        for idx, imp_key in enumerate(IMPROVEMENT_ORDER):
            vals = m_df[m_df["imp"] == imp_key][metric].dropna().to_numpy()
            if len(vals) == 0:
                continue

            c_primary = IMPROVEMENT_PALETTES[imp_key]["primary"]
            c_secondary = IMPROVEMENT_PALETTES[imp_key]["secondary"]

            # 1. Half-KDE density curve to the right
            if len(vals) > 1 and np.std(vals) > 1e-6:
                y_grid = np.linspace(0, 1, 200)
                dens = compute_kde_1d(vals, y_grid, bw=0.08)
                dens = dens / dens.max() * 0.34
                ax.fill_betweenx(y_grid, idx + 0.04, idx + 0.04 + dens, color=c_secondary, alpha=0.75)
                ax.plot(idx + 0.04 + dens, y_grid, color=c_primary, lw=1.4)

            # 2. Slim boxplot in the center
            ax.boxplot(
                vals, positions=[idx], widths=0.08, vert=True,
                showfliers=False, patch_artist=True,
                boxprops=dict(facecolor="white", edgecolor="#334155", lw=1.1),
                medianprops=dict(color="#0F172A", lw=1.8),
                whiskerprops=dict(color="#334155", lw=1.0),
                capprops=dict(color="#334155", lw=1.0),
            )

            # 3. Jittered raw points to the left (red if score == 0)
            jitter = rng.uniform(-0.22, -0.07, size=len(vals))
            pt_colors = np.where(vals == 0, fail_color, c_primary)
            ax.scatter(
                np.full_like(vals, idx) + jitter, vals,
                c=pt_colors, s=30, alpha=0.9, edgecolors="white", linewidths=0.45, zorder=3
            )

            # Zero-score count at the bottom
            n_zeros = int((vals == 0).sum())
            ax.text(
                idx, -0.09, f"0s: {n_zeros}/{len(vals)}",
                ha="center", va="top", fontsize=8.5,
                color=fail_color if n_zeros > 0 else "#475569",
                fontweight="bold" if n_zeros > 0 else "normal"
            )

        ax.set_title(MODEL_LABELS[model_key], pad=10)
        ax.set_xticks(range(len(IMPROVEMENT_ORDER)))
        ax.set_xticklabels([f"Imp {i}" for i in range(1, 5)])
        ax.set_ylim(-0.14, 1.06)
        ax.grid(axis="y")

    axes[0].set_ylabel("Score")
    fig.suptitle(
        "Reliability Evolution Across Improvements",
        fontsize=13.5, fontweight="bold", y=0.99
    )
    plt.tight_layout()

    out_path = OUT_DIR / f"raincloud_runs10_21_{metric}.png"
    plt.savefig(out_path, bbox_inches="tight")
    plt.close()
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    df = load_all_runs()
    plot_raincloud_runs_10_21(df, metric="finalScore")