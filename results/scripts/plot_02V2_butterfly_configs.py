import re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter
from plot_style import (
    apply_thesis_style,
    MODEL_ORDER,
    MODEL_LABELS,
    SOURCE_PALETTES,
    STATUS_PALETTE,
)
from load_runs import load_all_runs, ensure_out_dir

LINEAR_DIR = ensure_out_dir("02_configs_metrics_comparison/butterfly_comparison/linear")
LOG_DIR = ensure_out_dir("02_configs_metrics_comparison/butterfly_comparison/log")

# Runs: 4-6 (PDF Imp4), 7-9 (WEB Imp4), 10-12 (JSON Imp1), 19-21 (JSON Imp4)
TARGET_RUN_IDS = {4, 5, 6, 7, 8, 9, 10, 11, 12, 19, 20, 21}

CONFIG_ORDER = ["pdf", "web", "json_imp1", "json_imp4"]

CONFIG_LABELS = {
    "pdf": "PDF (Imp 4)",
    "web": "WEB (Imp 4)",
    "json_imp1": "JSON (Imp 1)",
    "json_imp4": "JSON (Imp 4)",
}

CONFIG_COLORS = {
    "pdf": SOURCE_PALETTES["pdf"]["primary"],
    "web": SOURCE_PALETTES["web"]["primary"],
    "json_imp1": SOURCE_PALETTES["json_imp1"]["primary"],
    "json_imp4": SOURCE_PALETTES["json"]["primary"],
}

EXCLUDED_COLS = {
    "file", "runId", "set", "imp", "impNum", "tools",
    "model", "source", "noMath", "queryId", "status", "configKey",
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
    if abs(val) >= 10_000:
        return f"{val / 1_000:.1f}k"
    if abs(val) >= 1_000:
        return f"{val / 1_000:.2f}k"
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val))}"
    return f"{val:.2f}"


def _score_outcome_color(score: float) -> str:
    if score >= 0.70:
        return STATUS_PALETTE["passed"]
    if score >= 0.40:
        return STATUS_PALETTE["partial"]
    return STATUS_PALETTE["failed"]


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


