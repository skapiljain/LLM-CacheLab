"""Run Shreya's M4 LLM-CacheLab Python analysis pipeline end-to-end."""

import argparse
from pathlib import Path
import sys


def _load_pipeline():
    repo_root = Path(__file__).resolve().parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from analysis.m4_contrib import context_study, llc_study
    from analysis.m4_contrib.pipeline import DEFAULT_RUN_IDS, run_pipeline

    return DEFAULT_RUN_IDS, run_pipeline, context_study, llc_study


def _format_report(result):
    lines = [
        "=== LLM-CacheLab M4 Cache Performance Analysis ===",
        f"Verified runs : {len(result['verified_runs'])}/{len(result['requested_run_ids'])}",
        f"Matched pairs : {len(result['pairs'])}",
        "",
        "Run Summary:",
    ]
    if result["verified_runs"]:
        for row in result["verified_runs"]:
            miss_rate = (
                f"{row['demand_miss_rate']:.4f}"
                if row["demand_miss_rate"] is not None
                else "unavailable"
            )
            mpki = f"{row['demand_mpki']:.4f}" if row["demand_mpki"] is not None else "unavailable"
            ipc = f"{row['ipc']:.4f}" if row["ipc"] is not None else "unavailable"
            lines.append(
                f"  [OK] {row['run_id']} | trace={row['trace_id']} ({row['context_tokens']} tok, "
                f"{row['variant']}) | inst={row['measured_instructions']} cycles={row['cycles']} | "
                f"IPC={ipc} LLC_acc={row['demand_accesses']} LLC_miss={row['demand_misses']} "
                f"miss_rate={miss_rate} MPKI={mpki} | log={row['raw_log']}"
            )
    else:
        lines.append("  (none)")

    lines.extend(["", "Paired Speedup:"])
    if result["pairs"]:
        for pair in result["pairs"]:
            lines.append(
                f"  [PAIR] {pair['trace_id']} ({pair['context_tokens']} tok): "
                f"{pair['baseline_run_id']} ({pair['baseline_cycles']} cycles) vs "
                f"{pair['off_run_id']} ({pair['off_cycles']} cycles) -> "
                f"speedup={pair['off_speedup']:.4f}x"
            )
    else:
        lines.append("  (none)")

    lines.extend(["", "Incomplete / Rejected / Warnings:"])
    if result["issues"]:
        for issue in result["issues"]:
            lines.append(f"  [WARN] {issue}")
    else:
        lines.append("  (none)")

    lines.extend([
        "",
        "Generated Artifacts:",
        f"  Summary CSV : {result['summary_csv'].as_posix()}",
        f"  Pairs CSV   : {result['pairs_csv'].as_posix()}",
        f"  Validation  : {result['validation_txt'].as_posix()}",
        f"  MPKI Plot   : {result['mpki_plot'].as_posix() if result['mpki_plot'] else 'not generated'}",
        f"  Speedup Plot: {result['speedup_plot'].as_posix() if result['speedup_plot'] else 'not generated'}",
    ])
    return "\n".join(lines)


def main(argv=None):
    default_run_ids, run_pipeline, context_study, llc_study = _load_pipeline()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--study",
        choices=("pilot", "context", "llc", "all"),
        default="pilot",
        help="Which M4 pipeline to run: pilot (default), context, llc, or all",
    )
    parser.add_argument("--raw", type=Path, default=Path("results/raw"), help="Directory of raw run folders")
    parser.add_argument(
        "--manifest", type=Path, default=Path("traces/manifest.csv"), help="Trace manifest CSV path"
    )
    parser.add_argument(
        "--output", type=Path, default=Path("results/m4_analysis"), help="Directory for output CSVs"
    )
    parser.add_argument(
        "--plots", type=Path, default=Path("plots/m4_analysis"), help="Directory for output PNG plots"
    )
    parser.add_argument(
        "--run-ids",
        nargs="+",
        default=list(default_run_ids),
        help="Run IDs to analyze (defaults to the four agreed pilot run IDs)",
    )
    parser.add_argument(
        "--discover-all",
        action="store_true",
        help="Analyze all run directories found under --raw instead of only --run-ids",
    )
    parser.add_argument(
        "--skip-checksums",
        action="store_true",
        help="Skip SHA-256 verification of stats.json/stdout.log/config.json (useful for custom fixtures)",
    )
    args = parser.parse_args(argv)

    if args.study == "context":
        context_study.main()
        return 0
    if args.study == "llc":
        res_llc = llc_study.run_llc_study()
        print("=== LLM-CacheLab M4 LLC Capacity Analysis (3 MiB vs. 6 MiB) ===")
        print(
            f"Verified runs : {len(res_llc['verified_runs'])}\n"
            f"Matched pairs : {len(res_llc['pairs'])}\n"
            f"Comparison CSV: {res_llc['context_csv'].as_posix()}\n"
            f"Summary CSV   : {res_llc['summary_csv'].as_posix()}\n"
            f"Validation    : {res_llc['validation_txt'].as_posix()}\n"
            f"Plot          : {res_llc['plot_path'].as_posix() if res_llc['plot_path'] else 'not generated'}"
        )
        return 0 if res_llc["pairs"] else 1

    result = run_pipeline(
        raw_dir=args.raw,
        manifest_path=args.manifest,
        output_dir=args.output,
        plots_dir=args.plots,
        run_ids=tuple(args.run_ids),
        discover_all=args.discover_all,
        verify_checksums=not args.skip_checksums,
    )
    print(_format_report(result))
    ok = bool(result["verified_runs"] and len(result["pairs"]) >= 1)

    if args.study == "all":
        print("\n=== Running Context-Length Prefetching Study ===")
        context_study.main()
        print("\n=== Running 3 MiB vs. 6 MiB LLC Capacity Study ===")
        res_llc = llc_study.run_llc_study()
        print(
            f"LLC Study: {len(res_llc['verified_runs'])} verified runs, "
            f"{len(res_llc['pairs'])} matched pairs -> "
            f"{res_llc['plot_path'].as_posix() if res_llc['plot_path'] else 'none'}"
        )
        ok = ok and bool(res_llc["pairs"])

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
