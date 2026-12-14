import re
import numpy as np
import pandas as pd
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

METADATA_COLS = {
    "file", "runId", "set", "imp", "impNum", "tools",
    "model", "source", "noMath", "queryId", "status", "supervisedNorm"
}

METRIC_LABELS = {
    "finalScore": "Overall Score (Supervised → Judge)",
    "judgeScore": "Judge Score",
    "judgePass": "Judge Pass Rate",
    "supervisedScore": "Supervised Score (0–10)",
    "executionAccuracy": "Execution Accuracy",
    "toolSelectionAccuracy": "Tool Selection Accuracy",
    "schemaValidity": "Schema Validity",
    "answerCompleteness": "Answer Completeness",
    "e2eLatencyMs": "End-to-End Latency (ms)",
    "steps": "Agent Reasoning Steps",
    "tokens": "Total Tokens",
}


def _format_metric_label(metric: str) -> str:
    if metric in METRIC_LABELS:
        return METRIC_LABELS[metric]
    # Converte camelCase in Title Case (es. "toolCallCount" -> "Tool Call Count")
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", metric).replace("_", " ").title()


def compute_kde_1d(vals: np.ndarray, y_grid: np.ndarray, bw: float) -> np.ndarray:
    """Compute a 1D Gaussian KDE in pure NumPy without external dependencies."""
    diffs = (y_grid[:, None] - vals[None, :]) / bw
    return np.exp(-0.5 * diffs ** 2).sum(axis=1)


def plot_raincloud_metric(sub: pd.DataFrame, metric: str):
    apply_thesis_style()

    valid = sub[sub[metric].notna()].copy()
    if valid.empty:
        return

    all_vals = valid[metric].to_numpy(dtype=float)
    v_min, v_max = float(np.min(all_vals)), float(np.max(all_vals))
    is_unit_scale = (v_min >= -1e-6) and (v_max <= 1.0 + 1e-6)

    if is_unit_scale:
        y_lo, y_hi = 0.0, 1.0
        bw = 0.08
    else:
        y_lo = min(0.0, v_min)
        y_hi = v_max * 1.05 if v_max > 0 else 1.0
        span = max(y_hi - y_lo, 1e-3)
        bw = span * 0.08

    y_range = max(y_hi - y_lo, 1e-3)
    zero_text_y = y_lo - 0.08 * y_range
    ylim_bottom = y_lo - 0.14 * y_range
    ylim_top = y_hi + 0.06 * y_range

    fig, axes = plt.subplots(1, len(MODEL_ORDER), figsize=(15, 5.2), sharey=True)
    rng = np.random.default_rng(42)
    fail_color = STATUS_PALETTE["failed"]

    for ax, model_key in zip(axes, MODEL_ORDER):
        m_df = valid[valid["model"] == model_key]
        for idx, imp_key in enumerate(IMPROVEMENT_ORDER):
            vals = m_df[m_df["imp"] == imp_key][metric].dropna().to_numpy(dtype=float)
            if len(vals) == 0:
                continue

            c_primary = IMPROVEMENT_PALETTES[imp_key]["primary"]
            c_secondary = IMPROVEMENT_PALETTES[imp_key]["secondary"]

            # 1. Half-KDE density curve to the right
            if len(vals) > 1 and np.std(vals) > 1e-6:
                y_grid = np.linspace(y_lo, y_hi, 200)
                dens = compute_kde_1d(vals, y_grid, bw=bw)
                if dens.max() > 0:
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

            # 3. Jittered raw points to the left (highlight 0 values on score/accuracy metrics)
            jitter = rng.uniform(-0.22, -0.07, size=len(vals))
            if is_unit_scale or metric == "supervisedScore":
                pt_colors = np.where(vals == 0, fail_color, c_primary)
            else:
                pt_colors = c_primary

            ax.scatter(
                np.full_like(vals, idx) + jitter, vals,
                c=pt_colors, s=30, alpha=0.9, edgecolors="white", linewidths=0.45, zorder=3
            )

            # Bottom summary annotation (0s count for score metrics, Mean for continuous metrics)
            if is_unit_scale or metric == "supervisedScore":
                n_zeros = int((vals == 0).sum())
                ax.text(
                    idx, zero_text_y, f"0s: {n_zeros}/{len(vals)}",
                    ha="center", va="top", fontsize=8.5,
                    color=fail_color if n_zeros > 0 else "#475569",
                    fontweight="bold" if n_zeros > 0 else "normal"
                )
            else:
                mean_val = float(np.mean(vals))
                fmt_mean = f"{mean_val:.0f}" if mean_val >= 100 else f"{mean_val:.2f}"
                ax.text(
                    idx, zero_text_y, f"Avg: {fmt_mean}",
                    ha="center", va="top", fontsize=8.5, color="#475569"
                )

        ax.set_title(MODEL_LABELS[model_key], pad=10)
        ax.set_xticks(range(len(IMPROVEMENT_ORDER)))
        ax.set_xticklabels([f"Imp {i}" for i in range(1, 5)])
        ax.set_ylim(ylim_bottom, ylim_top)
        ax.grid(axis="y")

    label = _format_metric_label(metric)
    axes[0].set_ylabel(label)
    fig.suptitle(
        f"{label} Evolution Across Improvements",
        fontsize=13.5, fontweight="bold", y=0.99
    )
    plt.tight_layout()

    out_path = OUT_DIR / f"raincloud_runs10_21_{metric}.png"
    plt.savefig(out_path, bbox_inches="tight")
    plt.close()
    print(f"Saved: {out_path}")


def plot_all_rainclouds_runs_10_21(df: pd.DataFrame):
    sub = df[df["runId"].between(10, 21) & (df["source"] == "json")].copy()
    if sub.empty:
        print("[SKIP] No data found for runs 10..21 on JSON data source.")
        return

    metric_cols = [
        col for col in sub.columns
        if col not in METADATA_COLS and pd.api.types.is_numeric_dtype(sub[col]) and sub[col].notna().any()
    ]

    for metric in metric_cols:
        plot_raincloud_metric(sub, metric)


if __name__ == "__main__":
    df = load_all_runs()
    plot_all_rainclouds_runs_10_21(df)