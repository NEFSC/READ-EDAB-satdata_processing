# satdata_processing_pipeline.py
import argparse
import ast
import multiprocessing
import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

"""
Purpose:
    SATDATA_PROCESSING_PIPELINE orchestrates end-to-end satellite data processing
    workflows (GlobColour download/preprocessing, PSC, PP, Statistics, Anomalies,
    Data Extraction, Annual PP, and Phytoplankton Blooms) and reports per-step
    runtime and core-usage benchmarks for environment comparison.

Main Functions:
    - run_command: Executes a pipeline step subprocess, tracks elapsed time and worker count, and records benchmark metrics.
    - print_performance_summary: Displays a formatted table summarizing host resources, cores used, and processing duration per step.

Helper Functions:
    - format_duration: Formats elapsed seconds as HH:MM:SS.s.
    - get_available_cores: Detects effective container/cgroup CPU limits as well as total host logical cores.
    - flatten_dates: Flattens nested date list arguments parsed from CLI input.
    - parse_args: Parses command-line options for all satellite processing steps.

Copyright:
    Copyright (C) 2026, Department of Commerce, National Oceanic and Atmospheric Administration, National Marine Fisheries Service,
    Northeast Fisheries Science Center, Narragansett Laboratory.
    This software may be used, copied, or redistributed as long as it is not sold and this copyright notice is reproduced on each copy made.
    This routine is provided AS IS without any express or implied warranties whatsoever.

Author:
    This program was written on December 16, 2026 by Kimberly J. W. Hyde, Northeast Fisheries Science Center | NOAA Fisheries | U.S. Department of Commerce, 28 Tarzwell Dr, Narragansett, RI 02882

Modification History:
    Dec 16, 2026 - KJWH: Added per-step wall-clock timing, cgroup-aware CPU detection, and end-of-run performance
                         summary reporting for comparing GCP and server environments. Routed --run_annual_pp
                         through run_command() and removed its duplicate --parallel_runs flag.
"""


# --- BENCHMARKING & SYSTEM HELPERS ---

def format_duration(seconds):
    """
    Purpose:
        Converts a duration in seconds into a fixed-width HH:MM:SS.s string.

    Input Parameters:
        seconds (float): Elapsed time in seconds.

    Returns:
        str: Formatted duration string (e.g., '00:04:12.3').
    """
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{int(hours):02d}:{int(minutes):02d}:{secs:04.1f}"


def get_available_cores():
    """
    Purpose:
        Detects the usable CPU core count for the current process, accounting for
        Linux container cgroup v2/v1 CPU quotas (common in GCP/Coder workspaces)
        and process CPU affinity before falling back to total host cores.

    Input Parameters:
        None

    Returns:
        dict: Dictionary containing 'available_cores' (int or float), 'host_cores' (int),
            and 'cgroup_limited' (bool).
    """
    host_cores = os.cpu_count() or 1
    affinity_cores = host_cores
    if hasattr(os, "sched_getaffinity"):
        try:
            affinity_cores = len(os.sched_getaffinity(0))
        except OSError:
            pass

    cgroup_cores = None

    # 1. Check cgroup v2 CPU quota (/sys/fs/cgroup/cpu.max)
    cpu_max_path = Path("/sys/fs/cgroup/cpu.max")
    if cpu_max_path.exists():
        try:
            parts = cpu_max_path.read_text().strip().split()
            if len(parts) == 2 and parts[0] != "max":
                quota, period = int(parts[0]), int(parts[1])
                if quota > 0 and period > 0:
                    cgroup_cores = quota / period
        except (OSError, ValueError):
            pass

    # 2. Fallback to cgroup v1 CPU quota
    if cgroup_cores is None:
        quota_path = Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
        period_path = Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us")
        if quota_path.exists() and period_path.exists():
            try:
                quota = int(quota_path.read_text().strip())
                period = int(period_path.read_text().strip())
                if quota > 0 and period > 0:
                    cgroup_cores = quota / period
            except (OSError, ValueError):
                pass

    if cgroup_cores is not None:
        effective = min(cgroup_cores, float(affinity_cores))
        effective = int(effective) if effective.is_integer() else round(effective, 2)
        return {
            "available_cores": effective,
            "host_cores": host_cores,
            "cgroup_limited": effective < host_cores,
        }

    return {
        "available_cores": affinity_cores,
        "host_cores": host_cores,
        "cgroup_limited": False,
    }