def _render_butterfly(
    y_arr: np.ndarray,
    y_min: float,
    y_max: float,
    row_configs: list[str],
    metric_vals: list[float],
    score_vals: list[float],
    left_colors: list[str],
    group_centers: list[tuple[str, float]],
    sep_ys: list[float],
    metric: str,
    is_ms: bool,
    use_log: bool,
    out_base,
):
    apply_thesis_style()

    fig = plt.figure(figsize=(12.6, 7.6))
    gs = fig.add_gridspec(1, 3, width_ratios=[1.15, 0.52, 1.15], wspace=0.03)

    ax_left = fig.add_subplot(gs[0, 0])
    ax_mid = fig.add_subplot(gs[0, 1])
    ax_right = fig.add_subplot(gs[0, 2])

    pos_vals = [v for v in metric_vals if v > 0]
    min_pos = min(pos_vals) if pos_vals else 0.0
    max_m = max(metric_vals) if metric_vals else 1.0
    is_unit_x = (min(metric_vals) >= -1e-6) and (max_m <= 1.0 + 1e-6) and (not is_ms)

    # --- LEFT PANEL: Specific Metric (grows right-to-left from center) ---
    if use_log and min_pos > 0:
        x_base = min_pos * 0.45
        x_left_limit = max_m * 2.15
        bar_lefts = [x_base if v > 0 else 0.0 for v in metric_vals]
        bar_widths = [max(0.0, v - x_base) if v > 0 else 0.0 for v in metric_vals]

        ax_left.set_xscale("log")
        ax_left.barh(
            y_arr, bar_widths, left=bar_lefts, height=0.62,
            color=left_colors, alpha=0.90, edgecolor="white", zorder=3
        )
        ax_left.set_xlim(x_left_limit, x_base)
        ax_left.xaxis.set_major_formatter(FuncFormatter(lambda v, _: _compact_num(v, is_ms=is_ms)))

        for y_val, m_val in zip(y_arr, metric_vals):
            txt_x = (m_val * 1.14) if m_val > 0 else (x_base * 1.14)
            ax_left.text(
                txt_x,
                y_val,
                _compact_num(m_val, is_ms=is_ms),
                va="center",
                ha="right",
                fontsize=8.6,
                fontweight="bold",
                color="#1E293B",
                zorder=4,
            )
    else:
        x_left_limit = 1.24 if is_unit_x else max(max_m * 1.26, 1e-3)
        ax_left.barh(y_arr, metric_vals, height=0.62, color=left_colors, alpha=0.90, edgecolor="white", zorder=3)
        ax_left.set_xlim(x_left_limit, 0.0)

        if is_unit_x:
            ax_left.set_xticks([0.0, 0.25, 0.5, 0.75, 1.0])
        else:
            ax_left.xaxis.set_major_formatter(FuncFormatter(lambda v, _: _compact_num(v, is_ms=is_ms)))

        for y_val, m_val in zip(y_arr, metric_vals):
            ax_left.text(
                m_val + x_left_limit * 0.025,
                y_val,
                _compact_num(m_val, is_ms=is_ms),
                va="center",
                ha="right",
                fontsize=8.6,
                fontweight="bold",
                color="#1E293B",
                zorder=4,
            )

    ax_left.set_ylim(y_max, y_min)
    ax_left.set_yticks(y_arr)
    ax_left.set_yticklabels([])
    ax_left.tick_params(axis="y", length=0)
    ax_left.spines["left"].set_visible(False)
    ax_left.spines["right"].set_visible(True)
    ax_left.spines["right"].set_color("#334155")
    ax_left.grid(axis="x", which="major", zorder=0)

    metric_label = _format_metric_label(metric)
    direction_hint = "Lower is faster/cheaper" if _is_lower_better(metric) else "Higher is better"
    scale_tag = " [Log scale]" if use_log else " [Linear scale]"
    ax_left.set_xlabel(f"{metric_label}  [{direction_hint}]{scale_tag}", fontweight="bold", labelpad=8)

    # Model group labels on outer left margin
    for m_label, cy in group_centers:
        ax_left.text(
            -0.03,
            cy,
            m_label,
            transform=ax_left.get_yaxis_transform(),
            va="center",
            ha="right",
            fontsize=10.2,
            fontweight="bold",
            color="#0F172A",
        )

    for sy in sep_ys:
        ax_left.axhline(sy, color="#CBD5E1", linestyle="-", lw=1.1, zorder=1)
        ax_right.axhline(sy, color="#CBD5E1", linestyle="-", lw=1.1, zorder=1)

    # --- CENTER COLUMN: Configuration Labels ---
    ax_mid.set_ylim(y_max, y_min)
    ax_mid.axis("off")
    for y_val, cfg_lbl, col in zip(y_arr, row_configs, left_colors):
        ax_mid.text(
            0.5,
            y_val,
            cfg_lbl,
            va="center",
            ha="center",
            fontsize=8.6,
            fontweight="bold",
            color=col,
        )

    # --- RIGHT PANEL: Overall Score (0.00 - 1.00, grows left-to-right from center) ---
    right_colors = [_score_outcome_color(s) for s in score_vals]
    ax_right.barh(y_arr, score_vals, height=0.62, color=right_colors, alpha=0.90, edgecolor="white", zorder=3)
    ax_right.set_xlim(0.0, 1.24)
    ax_right.set_ylim(y_max, y_min)
    ax_right.set_yticks(y_arr)
    ax_right.set_yticklabels([])
    ax_right.tick_params(axis="y", length=0)
    ax_right.spines["right"].set_visible(False)
    ax_right.spines["left"].set_visible(True)
    ax_right.spines["left"].set_color("#334155")
    ax_right.set_xticks([0.0, 0.25, 0.5, 0.75, 1.0])
    ax_right.grid(axis="x", zorder=0)
    ax_right.set_xlabel("Overall Score  [Higher is better]", fontweight="bold", labelpad=8)

    for y_val, s_val, col in zip(y_arr, score_vals, right_colors):
        ax_right.text(
            s_val + 0.03,
            y_val,
            f"{s_val:.2f}",
            va="center",
            ha="left",
            fontsize=8.6,
            fontweight="bold",
            color=col,
            zorder=4,
        )

    legend_handles = [
        Patch(facecolor=CONFIG_COLORS["pdf"], label="PDF (Imp 4)"),
        Patch(facecolor=CONFIG_COLORS["web"], label="WEB (Imp 4)"),
        Patch(facecolor=CONFIG_COLORS["json_imp1"], label="JSON (Imp 1)"),
        Patch(facecolor=CONFIG_COLORS["json_imp4"], label="JSON (Imp 4) / Passed (≥0.70)"),
        Patch(facecolor=STATUS_PALETTE["partial"], label="Partial (0.40–0.69)"),
        Patch(facecolor=STATUS_PALETTE["failed"], label="Failed (<0.40)"),
    ]
    fig.legend(
        handles=legend_handles,
        loc="upper center",
        bbox_to_anchor=(0.52, 0.96),
        ncol=3,
        frameon=True,
    )

    title_suffix = " (Log Scale)" if use_log else ""
    fig.suptitle(
        f"Configuration Comparison: {metric_label} vs Overall Score{title_suffix}",
        fontsize=13.5,
        fontweight="bold",
        y=1.03,
    )

    plt.savefig(f"{out_base}.png", bbox_inches="tight")
    plt.savefig(f"{out_base}.pdf", bbox_inches="tight")
    plt.close()
    print(f"Saved: {out_base.parent.name}/{out_base.name}.{{png,pdf}}")


