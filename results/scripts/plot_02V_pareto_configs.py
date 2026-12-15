import re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from plot_style import (
    apply_thesis_style,
    MODEL_ORDER,
    MODEL_LABELS,
    MODEL_PALETTES,
    SOURCE_ORDER,
)
from load_runs import load_all_runs, ensure_out_dir

OUT_DIR = ensure_out_dir("02_configs_metrics_comparison/pareto_tradeoff")

# Runs 4-6 (PDF), Runs 7-9 (WEB), Runs 19-21 (JSON)
TARGET_RUN_IDS = {4, 5, 6, 7, 8, 9, 19, 20, 21}

CLEAN_SOURCE_LABELS = {
    "pdf": "PDF",
    "web": "WEB",
    "json": "JSON",
}

EXCLUDED_COLS = {
    "file", "runId", "set", "imp", "impNum", "tools",
    "model", "source", "noMath", "queryId", "status",
    "finalScore", "supervisedNorm", "supervisedScore", "judgeScore", "judgePass"
}

METRIC_LABELS = {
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

LOWER_IS_BETTER_KEYWORDS = ("latency", "time", "duration", "step", "token", "cost", "error")

MODEL_MARKERS = {
    "llama3.2-3b": "o",
    "qwen3.5-4b": "s",
    "gemini-3.5-flash-lite": "D",
}


def _format_metric_label(metric: str) -> str:
    if metric in METRIC_LABELS:
        return METRIC_LABELS[metric]
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", metric).replace("_", " ").title()


def _is_lower_better(metric: str) -> bool:
    m_low = metric.lower()
    return any(kw in m_low for kw in LOWER_IS_BETTER_KEYWORDS)


def _compact_num(val: float, is_ms: bool = False) -> str:
    if is_ms:
        return f"{val:.1f}s"
    if abs(val) >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if abs(val) >= 1_000:
        return f"{val / 1_000:.1f}k"
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val))}"
    return f"{val:.2f}"


def _get_optimal_threshold_x(metric: str, x_lo: float, x_hi: float, lower_better: bool) -> tuple[float, float]:
    m_low = metric.lower()
    if "latency" in m_low or "time" in m_low:
        return (x_lo, min(15.0, x_hi))
    if "inputtoken" in m_low:
        return (x_lo, min(15_000.0, x_hi))
    if "outputtoken" in m_low:
        return (x_lo, min(1_200.0, x_hi))
    if "token" in m_low:
        return (x_lo, min(20_000.0, x_hi))
    if "step" in m_low or "toolcall" in m_low:
        return (x_lo, min(6.0, x_hi))
    x_mid = 0.5 * (x_lo + x_hi)
    return (x_lo, x_mid) if lower_better else (x_mid, x_hi)


