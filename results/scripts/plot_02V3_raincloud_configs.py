import re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from plot_style import (
    apply_thesis_style,
    MODEL_ORDER,
    MODEL_LABELS,
    SOURCE_PALETTES,
    STATUS_PALETTE,
)
from load_runs import load_all_runs, ensure_out_dir

LINEAR_DIR = ensure_out_dir("02_configs_metrics_comparison/raincloud_configs/linear")
LOG_DIR = ensure_out_dir("02_configs_metrics_comparison/raincloud_configs/log")

# Runs: 4-6 (PDF Imp4), 7-9 (WEB Imp4), 10-12 (JSON Imp1), 19-21 (JSON Imp4)
TARGET_RUN_IDS = {4, 5, 6, 7, 8, 9, 10, 11, 12, 19, 20, 21}

CONFIG_ORDER = ["pdf", "web", "json_imp1", "json_imp4"]

CONFIG_XTICK_LABELS = {
    "pdf": "PDF\n(Imp 4)",
    "web": "WEB\n(Imp 4)",
    "json_imp1": "JSON\n(Imp 1)",
    "json_imp4": "JSON\n(Imp 4)",
}

CONFIG_PALETTES = {
    "pdf": SOURCE_PALETTES["pdf"],
    "web": SOURCE_PALETTES["web"],
    "json_imp1": SOURCE_PALETTES["json_imp1"],
    "json_imp4": SOURCE_PALETTES["json"],
}

METADATA_COLS = {
    "file", "runId", "set", "imp", "impNum", "tools",
    "model", "source", "noMath", "queryId", "status", "supervisedNorm", "configKey"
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
    "e2eLatencyMs": "End-to-End Latency (s)",
    "latencyMs": "Latency (s)",
    "steps": "Agent Reasoning Steps",
    "toolCalls": "Tool Calls",
    "tokens": "Total Tokens",
    "totalTokens": "Total Tokens",
    "inputTokens": "Input Tokens",
    "outputTokens": "Output Tokens",
}


def _format_metric_label(metric: str) -> str:
    if metric in METRIC_LABELS:
        return METRIC_LABELS[metric]
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", metric).replace("_", " ").title()


def _compact_num(val: float, is_ms: bool = False) -> str:
    if is_ms:
        return f"{val:.1f}s" if val < 100 else f"{val:.0f}s"
    if abs(val) >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if abs(val) >= 10_000:
        return f"{val / 1_000:.1f}k"
    if abs(val) >= 1_000:
        return f"{val / 1_000:.2f}k"
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val))}"
    return f"{val:.2f}"


def _resolve_config_key(row: pd.Series) -> str | None:
    rid = row["runId"]
    if rid in (4, 5, 6):
        return "pdf"
    if rid in (7, 8, 9):
        return "web"
    if rid in (10, 11, 12):
        return "json_imp1"
    if rid in (19, 20, 21):
        return "json_imp4"
    return None


def compute_kde_1d(vals: np.ndarray, y_grid: np.ndarray, bw: float) -> np.ndarray:
    """Compute a 1D Gaussian KDE in pure NumPy without external dependencies."""
    diffs = (y_grid[:, None] - vals[None, :]) / bw
    return np.exp(-0.5 * diffs ** 2).sum(axis=1)


