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

OUT_DIR = ensure_out_dir("02_configs_metrics_comparison/multi_metric_butterfly")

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

# Candidate column names in your JSONs for the 4 left-hand panels
PANEL_CANDIDATES = [
    ("Input Tokens", ["inputTokens", "promptTokens"], False),
    ("Output Tokens", ["outputTokens", "completionTokens"], False),
    ("Latency (s)", ["e2eLatencyMs", "latencyMs", "durationMs"], True),
    ("Loop Count", ["loopCount", "loops", "steps", "toolCalls"], False),
]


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


def _resolve_panels(df: pd.DataFrame) -> list[tuple[str, str, bool]]:
    resolved = []
    for title, candidates, is_ms in PANEL_CANDIDATES:
        for col in candidates:
            if col in df.columns and pd.api.types.is_numeric_dtype(df[col]) and df[col].notna().any():
                resolved.append((title, col, is_ms))
                break
    return resolved


def render_multi_metric_butterfly(sub: pd.DataFrame, panels: list[tuple[str, str, bool]], allow_log: bool):
    apply_thesis_style()

    y_positions, row_configs, left_colors, group_centers, sep_ys = [], [], [], [], []
    row_keys: list[tuple[str, str]] = []

    curr_y = 0.0
    for m_idx, model_key in enumerate(MODEL_ORDER):
        g_ys = []
        for cfg_key in CONFIG_ORDER:
            y_positions.append(curr_y)
            row_configs.append(CONFIG_LABELS[cfg_key])
            left_colors.append(CONFIG_COLORS[cfg_key])
            row_keys.append((model_key, cfg_key))
            g_ys.append(curr_y)
            curr_y += 1.0

        group_centers.append((MODEL_LABELS[model_key], float(np.mean(g_ys))))
        if m_idx < len(MODEL_ORDER) - 1:
            sep_ys.append(curr_y - 0.15)
            curr_y += 0.65

    y_arr = np.array(y_positions)
    y_min, y_max = -0.65, curr_y - 0.15

    n_left = len(panels)
    width_ratios = [1.0] * n_left + [0.64, 1.25]
    fig = plt.figure(figsize=(3.4 * n_left + 4.4, 7.6))
    gs = fig.add_gridspec(1, n_left + 2, width_ratios=width_ratios, wspace=0.08)

    axes_all = []

    for col_idx, (panel_title, col_name, is_ms) in enumerate(panels):
        ax = fig.add_subplot(gs[0, col_idx])
        axes_all.append(ax)

        vals = []
        for m_key, cfg_key in row_keys:
            cell = sub[(sub["model"] == m_key) & (sub["configKey"] == cfg_key)][col_name].dropna()
            v = float(cell.mean()) if not cell.empty else 0.0
            if is_ms:
                v /= 1000.0
            vals.append(v)

        vals_arr = np.array(vals, dtype=float)
        pos_vals = vals_arr[vals_arr > 0]
        min_p = float(pos_vals.min()) if len(pos_vals) > 0 else 0.0
        max_v = float(vals_arr.max()) if len(vals_arr) > 0 else 1.0

        use_log = allow_log and (min_p > 0) and (max_v / min_p >= 4.0)

        if use_log:
            x_base = min_p * 0.45
            x_lim = max_v * 2.8
            bar_lefts = [x_base if v > 0 else 0.0 for v in vals_arr]
            bar_widths = [max(0.0, v - x_base) if v > 0 else 0.0 for v in vals_arr]

            ax.set_xscale("log")
            ax.barh(
                y_arr, bar_widths, left=bar_lefts, height=0.62,
                color=left_colors, alpha=0.90, edgecolor="white", zorder=3
            )
            ax.set_xlim(x_lim, x_base)
            ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: _compact_num(v, is_ms=is_ms)))

            for yv, v in zip(y_arr, vals_arr):
                txt_x = (v * 1.15) if v > 0 else (x_base * 1.15)
                ax.text(
                    txt_x, yv, _compact_num(v, is_ms=is_ms),
                    va="center", ha="right", fontsize=8.0, fontweight="bold", color="#1E293B", zorder=4
                )
        else:
            x_lim = max(max_v * 1.34, 1.0)
            ax.barh(y_arr, vals_arr, height=0.62, color=left_colors, alpha=0.90, edgecolor="white", zorder=3)
            ax.set_xlim(x_lim, 0.0)
            ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: _compact_num(v, is_ms=is_ms)))

            for yv, v in zip(y_arr, vals_arr):
                ax.text(
                    v + x_lim * 0.03, yv, _compact_num(v, is_ms=is_ms),
                    va="center", ha="right", fontsize=8.0, fontweight="bold", color="#1E293B", zorder=4
                )

        ax.set_ylim(y_max, y_min)
        ax.set_yticks(y_arr)
        ax.set_yticklabels([])
        ax.tick_params(axis="y", length=0)
        ax.spines["left"].set_visible(False)
        ax.spines["right"].set_visible(True)
        ax.spines["right"].set_color("#334155")
        ax.grid(axis="x", which="major", zorder=0)

        subtitle_tag = "\n[Log]" if use_log else ("\n[Linear]" if allow_log else "")
        ax.set_title(f"{panel_title}{subtitle_tag}", pad=10, fontsize=10.2)

        if col_idx == 0:
            for m_lbl, cy in group_centers:
                ax.text(
                    -0.04, cy, m_lbl, transform=ax.get_yaxis_transform(),
                    va="center", ha="right", fontsize=10.0, fontweight="bold", color="#0F172A"
                )

    # Center column: Configuration labels
    ax_mid = fig.add_subplot(gs[0, n_left])
    ax_mid.set_ylim(y_max, y_min)
    ax_mid.axis("off")
    ax_mid.set_title("Config", pad=10, fontsize=10.2, color="#334155")
    for yv, cfg_lbl, col in zip(y_arr, row_configs, left_colors):
        ax_mid.text(0.5, yv, cfg_lbl, va="center", ha="center", fontsize=8.3, fontweight="bold", color=col)

    # Right column: Mean Overall Score (0.00 - 1.00)
    ax_right = fig.add_subplot(gs[0, n_left + 1])
    axes_all.append(ax_right)

    score_vals = []
    for m_key, cfg_key in row_keys:
        cell = sub[(sub["model"] == m_key) & (sub["configKey"] == cfg_key)]["finalScore"].dropna()
        score_vals.append(float(cell.mean()) if not cell.empty else 0.0)

    sc_colors = [_score_outcome_color(s) for s in score_vals]
    ax_right.barh(y_arr, score_vals, height=0.62, color=sc_colors, alpha=0.92, edgecolor="white", zorder=3)
    ax_right.set_xlim(0.0, 1.25)
    ax_right.set_ylim(y_max, y_min)
    ax_right.set_yticks(y_arr)
    ax_right.set_yticklabels([])
    ax_right.tick_params(axis="y", length=0)
    ax_right.spines["right"].set_visible(False)
    ax_right.spines["left"].set_visible(True)
    ax_right.spines["left"].set_color("#334155")
    ax_right.set_xticks([0.0, 0.5, 1.0])
    ax_right.grid(axis="x", zorder=0)
    ax_right.set_title("Mean Overall Score\n[Higher is better]", pad=10, fontsize=10.2)

    for yv, sv, col in zip(y_arr, score_vals, sc_colors):
        ax_right.text(sv + 0.03, yv, f"{sv:.2f}", va="center", ha="left", fontsize=8.3, fontweight="bold", color=col, zorder=4)

    for sy in sep_ys:
        for a in axes_all:
            a.axhline(sy, color="#CBD5E1", linestyle="-", lw=1.0, zorder=1)

    legend_handles = [
        Patch(facecolor=CONFIG_COLORS["pdf"], label="PDF (Imp 4)"),
        Patch(facecolor=CONFIG_COLORS["web"], label="WEB (Imp 4)"),
        Patch(facecolor=CONFIG_COLORS["json_imp1"], label="JSON (Imp 1)"),
        Patch(facecolor=CONFIG_COLORS["json_imp4"], label="JSON (Imp 4) / Passed (≥0.70)"),
        Patch(facecolor=STATUS_PALETTE["partial"], label="Score Partial (0.40–0.69)"),
        Patch(facecolor=STATUS_PALETTE["failed"], label="Score Failed (<0.40)"),
    ]
    fig.legend(
        handles=legend_handles,
        loc="upper center",
        bbox_to_anchor=(0.51, 0.99),
        ncol=6,
        frameon=True,
        fontsize=8.5,
    )

    mode_label = "Log-Scaled Metrics" if allow_log else "Linear Scale"
    fig.suptitle(
        f"Multi-Metric Butterfly Dashboard ({mode_label}): Mean Cost & Execution vs Overall Score",
        fontsize=13.5,
        fontweight="bold",
        y=1.06,
    )

    suffix = "log" if allow_log else "linear"
    out_base = OUT_DIR / f"multi_metric_butterfly_{suffix}"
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

    sub["configKey"] = sub.apply(_resolve_config_key, axis=1)
    sub = sub[sub["configKey"].notna()].copy()

    panels = _resolve_panels(sub)
    if not panels:
        print("[SKIP] None of the target metric columns were found.")
        return

    print(f"Generating Multi-Metric Butterfly dashboards in: {OUT_DIR}\n")
    render_multi_metric_butterfly(sub, panels, allow_log=False)
    render_multi_metric_butterfly(sub, panels, allow_log=True)


if __name__ == "__main__":
    main()