def plot_pareto_configs_metric(sub: pd.DataFrame, metric: str):
    apply_thesis_style()

    valid = sub[sub[metric].notna() & sub["finalScore"].notna()].copy()
    if valid.empty:
        return

    is_ms = metric.lower().endswith("ms")
    if is_ms:
        valid[metric] = valid[metric].astype(float) / 1000.0

    lower_better = _is_lower_better(metric)
    fig, axes = plt.subplots(1, len(SOURCE_ORDER), figsize=(15.8, 5.2), sharey=True)

    for ax, src_key in zip(axes, SOURCE_ORDER):
        s_df = valid[valid["source"] == src_key]
        if s_df.empty:
            ax.set_title(CLEAN_SOURCE_LABELS[src_key], pad=10)
            continue

        # Compute Mean & SD per model so axis bounds always contain the error bars cleanly
        stats = []
        for model_key in MODEL_ORDER:
            m_df = s_df[s_df["model"] == model_key]
            if m_df.empty:
                continue
            xs = m_df[metric].to_numpy(dtype=float)
            ys = m_df["finalScore"].to_numpy(dtype=float)

            mean_x = float(np.mean(xs))
            sd_x = float(np.std(xs, ddof=1)) if len(xs) > 1 else 0.0
            mean_y = float(np.mean(ys))
            sd_y = float(np.std(ys, ddof=1)) if len(ys) > 1 else 0.0

            is_unit_metric = (xs.min() >= -1e-6) and (xs.max() <= 1.0 + 1e-6)
            x_low = max(0.0, mean_x - sd_x) if xs.min() >= 0 else (mean_x - sd_x)
            x_high = min(1.0, mean_x + sd_x) if is_unit_metric else (mean_x + sd_x)

            y_low = max(0.0, mean_y - sd_y)
            y_high = min(1.0, mean_y + sd_y)

            stats.append({
                "model": model_key,
                "mean_x": mean_x,
                "x_low": x_low,
                "x_high": x_high,
                "mean_y": mean_y,
                "y_low": y_low,
                "y_high": y_high,
            })

        all_x_low = [st["x_low"] for st in stats]
        all_x_high = [st["x_high"] for st in stats]
        min_x = min(all_x_low)
        max_x = max(all_x_high)
        is_unit_x = (min_x >= -1e-6) and (max_x <= 1.0 + 1e-6)

        # Use log scale when values span >= 8x (e.g. latency 1.6s..171s or tokens 1.9k..681k)
        pos_x_lows = [v for v in all_x_low if v > 0]
        min_pos_x = min(pos_x_lows) if pos_x_lows else min(st["mean_x"] for st in stats if st["mean_x"] > 0)
        use_log = (not is_unit_x) and (min_pos_x > 0) and (max_x / max(min_pos_x, 1e-6) >= 8.0)

        if is_unit_x:
            x_lo, x_hi = -0.06, 1.06
        elif use_log:
            ax.set_xscale("log")
            x_lo = min_pos_x * 0.65
            x_hi = max_x * 1.45
            ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: _compact_num(v, is_ms=is_ms)))
        else:
            span = max(max_x - min_x, 1e-3)
            x_lo = max(0.0, min_x - 0.15 * span) if min_x >= 0 else (min_x - 0.15 * span)
            x_hi = max_x + 0.22 * span

        # Optimal Zone shading with realistic domain thresholds
        opt_x0, opt_x1 = _get_optimal_threshold_x(metric, x_lo, x_hi, lower_better)
        if opt_x1 > opt_x0:
            ax.axvspan(opt_x0, opt_x1, ymin=0.70 / 1.16, ymax=1.0, color="#DCFCE7", alpha=0.45, zorder=0)
            if src_key == SOURCE_ORDER[0]:
                label_x = np.sqrt(opt_x0 * opt_x1) if use_log else (opt_x0 + 0.05 * (opt_x1 - opt_x0))
                ax.text(
                    label_x, 1.05, "Optimal Zone",
                    color="#15803D", fontsize=8.5, fontweight="bold", va="top",
                    ha="center" if use_log else "left", zorder=2
                )

        ax.axhline(0.70, color="#94A3B8", linestyle=":", linewidth=1.2, zorder=1)

        # Sort by mean_y so vertical label offsets alternate cleanly when points are close
        stats_sorted = sorted(stats, key=lambda d: d["mean_y"])
        for rank, st in enumerate(stats_sorted):
            model_key = st["model"]
            color = MODEL_PALETTES[model_key]["primary"]
            marker = MODEL_MARKERS[model_key]

            mean_x, mean_y = st["mean_x"], st["mean_y"]
            eff_x_low = max(st["x_low"], x_lo * 1.05) if use_log else st["x_low"]
            xerr_lo = max(0.0, mean_x - eff_x_low)
            xerr_hi = max(0.0, st["x_high"] - mean_x)
            yerr_lo = max(0.0, mean_y - st["y_low"])
            yerr_hi = max(0.0, st["y_high"] - mean_y)

            ax.errorbar(
                mean_x, mean_y,
                xerr=[[xerr_lo], [xerr_hi]],
                yerr=[[yerr_lo], [yerr_hi]],
                fmt=marker, color=color, markersize=9.5,
                markeredgecolor="white", markeredgewidth=1.3,
                elinewidth=1.8, capsize=4,
                label=MODEL_LABELS[model_key],
                zorder=4,
            )

            # Alternate label placement above/below to prevent collisions
            y_offset = -14 if (rank == 0 and len(stats_sorted) > 1 and (stats_sorted[1]["mean_y"] - mean_y) < 0.18) else 7
            x_offset = -6 if (mean_x > (np.sqrt(x_lo * x_hi) if use_log else 0.72 * x_hi)) else 6
            ha_align = "right" if x_offset < 0 else "left"

            val_txt = f"({_compact_num(mean_x, is_ms=is_ms)}, {mean_y:.2f})"
            ax.annotate(
                val_txt,
                xy=(mean_x, mean_y),
                xytext=(x_offset, y_offset),
                textcoords="offset points",
                fontsize=8,
                fontweight="bold",
                color=color,
                ha=ha_align,
                zorder=5,
            )

        ax.set_title(CLEAN_SOURCE_LABELS[src_key], pad=10)
        ax.set_xlim(x_lo, x_hi)
        ax.set_ylim(-0.08, 1.12)
        ax.set_yticks([0.0, 0.25, 0.5, 0.75, 1.0])
        ax.grid(True, which="major", zorder=0)

    metric_label = _format_metric_label(metric)
    direction_hint = "Lower is faster/cheaper" if lower_better else "Higher is better"
    fig.supxlabel(f"{metric_label}  [{direction_hint}] — Mean & SD", fontsize=10.5, y=0.02)
    axes[0].set_ylabel("Mean Overall Score  [Higher is better]")

    # Keep legend in canonical MODEL_ORDER
    handles_map = {}
    for ax in axes:
        h_list, l_list = ax.get_legend_handles_labels()
        for h, l in zip(h_list, l_list):
            handles_map[l] = h
    ordered_labels = [MODEL_LABELS[m] for m in MODEL_ORDER if MODEL_LABELS[m] in handles_map]
    ordered_handles = [handles_map[l] for l in ordered_labels]

    if ordered_handles:
        fig.legend(
            ordered_handles, ordered_labels,
            loc="upper center", bbox_to_anchor=(0.5, 0.94),
            ncol=len(ordered_labels), frameon=True
        )

    fig.suptitle(
        f"Trade-off by Data Source: Mean {metric_label} vs Overall Score",
        fontsize=13.5, fontweight="bold", y=1.01
    )
    plt.tight_layout(rect=[0, 0.04, 1, 0.89])

    out_base = OUT_DIR / f"pareto_{metric}"
    plt.savefig(f"{out_base}.png", bbox_inches="tight")
    plt.savefig(f"{out_base}.pdf", bbox_inches="tight")
    plt.close()
    print(f"Saved: {out_base.name}.{{png,pdf}}")


def main():
    df = load_all_runs()
    sub = df[df["runId"].isin(TARGET_RUN_IDS)].copy()

    if sub.empty:
        print(f"[SKIP] No data found for runs {sorted(TARGET_RUN_IDS)}")
        return

    metric_cols = [
        col for col in sub.columns
        if col not in EXCLUDED_COLS and pd.api.types.is_numeric_dtype(sub[col]) and sub[col].notna().any()
    ]

    print(f"Generating Pareto trade-off charts in: {OUT_DIR}\n")
    for metric in metric_cols:
        plot_pareto_configs_metric(sub, metric)


if __name__ == "__main__":
    main()