def _render_raincloud(valid: pd.DataFrame, metric: str, is_ms: bool, use_log: bool, out_base):
    apply_thesis_style()

    all_vals = valid[metric].to_numpy(dtype=float)
    v_min, v_max = float(np.min(all_vals)), float(np.max(all_vals))
    is_unit_scale = (v_min >= -1e-6) and (v_max <= 1.0 + 1e-6) and (not is_ms)

    pos_vals = all_vals[all_vals > 0]
    min_pos = float(np.min(pos_vals)) if len(pos_vals) > 0 else 1e-3

    if use_log:
        log_min = np.log10(min_pos)
        log_max = np.log10(max(v_max, min_pos * 1.1))
        log_span = max(log_max - log_min, 0.25)
        y_lo = 10.0 ** (log_min - 0.08 * log_span)
        y_hi = 10.0 ** (log_max + 0.08 * log_span)
        annot_y = 10.0 ** (log_min - 0.16 * log_span)
        ylim_bottom = 10.0 ** (log_min - 0.28 * log_span)
        ylim_top = 10.0 ** (log_max + 0.12 * log_span)
        bw_log = log_span * 0.10
    elif is_unit_scale:
        y_lo, y_hi = 0.0, 1.0
        bw = 0.08
        y_range = 1.0
        annot_y = -0.08
        ylim_bottom = -0.15
        ylim_top = 1.07
    else:
        y_lo = min(0.0, v_min)
        y_hi = v_max * 1.05 if v_max > 0 else 1.0
        y_range = max(y_hi - y_lo, 1e-3)
        bw = y_range * 0.08
        annot_y = y_lo - 0.08 * y_range
        ylim_bottom = y_lo - 0.15 * y_range
        ylim_top = y_hi + 0.07 * y_range

    fig, axes = plt.subplots(1, len(MODEL_ORDER), figsize=(15.5, 5.4), sharey=True)
    rng = np.random.default_rng(42)
    fail_color = STATUS_PALETTE["failed"]

    for ax, model_key in zip(axes, MODEL_ORDER):
        m_df = valid[valid["model"] == model_key]

        if use_log:
            ax.set_yscale("log")
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _compact_num(v, is_ms=is_ms)))
        elif not is_unit_scale:
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _compact_num(v, is_ms=is_ms)))

        for idx, cfg_key in enumerate(CONFIG_ORDER):
            raw_vals = m_df[m_df["configKey"] == cfg_key][metric].dropna().to_numpy(dtype=float)
            vals = raw_vals[raw_vals > 0] if use_log else raw_vals
            if len(vals) == 0:
                continue

            c_primary = CONFIG_PALETTES[cfg_key]["primary"]
            c_secondary = CONFIG_PALETTES[cfg_key]["secondary"]

            # 1. Half-KDE density curve to the right (computed in log10 space when use_log=True)
            if use_log:
                log_vals = np.log10(vals)
                if len(log_vals) > 1 and np.std(log_vals) > 1e-6:
                    log_grid = np.linspace(np.log10(y_lo), np.log10(y_hi), 220)
                    dens = compute_kde_1d(log_vals, log_grid, bw=bw_log)
                    if dens.max() > 0:
                        dens = dens / dens.max() * 0.34
                        y_grid = 10.0 ** log_grid
                        ax.fill_betweenx(y_grid, idx + 0.04, idx + 0.04 + dens, color=c_secondary, alpha=0.75)
                        ax.plot(idx + 0.04 + dens, y_grid, color=c_primary, lw=1.4)
            else:
                if len(vals) > 1 and np.std(vals) > 1e-6:
                    y_grid = np.linspace(y_lo, y_hi, 220)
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
            if (not use_log) and (is_unit_scale or metric == "supervisedScore"):
                pt_colors = np.where(vals == 0, fail_color, c_primary)
            else:
                pt_colors = c_primary

            ax.scatter(
                np.full_like(vals, idx) + jitter, vals,
                c=pt_colors, s=30, alpha=0.9, edgecolors="white", linewidths=0.45, zorder=3
            )

            # Bottom summary annotation (0s count for score metrics, Median for continuous metrics)
            if (not use_log) and (is_unit_scale or metric == "supervisedScore"):
                n_zeros = int((vals == 0).sum())
                ax.text(
                    idx, annot_y, f"0s: {n_zeros}/{len(vals)}",
                    ha="center", va="top", fontsize=8.3,
                    color=fail_color if n_zeros > 0 else "#475569",
                    fontweight="bold" if n_zeros > 0 else "normal"
                )
            else:
                med_val = float(np.median(vals))
                ax.text(
                    idx, annot_y, f"Med: {_compact_num(med_val, is_ms=is_ms)}",
                    ha="center", va="top", fontsize=8.1, color="#475569"
                )

        ax.set_title(MODEL_LABELS[model_key], pad=10)
        ax.set_xticks(range(len(CONFIG_ORDER)))
        ax.set_xticklabels([CONFIG_XTICK_LABELS[k] for k in CONFIG_ORDER], fontsize=8.8)
        ax.set_ylim(ylim_bottom, ylim_top)
        ax.grid(axis="y", which="major")

    label = _format_metric_label(metric)
    scale_tag = " [Log Scale]" if use_log else " [Linear Scale]"
    axes[0].set_ylabel(f"{label}{scale_tag}")
    fig.suptitle(
        f"{label} Distribution Across Data Sources & Improvements{scale_tag}",
        fontsize=13.5, fontweight="bold", y=0.99
    )
    plt.tight_layout()

    plt.savefig(f"{out_base}.png", bbox_inches="tight")
    plt.savefig(f"{out_base}.pdf", bbox_inches="tight")
    plt.close()
    print(f"Saved: {out_base.parent.name}/{out_base.name}.{{png,pdf}}")


def plot_raincloud_configs_metric(sub: pd.DataFrame, metric: str):
    valid = sub[sub[metric].notna()].copy()
    if valid.empty:
        return

    is_ms = metric.lower().endswith("ms")
    if is_ms:
        valid[metric] = valid[metric].astype(float) / 1000.0

    # 1. Always generate Linear Scale version
    _render_raincloud(
        valid, metric, is_ms=is_ms, use_log=False,
        out_base=LINEAR_DIR / f"raincloud_{metric}",
    )

    # 2. Also generate Log Scale version when positive values span >= 4x
    all_vals = valid[metric].to_numpy(dtype=float)
    pos_vals = all_vals[all_vals > 0]
    min_pos = float(np.min(pos_vals)) if len(pos_vals) > 0 else 0.0
    v_max = float(np.max(all_vals))
    is_unit_scale = (float(np.min(all_vals)) >= -1e-6) and (v_max <= 1.0 + 1e-6) and (not is_ms)

    if (not is_unit_scale) and (min_pos > 0) and (v_max / min_pos >= 4.0):
        _render_raincloud(
            valid, metric, is_ms=is_ms, use_log=True,
            out_base=LOG_DIR / f"raincloud_{metric}_log",
        )


def main():
    df = load_all_runs()
    sub = df[df["runId"].isin(TARGET_RUN_IDS)].copy()

    if sub.empty:
        print(f"[SKIP] No data found for runs {sorted(TARGET_RUN_IDS)}")
        return

    sub["configKey"] = sub.apply(_resolve_config_key, axis=1)
    sub = sub[sub["configKey"].notna()].copy()

    metric_cols = [
        col for col in sub.columns
        if col not in METADATA_COLS and pd.api.types.is_numeric_dtype(sub[col]) and sub[col].notna().any()
    ]

    print(f"Generating Raincloud config charts (Linear & Log):\n - {LINEAR_DIR}\n - {LOG_DIR}\n")
    for metric in metric_cols:
        plot_raincloud_configs_metric(sub, metric)


if __name__ == "__main__":
    main()