def print_performance_summary(step_metrics, total_elapsed, dataset, core_info):
    """
    Purpose:
        Prints a formatted performance summary table detailing elapsed time,
        share of total runtime, cores used, and completion status for every
        pipeline step executed.

    Input Parameters:
        step_metrics (list of dict): Timing records populated by `run_command()`.
        total_elapsed (float): Total wall-clock seconds for the full pipeline run.
        dataset (str): Name of the target satellite dataset.
        core_info (dict): Host/container core information returned by `get_available_cores()`.

    Returns:
        None: Prints the summary report directly to stdout.
    """
    if not step_metrics:
        return

    hostname = socket.gethostname()
    avail = core_info["available_cores"]
    host = core_info["host_cores"]
    core_label = f"{avail} (cgroup limit on {host}-core host)" if core_info["cgroup_limited"] else f"{avail}"

    step_col = max([len(m["step"]) for m in step_metrics] + [len("Pipeline Step"), len("TOTAL PIPELINE WALL TIME")]) + 2

    print("\n" + "=" * (step_col + 44))
    print("🏁 PIPELINE PERFORMANCE SUMMARY")
    print("=" * (step_col + 44))
    print(f"  Host:            {hostname}")
    print(f"  Dataset:         {dataset.upper()}")
    print(f"  Available Cores: {core_label}")
    print(f"  Completed At:    {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("-" * (step_col + 44))
    print(f"  {'Pipeline Step':<{step_col}} {'Cores':>6} {'Duration':>12} {'% Total':>9}  {'Status'}")
    print("-" * (step_col + 44))

    max_requested_cores = 0
    for m in step_metrics:
        pct = (m["elapsed"] / total_elapsed * 100.0) if total_elapsed > 0 else 0.0
        cores_str = str(m["cores"]) if m["cores"] is not None else "N/A"
        if isinstance(m["cores"], (int, float)):
            max_requested_cores = max(max_requested_cores, m["cores"])
        status_icon = "✅ OK" if m["status"] == "SUCCESS" else "❌ FAIL"
        print(f"  {m['step']:<{step_col}} {cores_str:>6} {format_duration(m['elapsed']):>12} {pct:>8.1f}%  {status_icon}")

    print("-" * (step_col + 44))
    print(f"  {'TOTAL PIPELINE WALL TIME':<{step_col}} {'':>6} {format_duration(total_elapsed):>12} {'100.0%':>9}")
    print("=" * (step_col + 44))

    # Warn if requested workers exceeded detected container/system cores
    if max_requested_cores > avail:
        print(f"  ⚠️ Note: Requested {max_requested_cores} workers, but only {avail} cores are available to this environment.")
        print("           Try matching --parallel_runs to your available cores to avoid CPU throttling.")


# --- EXECUTION & CLI HELPERS ---

def run_command(cmd, step_name, cores_used=None, step_metrics=None):
    """
    Purpose:
        Executes a pipeline step command via subprocess, measures its elapsed
        wall-clock duration, records timing metrics, and exits if the step fails.

    Input Parameters:
        cmd (list): Command tokens to pass to `subprocess.run()`.
        step_name (str): Human-readable name of the processing step.
        cores_used (int, optional): Number of worker cores configured for this step. Default is None.
        step_metrics (list, optional): Mutable list to append step timing records into. Default is None.

    Returns:
        float: Elapsed wall-clock execution time in seconds.
    """
    core_tag = f" | Cores: {cores_used}" if cores_used is not None else ""
    print(f"\n{'='*80}")
    print(f"🚀 STARTING PROCESSING STEP: {step_name.upper()} at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}{core_tag}")
    safe_cmd = [str(x) for x in cmd if x is not None]
    print(f"💻 Command: {' '.join(safe_cmd)}")
    print(f"{'='*80}\n")

    # 1. Execute subprocess and measure wall-clock time
    start_time = time.perf_counter()
    result = subprocess.run(safe_cmd)
    elapsed = time.perf_counter() - start_time

    status = "SUCCESS" if result.returncode == 0 else "FAILED"
    if step_metrics is not None:
        step_metrics.append({
            "step": step_name,
            "cores": cores_used,
            "elapsed": elapsed,
            "status": status,
        })

    # 2. Check exit status and report step duration
    if result.returncode != 0:
        print(f"\n❌ CRITICAL FAILURE IN STEP: {step_name.upper()} after {format_duration(elapsed)}")
        print("Processing pipeline halted.")
        sys.exit(result.returncode)

    print(f"\n✅ PROCESSING STEP COMPLETED: {step_name.upper()} ({format_duration(elapsed)}{core_tag})\n")
    return elapsed


def flatten_dates(d):
    """
    Purpose:
        Recursively flattens nested list date arguments (e.g., [[1997]] -> [1997]).

    Input Parameters:
        d (any): Parsed date value or nested list of date values.

    Returns:
        list: Flat list of date entries.
    """
    if isinstance(d, list):
        flat = []
        for item in d:
            if isinstance(item, list):
                flat.extend(flatten_dates(item))
            else:
                flat.append(item)
        return flat
    return [d]


def parse_args():
    """
    Purpose:
        Parses command-line arguments controlling dataset selection, pipeline
        steps, parallel workers, file handling, and logging.

    Input Parameters:
        None

    Returns:
        argparse.Namespace: Parsed CLI argument namespace.
    """
    parser = argparse.ArgumentParser(description="Processing Execution Script for SatProcessing Pipelines")

    # 🎯 Primary Configuration
    parser.add_argument("--dataset", type=str, required=True, help="Main dataset to process (e.g., OCCCI, GLOBCOLOUR, ACSPO)")
    parser.add_argument("--map_subset", type=str, default=None, help="Subset region (default: NWA)")
    parser.add_argument("--daterange", type=str, help="Flexible date input. Examples: '2025', \"['2025', '2026']\", \"['20250101', '20250131']\"")

    # 🎯 Execution Steps (Toggle which pipelines to run)
    parser.add_argument("--run_psc", action="store_true", help="Run the Phytoplankton Size Class pipeline")
    parser.add_argument("--run_pp", action="store_true", help="Run the Primary Productivity pipeline")
    parser.add_argument("--run_stats", action="store_true", help="Run the Statistics pipeline")
    parser.add_argument("--run_anom", action="store_true", help="Run the Anomaly pipeline")
    parser.add_argument("--run_globcolour", action="store_true", help="Run the GlobColour Preprocessing pipeline")
    parser.add_argument("--run_extract", action="store_true", help="Run the Regional Data Extraction pipeline")
    parser.add_argument("--run_annual_pp", action="store_true", help="Run the Annual Primary Productivity Calculation pipeline")
    parser.add_argument("--run_phytobloom", action="store_true", help="Run the Phytoplankton Bloom Detection pipeline")

    # 🎯 Pipeline Specific Arguments
    parser.add_argument("--sst_dataset", type=str, help="SST dataset required for PSC and PP (e.g., CORALSST, ACSPO)")
    parser.add_argument("--par_dataset", type=str, help="PAR dataset required for PP (e.g., GLOBCOLOUR)")

    # 🎯 Separated Stats and Anomaly Targets
    parser.add_argument("--stat_prods", type=str, nargs='+', default=None, help="Products to run for Statistics")
    parser.add_argument("--stat_periods", type=str, nargs='+', default=None, help="Periods for Statistics")
    parser.add_argument("--anom_prods", type=str, nargs='+', default=None, help="Products to run for Anomalies")
    parser.add_argument("--anom_periods", type=str, nargs='+', default=None, help="Periods for Anomalies")

    # 🎯 Extraction Specific Arguments
    parser.add_argument("--extract_prods", type=str, nargs='+', default=None, help="Products to run for Extraction")
    parser.add_argument("--extract_periods", type=str, nargs='+', default=None, help="Periods for Extraction")
    parser.add_argument("--extract_shapefile", type=str, default=None, help="Shapefile name to extract")
    parser.add_argument("--extract_stat_type", type=str, default=None, help="Target statistic type (e.g., mean, median)")
    parser.add_argument("--extract_data_type", type=str, nargs='+', default=None, help="Target data type (e.g., STATS, ANOM)")

    # 🎯 Phytobloom Specific Arguments
    parser.add_argument("--bloom_regions", type=str, nargs='+', default=None, help="Region(s) for Phytoblooms (defaults to --extract_shapefile if provided)")
    parser.add_argument("--bloom_periods", type=str, nargs='+', default=None, help="Periods for Phytoblooms (default: D7)")
    parser.add_argument("--bloom_var_name", type=str, default="CHL_Median", help="Target CHL column for Phytoblooms (default: CHL_Median)")
    parser.add_argument("--bloom_thld", type=float, default=0.1, help="Fractional threshold above annual median (default: 0.1)")
    parser.add_argument("--bloom_year_range", type=int, nargs=2, default=None, metavar=("START_YEAR", "END_YEAR"), help="Optional year range for annual bloom metrics (e.g., 1998 2025)")

    # 🎯 GlobColour Download & Preprocessing Arguments
    parser.add_argument("--globcolour_prods", type=str, nargs='+', default=None, help="Products to run for GlobColour download/processing")
    parser.add_argument("--no_download", action="store_true", help="Skip the GlobColour FTP download step and process local files only")
    parser.add_argument("--globcolour_years", type=int, nargs='+', default=None, help="Specific year(s) to download for GlobColour (overrides default recent)")
    parser.add_argument("--globcolour_binned", action="store_true", help="Download L3b binned files instead of L3m mapped files")
    parser.add_argument("--limit_rate", type=str, default=None, help="Limit curl download speed (e.g., 500k, 1M)")
    parser.add_argument("--dry_run", action="store_true", help="Simulate GlobColour download and preprocessing without writing to disk")

    # 🎯 File Handling
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing outputs")
    parser.add_argument("--delete_corrupt", action="store_true", help="Delete identified corrupt source files")
    parser.add_argument("--verify_existing", action=argparse.BooleanOptionalAction, default=True, help="If false, engages Fast Mode for Stats/Anomalies by trusting mtime.")

    # 🎯 Hardware and Logging
    parser.add_argument("--parallel_runs", type=int, default=4, help="Number of parallel workers for parallel steps (default: 4)")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging")
    parser.add_argument("--logfile", nargs='?', const="auto", default=None, help="Generate logfiles for all executed steps")

    args = parser.parse_args()

    # Evaluate daterange using AST
    if args.daterange:
        try:
            parsed = ast.literal_eval(args.daterange)
            args.daterange = flatten_dates(parsed)
        except Exception:
            args.daterange = [args.daterange]

    return args


# --- MAIN EXECUTION ---

if __name__ == "__main__":
    # Force multiprocessing to 'spawn' instead of 'fork' to prevent HDF5 core dumps
    try:
        multiprocessing.set_start_method('spawn')
    except RuntimeError:
        pass  # Catch if it's already been set

    args = parse_args()

    python_exe = sys.executable
    script_dir = Path(__file__).resolve().parent

    # Ensure at least one step was selected
    if not any([args.run_globcolour, args.run_psc, args.run_pp, args.run_stats, args.run_anom, args.run_extract, args.run_annual_pp, args.run_phytobloom]):
        print("⚠️ No execution steps selected! Use --run_globcolour, --run_psc, --run_pp, --run_stats, --run_anom, --run_extract, --run_annual_pp, and/or --run_phytobloom.")
        sys.exit(1)

    core_info = get_available_cores()
    step_metrics = []
    pipeline_start = time.perf_counter()

    print(f"\n{'*'*80}")
    print(f"🌟 PROCESSING PIPELINE INITIALIZED FOR DATASET: {args.dataset.upper()}")
    print(f"🖥️  Host: {socket.gethostname()} | Available Cores: {core_info['available_cores']} | Requested Workers: {args.parallel_runs}")
    print(f"{'*'*80}")

    try:
        # ==========================================
        # 1. GLOBCOLOUR PREPROCESSING
        # ==========================================
        if args.run_globcolour:
            if args.dataset.upper() != "GLOBCOLOUR":
                print("⚠️ Skipping GlobColour download/preprocessing because the target dataset is not GLOBCOLOUR.")
            else:
                cmd = [
                    python_exe, str(script_dir / "globcolour_pipeline.py"),
                    "--parallel_runs", str(args.parallel_runs)
                ]
                if args.map_subset: cmd.extend(["--map_subset", args.map_subset])
                if args.globcolour_prods: cmd.extend(["--prods"] + args.globcolour_prods)
                if args.no_download: cmd.append("--no_download")
                if args.globcolour_binned: cmd.append("--binned")
                if args.limit_rate: cmd.extend(["--limit_rate", args.limit_rate])
                if args.dry_run: cmd.append("--dry_run")
                if args.overwrite: cmd.append("--overwrite")
                if args.delete_corrupt: cmd.append("--delete_corrupt")
                if args.verbose: cmd.append("--verbose")
                if args.logfile: cmd.extend(["--logfile", "auto"])

                # Route year/date overrides (if neither is passed, globcolour_pipeline.py defaults to recent=True)
                if args.globcolour_years:
                    cmd.extend(["--years"] + [str(y) for y in args.globcolour_years])
                elif args.daterange:
                    dr_strs = [str(d).strip() for d in args.daterange]
                    if all(len(d) == 4 and d.isdigit() for d in dr_strs):
                        cmd.extend(["--years"] + dr_strs)
                    elif len(dr_strs) == 2:
                        cmd.extend(["--daterange", dr_strs[0], dr_strs[1]])

                run_command(cmd, "GlobColour Download & Preprocessing", cores_used=args.parallel_runs, step_metrics=step_metrics)

        # ==========================================
        # 2. PHYTOPLANKTON SIZE CLASS (PSC)
        # ==========================================
        if args.run_psc:
            cmd = [
                python_exe, str(script_dir / "psc_pipeline.py"),
                "--chl_dataset", args.dataset,
                "--parallel_runs", str(args.parallel_runs)
            ]
            if args.map_subset: cmd.extend(["--map_subset", args.map_subset])
            if args.sst_dataset: cmd.extend(["--sst_dataset", args.sst_dataset])
            if args.daterange: cmd.extend(["--daterange", str(args.daterange)])
            if args.verbose: cmd.append("--verbose")
            if args.logfile: cmd.extend(["--logfile", "auto"])

            run_command(cmd, "Phytoplankton Size Class (PSC)", cores_used=args.parallel_runs, step_metrics=step_metrics)

        # ==========================================
        # 3. PRIMARY PRODUCTIVITY (PP)
        # ==========================================
        if args.run_pp:
            cmd = [
                python_exe, str(script_dir / "pp_pipeline.py"),
                "--chl_dataset", args.dataset,
                "--parallel_runs", str(args.parallel_runs)
            ]
            if args.map_subset: cmd.extend(["--map_subset", args.map_subset])
            if args.sst_dataset: cmd.extend(["--sst_dataset", args.sst_dataset])
            if args.par_dataset: cmd.extend(["--par_dataset", args.par_dataset])
            if args.daterange: cmd.extend(["--daterange", str(args.daterange)])
            if args.verbose: cmd.append("--verbose")
            if args.logfile: cmd.extend(["--logfile", "auto"])

            run_command(cmd, "Primary Productivity (PP)", cores_used=args.parallel_runs, step_metrics=step_metrics)

        # ==========================================
        # 4. STATISTICS
        # ==========================================
        if args.run_stats:
            cmd = [
                python_exe, str(script_dir / "stats_pipeline.py"),
                "--dataset", args.dataset,
                "--parallel_runs", str(args.parallel_runs)
            ]
            if args.map_subset: cmd.extend(["--map_subset", args.map_subset])
            if args.stat_prods: cmd.extend(["--prods"] + args.stat_prods)
            if args.stat_periods: cmd.extend(["--periods"] + args.stat_periods)
            if not args.verify_existing: cmd.append("--no-verify_existing")
            if args.verbose: cmd.append("--verbose")
            if args.logfile: cmd.extend(["--logfile", "auto"])

            run_command(cmd, "Statistics", cores_used=args.parallel_runs, step_metrics=step_metrics)

        # ==========================================
        # 5. ANOMALIES
        # ==========================================
        if args.run_anom:
            cmd = [
                python_exe, str(script_dir / "anomaly_pipeline.py"),
                "--dataset", args.dataset,
                "--parallel_runs", str(args.parallel_runs)
            ]
            if args.map_subset: cmd.extend(["--map_subset", args.map_subset])
            if args.anom_prods: cmd.extend(["--prods"] + args.anom_prods)
            if args.anom_periods: cmd.extend(["--periods"] + args.anom_periods)
            if not args.verify_existing: cmd.append("--no-verify_existing")
            if args.verbose: cmd.append("--verbose")
            if args.logfile: cmd.extend(["--logfile", "auto"])

            run_command(cmd, "Anomalies", cores_used=args.parallel_runs, step_metrics=step_metrics)

        # ==========================================
        # 6. DATA EXTRACTION
        # ==========================================
        if args.run_extract:
            if not args.extract_shapefile:
                print("⚠️ Skipping Data Extraction: A --shapefile must be provided.")
            else:
                cmd = [
                    python_exe, str(script_dir / "extraction_pipeline.py"),
                    "--dataset", args.dataset,
                    "--shapefile", args.extract_shapefile,
                    "--parallel_runs", str(args.parallel_runs)
                ]
                if args.map_subset: cmd.extend(["--map_subset", args.map_subset])
                if args.extract_prods: cmd.extend(["--prods"] + args.extract_prods)
                if args.extract_periods: cmd.extend(["--periods"] + args.extract_periods)
                if args.extract_stat_type: cmd.extend(["--stat_type", args.extract_stat_type])
                if args.extract_data_type:
                    cmd.append("--data_type")
                    cmd.extend(args.extract_data_type)

                if args.verbose: cmd.append("--verbose")
                if args.logfile: cmd.extend(["--logfile", "auto"])

                run_command(cmd, "Data Extraction", cores_used=args.parallel_runs, step_metrics=step_metrics)

        # ==============================================================================
        # 7. ANNUAL PRIMARY PRODUCTIVITY (ANNUAL PP)
        # ==============================================================================
        if args.run_annual_pp:
            cmd = [
                python_exe, str(script_dir / "annualpp_pipeline.py"),
                "--dataset", args.dataset,
                "--parallel_runs", str(args.parallel_runs)
            ]
            if args.map_subset: cmd.extend(["--map_subset", args.map_subset])
            if args.overwrite: cmd.append("--overwrite")
            if args.verbose: cmd.append("--verbose")
            if args.logfile: cmd.extend(["--logfile", "auto" if args.logfile is True else args.logfile])

            # Safely cast the list back to a string for the downstream parser
            if args.daterange:
                cmd.extend(["--daterange", str(args.daterange)])

            run_command(cmd, "Annual Primary Productivity (Annual PP)", cores_used=args.parallel_runs, step_metrics=step_metrics)

        # ==============================================================================
        # 8. PHYTOPLANKTON BLOOMS
        # ==============================================================================
        if args.run_phytobloom:
            bloom_regions = args.bloom_regions or ([args.extract_shapefile] if args.extract_shapefile else None)

            if not bloom_regions:
                print("⚠️ Skipping Phytoplankton Blooms: Provide --bloom_regions (or --extract_shapefile).")
            else:
                cmd = [
                    python_exe, str(script_dir / "phytobloom_pipeline.py"),
                    "--dataset", args.dataset,
                    "--regions", *bloom_regions,
                    "--var_name", args.bloom_var_name,
                    "--thld", str(args.bloom_thld),
                ]
                if args.bloom_periods: cmd.extend(["--periods"] + args.bloom_periods)
                if args.bloom_year_range: cmd.extend(["--year_range", str(args.bloom_year_range[0]), str(args.bloom_year_range[1])])
                if args.overwrite: cmd.append("--overwrite")
                if args.verbose: cmd.append("--verbose")
                if args.logfile: cmd.extend(["--logfile", "auto"])

                run_command(cmd, "Phytoplankton Blooms", cores_used=1, step_metrics=step_metrics)

        print(f"{'*'*80}")
        print("🎉 ALL REQUESTED PROCESSING PIPELINE STEPS COMPLETED SUCCESSFULLY!")
        print(f"{'*'*80}")

    finally:
        total_elapsed = time.perf_counter() - pipeline_start
        print_performance_summary(step_metrics, total_elapsed, args.dataset, core_info)

# Examples
# 1. The Full Suite (Derived Products + Aggregations)
# python3 satdata_processing_pipeline.py --dataset OCCCI --sst_dataset CORALSST --par_dataset MODIS_PAR --run_psc --run_pp --run_stats --run_anom --logfile
#
# 2. Stats and Anomalies Only (Physical Datasets)
# python3 satdata_processing_pipeline.py --dataset ACSPO --stat_prods SST --stat_periods D8 M A --anom_prods SST --anom_periods W M --map_subset NWA --run_stats --run_anom --parallel_runs 6 --logfile
#
# 3. Benchmark GlobColour + PP on GCP vs. Server
# python3 satdata_processing_pipeline.py --dataset GLOBCOLOUR --sst_dataset ACSPONRT --par_dataset GLOBCOLOUR --run_globcolour --run_pp --parallel_runs 4