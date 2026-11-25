# phytobloom_pipeline.py
import argparse
from utilities import run_phytobloom_pipeline


def parse_args():
    parser = argparse.ArgumentParser(description="CLI Wrapper for Phytoplankton Bloom Detection Pipeline")

    parser.add_argument("--dataset", type=str, default="OCCCI", help="Dataset name (default: OCCCI)")
    parser.add_argument("--regions", type=str, nargs='+', required=True, help="Region/shapefile name(s) (e.g., NES_EPU_NOESTUARIES NES_5REGIONS)")
    parser.add_argument("--periods", type=str, nargs='+', default=["D7"], help="Input timeseries period(s) (default: D7)")
    parser.add_argument("--prod", type=str, default="CHL", help="Source chlorophyll product (default: CHL)")
    parser.add_argument("--var_name", type=str, default="CHL_Median", help="Target CHL column (default: CHL_Median)")
    parser.add_argument("--thld", type=float, default=0.1, help="Fractional threshold above annual median (default: 0.1)")
    parser.add_argument("--year_range", type=int, nargs=2, default=None, metavar=("START_YEAR", "END_YEAR"), help="Optional inclusive year range for annual metrics (e.g., 1998 2025)")

    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing bloom outputs")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging")
    parser.add_argument("--debug", action="store_true", help="Print full tracebacks on error")
    parser.add_argument("--logfile", nargs='?', const="auto", default=None, help="Logfile path or 'auto'")

    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    year_range = tuple(args.year_range) if args.year_range else None

    run_phytobloom_pipeline(
        regions=args.regions,
        datasets=args.dataset,
        periods=args.periods,
        prod=args.prod,
        var_name=args.var_name,
        thld=args.thld,
        year_range=year_range,
        overwrite=args.overwrite,
        logfile=args.logfile,
        verbose=args.verbose,
        debug=args.debug,
    )