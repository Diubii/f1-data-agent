"""
Shared style and color palette configuration for thesis charts.
Imported by plotting scripts in \results\scripts.
"""

import matplotlib.pyplot as plt

# Canonical ordering of models across charts
MODEL_ORDER = [
    "llama3.2-3b",
    "qwen3.5-4b",
    "gemini-3.5-flash-lite",
]

# Human-readable labels for model axes and legends
MODEL_LABELS = {
    "llama3.2-3b": "Llama 3.2 (3B)",
    "qwen3.5-4b": "Qwen 3.5 (4B)",
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
}

# Coherent per-model color palette
MODEL_PALETTES = {
    "llama3.2-3b": {
        #"primary": "#1D4ED8",    # Deep blue (Meta/Llama)
        #"secondary": "#93C5FD",  # Light blue
        #"tertiary": "#E2E8F0",   # Very light slate-blue
        "primary": "#92D11D",    # Rich saddle brown (Llama coat)
        "secondary": "#D6B899",  # Warm sand / beige
        "tertiary": "#F5EFE6",   # Soft cream / fleece tint
    },
    "qwen3.5-4b": {
        "primary": "#6D28D9",    # Deep violet (Qwen)
        "secondary": "#C4B5FD",  # Light lilac/violet
        "tertiary": "#EDE9FE",   # Very light lavender
    },
    "gemini-3.5-flash-lite": {
        "primary": "#CF441A",    # Deep teal (Gemini)
        "secondary": "#DF912C",  # Light aquamarine
        "tertiary": "#FBDDCC",   # Very light mint
        #"primary": "#9F1239",    # Deep rose / burgundy
        #"secondary": "#FDA4AF",  # Soft rose
        #"tertiary": "#FFE4E6",   # Pale blush
    },
}

# Canonical ordering, labels, and color palettes for data source / tool configurations
SOURCE_ORDER = [
    "pdf",
    "web",
    "json",
]

SOURCE_LABELS = {
    "pdf": "PDF (Runs 4–6)",
    "web": "Web Tools (Runs 7–9)",
    "json_imp1": "JSON Imp 1 (Runs 10–12)",
    "json": "All Tools / JSON Imp 4 (Runs 19–21)",
}

SOURCE_PALETTES = {
    "pdf": {
        "primary": "#D97706",    # Warm amber / orange
        "secondary": "#FCD34D",
    },
    "web": {
        "primary": "#4ADE80",    #  Soft mint green
        "secondary": "#BBF7D0",
    },
    "json_imp1": {
        "primary": "#93C5FD",    # (initial JSON baseline)
        "secondary": "#DBEAFE",
    },
    "json": {
        "primary": "#1E1B4B",    # Deep emerald / forest green (final JSON Imp 4)
        "secondary": "#6366F1",
    },
}

# Canonical ordering, labels, and progressive color intensity for improvement levels (imp1 -> imp4)
IMPROVEMENT_ORDER = [
    "imp1",
    "imp2",
    "imp3",
    "imp4",
]

IMPROVEMENT_LABELS = {
    "imp1": "Improvement 1 (Runs 10–12)",
    "imp2": "Improvement 2 (Runs 13–15)",
    "imp3": "Improvement 3 (Runs 16–18)",
    "imp4": "Improvement 4 (Runs 19–21)",
}

IMPROVEMENT_PALETTES = {
    "imp1": {
        "primary": "#93C5FD",    # Lightest blue (baseline improvement)
        "secondary": "#DBEAFE",
    },
    "imp2": {
        "primary": "#3B82F6",    # Medium-light royal blue
        "secondary": "#BFDBFE",
    },
    "imp3": {
        "primary": "#1D4ED8",    # Deep cobalt blue
        "secondary": "#93C5FD",
    },
    "imp4": {
        "primary": "#1E1B4B",    # Darkest midnight indigo (final version)
        "secondary": "#6366F1",
    },
}

# Alternative semantic palette for outcomes
STATUS_PALETTE = {
    "passed": "#15803D",    # Forest green
    "partial": "#F59E0B",   # Amber
    "failed": "#DC2626",    # Red
}


def apply_thesis_style():
    """Applies a clean, minimal style suitable for LaTeX / thesis documents."""
    plt.rcParams.update({
        "figure.dpi": 150,
        "savefig.dpi": 300,
        "font.family": "sans-serif",
        "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
        "font.size": 11,
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.labelsize": 11,
        "axes.labelweight": "bold",
        "axes.edgecolor": "#334155",
        "axes.linewidth": 0.9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.labelsize": 10.5,
        "ytick.labelsize": 10,
        "legend.fontsize": 9.5,
        "legend.frameon": True,
        "legend.facecolor": "white",
        "legend.edgecolor": "#CBD5E1",
        "grid.color": "#CBD5E1",
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "grid.alpha": 0.7,
    })