def plot_butterfly_configs_metric(sub: pd.DataFrame, metric: str):
    valid = sub[sub[metric].notna() & sub["finalScore"].notna()].copy()
    if valid.empty:
        return

    is_ms = metric.lower().endswith("ms")
    if is_ms:
        valid[metric] = valid[metric].astype(float) / 1000.0

    agg = (
        valid.groupby(["model", "configKey"], observed=False)
        .agg(
            metric_val=(metric, "median"),
            score_val=("finalScore", "median"),
        )
        .reset_index()
    )

    y_positions = []
    row_configs = []
    metric_vals = []
    score_vals = []
    left_colors = []
    group_centers = []
    sep_ys = []

    curr_y = 0.0
    for m_idx, model_key in enumerate(MODEL_ORDER):
        g_ys = []
        for cfg_key in CONFIG_ORDER:
            row = agg[(agg["model"] == model_key) & (agg["configKey"] == cfg_key)]
            m_v = float(row["metric_val"].iloc[0]) if not row.empty else 0.0
            s_v = float(row["score_val"].iloc[0]) if not row.empty else 0.0

            y_positions.append(curr_y)
            row_configs.append(CONFIG_LABELS[cfg_key])
            metric_vals.append(m_v)
            score_vals.append(s_v)
            left_colors.append(CONFIG_COLORS[cfg_key])
            g_ys.append(curr_y)
            curr_y += 1.0

        group_centers.append((MODEL_LABELS[model_key], float(np.mean(g_ys))))
        if m_idx < len(MODEL_ORDER) - 1:
            sep_ys.append(curr_y - 0.15)
            curr_y += 0.70

    y_arr = np.array(y_positions)
    y_min, y_max = -0.65, curr_y - 0.15

    # 1. Always generate Linear Scale version
    _render_butterfly(
        y_arr, y_min, y_max, row_configs, metric_vals, score_vals,
        left_colors, group_centers, sep_ys, metric, is_ms,
        use_log=False,
        out_base=LINEAR_DIR / f"butterfly_{metric}",
    )

    # 2. Also generate Log Scale version when positive values span >= 4x
    pos_vals = [v for v in metric_vals if v > 0]
    min_pos = min(pos_vals) if pos_vals else 0.0
    max_m = max(metric_vals) if metric_vals else 1.0
    is_unit_x = (min(metric_vals) >= -1e-6) and (max_m <= 1.0 + 1e-6) and (not is_ms)

    if (not is_unit_x) and (min_pos > 0) and (max_m / min_pos >= 4.0):
        _render_butterfly(
            y_arr, y_min, y_max, row_configs, metric_vals, score_vals,
            left_colors, group_centers, sep_ys, metric, is_ms,
            use_log=True,
            out_base=LOG_DIR / f"butterfly_{metric}_log",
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
        if col not in EXCLUDED_COLS and pd.api.types.is_numeric_dtype(sub[col]) and sub[col].notna().any()
    ]

    print(f"Generating Butterfly comparison charts (Linear & Log):\n - {LINEAR_DIR}\n - {LOG_DIR}\n")
    for metric in metric_cols:
        plot_butterfly_configs_metric(sub, metric)


if __name__ == "__main__":
    main()