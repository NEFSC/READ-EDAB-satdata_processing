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
    return parser.parse_args()


if __name__ == "__main__":
   # Force multiprocessing to 'spawn' instead of 'fork' to prevent HDF5 core dumps
    try:
        multiprocessing.set_start_method('spawn')
    except RuntimeError:
        pass  # Catch if it's already been set

    args = parse_args()
    
    run_globcolour_dataset(
        prods=args.prods,
        map_subset=args.map_subset, 
        parallel_runs=args.parallel_runs,
        overwrite=args.overwrite, 
        delete_corrupt=args.delete_corrupt,
        verbose=True,
        debug=args.verbose, 
        dry_run=False  
    )
        

# Examples
# Standard
    # python3 globcolour_pipeline.py --map_subset NWA
# With detailed logfile and overwrite set
    # python3 globcolour_pipeline.py --map_subset NWA --verbose --overwrite