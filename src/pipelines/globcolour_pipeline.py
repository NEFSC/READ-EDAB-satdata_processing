import argparse
import sys
import traceback
from pathlib import Path
import multiprocessing
from datetime import datetime

from utilities import run_globcolour_dataset

def parse_args():
    parser = argparse.ArgumentParser(description="Run the GLOBCOLOUR preprocessing pipeline")
    parser.add_argument("--prods", type=str, nargs='+', default=None, help="Specific products to process (e.g. CHL PAR)")
    parser.add_argument("--map_subset", type=str, default="NWA", help="Name of the map_region (e.g. NES, NWA) to subset the data to.")
    parser.add_argument("--parallel_runs", type=int, default=1, help="Number of jobs to run in parallel") 
    parser.add_argument("--verbose", action="store_true", help="Include detailed debugging steps in the output.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite the output files if they already exist.")
    parser.add_argument("--delete_corrupt", action="store_true", help="Delete identified corrupt source files")
    parser.add_argument("--logfile", nargs='?', const="auto", default=None, 
                        help="Path to log file. Use flag without a path to autogenerate.")

    # --- Download options (defaults to downloading recent mapped files) ---
    parser.add_argument("--no_download", action="store_true", help="Skip the FTP download step and process local files only.")
    parser.add_argument("--years", type=int, nargs="+", default=None, help="Specific year(s) to download (overrides default --recent).")
    parser.add_argument("--daterange", type=str, nargs=2, metavar=("START", "END"), default=None, help="Date range to download (YYYYMMDD or YYYY-MM-DD, overrides default --recent).")
    parser.add_argument("--binned", action="store_true", help="Download L3b binned files instead of L3m mapped files.")
    parser.add_argument("--limit_rate", type=str, default=None, help="Limit curl download speed (e.g. 500k, 1M).")
    parser.add_argument("--dry_run", action="store_true", help="Simulate downloads and processing without writing to disk.")

    return parser.parse_args()


if __name__ == "__main__":
   # Force multiprocessing to 'spawn' instead of 'fork' to prevent HDF5 core dumps
    try:
        multiprocessing.set_start_method('spawn')
    except RuntimeError:
        pass  # Catch if it's already been set

    args = parse_args()
    
    # Default to recent=True unless --years or --daterange is explicitly provided
    use_recent = (args.years is None) and (args.daterange is None)

    download_kwargs = {
        "recent": use_recent,
        "years": args.years,
        "daterange": args.daterange,
        "get_mapped": not args.binned,
        "limit_rate": args.limit_rate,
    }

    run_globcolour_dataset(
        prods=args.prods,
        map_subset=args.map_subset,
        parallel_runs=args.parallel_runs,
        overwrite=args.overwrite,
        delete_corrupt=args.delete_corrupt,
        logfile=args.logfile,
        verbose=True,
        debug=args.verbose,
        dry_run=args.dry_run,
        download=not args.no_download,
        download_kwargs=download_kwargs,
    )
        

# Examples
# Standard
    # python3 globcolour_pipeline.py --map_subset NWA
# With detailed logfile and overwrite set
    # python3 globcolour_pipeline.py --map_subset NWA --verbose --overwrite