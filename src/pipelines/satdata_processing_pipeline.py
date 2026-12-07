# satdata_processing_pipeline.py
import argparse
import sys
import subprocess
import ast
from pathlib import Path
from datetime import datetime

def run_command(cmd, step_name):
    """
    Executes a shell command via subprocess and checks for errors.
    """
    print(f"\n{'='*80}")
    print(f"🚀 STARTING PROCESSING STEP: {step_name.upper()} at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    safe_cmd = [str(x) for x in cmd if x is not None]
    print(f"💻 Command: {' '.join(safe_cmd)}")
    print(f"{'='*80}\n")
    
    # Run the process and stream output directly to the terminal
    result = subprocess.run(safe_cmd)
    
    if result.returncode != 0:
        print(f"\n❌ CRITICAL FAILURE IN STEP: {step_name.upper()}")
        print("Processing pipeline halted.")
        sys.exit(result.returncode)
        
    print(f"\n✅ PROCESSING STEP COMPLETED: {step_name.upper()}\n")

def flatten_dates(d):
    # Flatten nested lists like [[1997]] → [1997]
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
    parser.add_argument("--parallel_runs", type=int, default=4, help="Number of parallel workers for Stats/Anomalies (default: 4)")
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

if __name__ == "__main__":
# Force multiprocessing to 'spawn' instead of 'fork' to prevent HDF5 core dumps
    import multiprocessing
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

    print(f"\n{'*'*80}")
    print(f"🌟 PROCESSING PIPELINE INITIALIZED FOR DATASET: {args.dataset.upper()}")
    print(f"{'*'*80}")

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

            run_command(cmd, "GlobColour Download & Preprocessing")
    
    # ==========================================
    # 1. PHYTOPLANKTON SIZE CLASS (PSC)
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
            
        run_command(cmd, "Phytoplankton Size Class (PSC)")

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
            
        run_command(cmd, "Primary Productivity (PP)")

    # ==========================================
    # 4. STATISTICS
    # ==========================================
    if args.run_stats:
        cmd = [
            python_exe, str(script_dir / "stats_pipeline.py"),
            "--dataset", args.dataset,
            "--parallel_runs", str(args.parallel_runs)
        ]
        # Only append if provided
        if args.map_subset: cmd.extend(["--map_subset", args.map_subset])
        if args.stat_prods: cmd.extend(["--prods"] + args.stat_prods)
        if args.stat_periods: cmd.extend(["--periods"] + args.stat_periods)
        if not args.verify_existing: cmd.append("--no-verify_existing")
        if args.verbose: cmd.append("--verbose")
        if args.logfile: cmd.extend(["--logfile", "auto"])
            
        run_command(cmd, "Statistics")

    # ==========================================
    # 5. ANOMALIES
    # ==========================================
    if args.run_anom:
        cmd = [
            python_exe, str(script_dir / "anomaly_pipeline.py"),
            "--dataset", args.dataset,
            "--parallel_runs", str(args.parallel_runs)
        ]
        # Only append if provided
        if args.map_subset: cmd.extend(["--map_subset", args.map_subset])
        if args.anom_prods: cmd.extend(["--prods"] + args.anom_prods)
        if args.anom_periods: cmd.extend(["--periods"] + args.anom_periods)
        if not args.verify_existing: cmd.append("--no-verify_existing")
        if args.verbose: cmd.append("--verbose")
        if args.logfile: cmd.extend(["--logfile", "auto"])
            
        run_command(cmd, "Anomalies")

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
                
            run_command(cmd, "Data Extraction")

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
        if args.parallel_runs: cmd.extend(["--parallel_runs", str(args.parallel_runs)])
        if args.overwrite: cmd.append("--overwrite")
        if args.verbose: cmd.append("--verbose")
        if args.logfile: cmd.extend(["--logfile", "auto" if args.logfile is True else args.logfile])
        
        # Safely cast the list back to a string for the downstream parser
        if args.daterange: 
            cmd.extend(["--daterange", str(args.daterange)])

        print(f"💻 Command: {' '.join(cmd)}\n{'='*80}\n")
        
        try:
            subprocess.run(cmd, check=True)
        except subprocess.CalledProcessError:
            print(f"\n❌ Pipeline failed during ANNUAL PRIMARY PRODUCTIVITY step. Halting execution.")
            sys.exit(1)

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

            run_command(cmd, "Phytoplankton Blooms")

    print(f"{'*'*80}")
    print(f"🎉 ALL REQUESTED PROCESSING PIPELINE STEPS COMPLETED SUCCESSFULLY!")
    print(f"{'*'*80}\n")

# Examples 
# 1. The Full Suite (Derived Products + Aggregations)
# python3 satdata_processing_pipeline.py --dataset OCCCI --sst_dataset CORALSST --par_dataset MODIS_PAR --run_psc --run_pp --run_stats --run_anom --logfile
# 
# 2. Stats and Anomalies Only (Physical Datasets
# python3 satdata_processing_pipeline.py --dataset ACSPO --stat_prods SST --stat_periods D8 M A --anom_prods SST --anom_periods W M --map_subset NWA --run_stats --run_anom --parallel_runs 6 --logfile
#
# 3. Derived Daily Products Only (Batch Processing)
# python3 satdata_processing_pipeline.py --dataset GLOBCOLOUR --sst_dataset ACSPONRT --par_dataset MODIS_PAR --map_subset NES --run_psc --run_pp --batch_size 6 --logfile
#
# 4. Targeted Debugging Run
# python3 satdata_processing_pipeline.py --dataset OCCCI --prods PPD --periods A --run_stats --run_anom --verbose --logfile