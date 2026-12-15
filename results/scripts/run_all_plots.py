"""
Master runner that executes all thesis plotting scripts in results/scripts/ in one go.
Prompts once for the 1-10 score cutoff (or accepts --cutoff <val>) and feeds it
automatically to interactive scripts (plot_02, plot_03, plot_04, plot_05).
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path

SCRIPTS_ORDER = [
    ("plot_01_execution_accuracy_stacked.py", False),
    ("plot_02_configs_metrics_comparison.py", True),
    ("plot_02V_pareto_configs.py", False),
    ("plot_02V2_butterfly_configs.py", False),
    ("plot_02V3_raincloud_configs.py", False),
    ("plot_03_improvements_comparison.py", True),
    ("plot_04_analytical_improvements.py", True),
    ("plot_05_ragas_analytical.py", True),
    ("plot_06_raincloud_improvements.py", False),
    ("plot_07_heatmap_datasource.py", False),
    ("plot_08_dumbbell_recovery.py", False),
    ("plot_09_model_comparison_queries.py", False),
]


def resolve_cutoff(cli_cutoff: float | None) -> str:
    if cli_cutoff is not None:
        if not (1.0 <= cli_cutoff <= 10.0):
            raise ValueError("--cutoff must be between 1 and 10.")
        return f"{cli_cutoff:g}"

    while True:
        raw = input("Enter minimum score cutoff for scripts 02–05 (1–10, default = 7): ").strip()
        if raw == "":
            return "7"
        raw = raw.replace(",", ".")
        try:
            val = float(raw)
            if 1.0 <= val <= 10.0:
                return f"{val:g}"
            print("[ERROR] Please enter a value between 1 and 10.")
        except ValueError:
            print("[ERROR] Invalid number. Enter e.g. 7 or 7.5.")


def main():
    parser = argparse.ArgumentParser(description="Run all thesis plotting scripts.")
    parser.add_argument(
        "--cutoff",
        type=float,
        default=None,
        help="Minimum score cutoff (1-10) passed to interactive scripts (02, 03, 04, 05).",
    )
    args = parser.parse_args()

    scripts_dir = Path(__file__).resolve().parent
    cutoff_str = resolve_cutoff(args.cutoff)

    total = len(SCRIPTS_ORDER)
    succeeded: list[str] = []
    failed: list[tuple[str, int]] = []

    print(f"\nStarting full regeneration ({total} scripts, cutoff = {cutoff_str}/10)...\n")
    t_start_all = time.perf_counter()

    for idx, (script_name, needs_cutoff) in enumerate(SCRIPTS_ORDER, start=1):
        script_path = scripts_dir / script_name
        if not script_path.exists():
            print(f"[{idx}/{total}] [MISSING] {script_name} not found, skipping.")
            failed.append((script_name, -1))
            continue

        print(f"[{idx}/{total}] Running {script_name}...")
        t0 = time.perf_counter()

        proc = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=str(scripts_dir),
            input=f"{cutoff_str}\n" if needs_cutoff else None,
            text=True,
        )

        elapsed = time.perf_counter() - t0
        if proc.returncode == 0:
            succeeded.append(script_name)
            print(f"       -> Done in {elapsed:.1f}s\n")
        else:
            failed.append((script_name, proc.returncode))
            print(f"       -> [ERROR] Exited with code {proc.returncode} after {elapsed:.1f}s\n")

    total_elapsed = time.perf_counter() - t_start_all
    print("=" * 60)
    print(f"Completed in {total_elapsed:.1f}s | Succeeded: {len(succeeded)}/{total} | Failed: {len(failed)}")
    if failed:
        print("Failed scripts:")
        for name, code in failed:
            print(f" - {name} (exit code {code})")
        sys.exit(1)


if __name__ == "__main__":
    main()