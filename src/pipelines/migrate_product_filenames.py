# migrate_product_filenames.py
import os
import re
import sys
import argparse
from pathlib import Path
from datetime import datetime
import netCDF4 as nc

# Default known map_subset tokens (extend via --map_subsets if needed)
DEFAULT_MAP_SUBSETS = ["NWA", "NES", "GLOBAL"]

# Matches any .nc filename token inside a NetCDF string attribute
NC_FILENAME_RE = re.compile(r'(?<![A-Za-z0-9_.-])([A-Za-z0-9_]+(?:-[A-Za-z0-9_.]+)+\.nc)(?![A-Za-z0-9_.-])')


def convert_old_filename(filename, map_subsets=DEFAULT_MAP_SUBSETS):
    """
    Checks if `filename` uses the old convention where `map_subset` appears
    after index 1 (e.g., M_202308-ACSPO-SST-NWA-STATS.nc) and returns the new
    filename (M_202308-NWA-ACSPO-SST-STATS.nc).

    Returns:
        str or None: New filename if a change is needed, otherwise None.
    """
    if not filename.endswith(".nc"):
        return None

    stem = filename[:-3]
    parts = stem.split("-")
    if len(parts) < 4:
        return None

    subset_set = {s.upper() for s in map_subsets}

    # Already in the new format (map_subset is right after the period token)
    if parts[1].upper() in subset_set:
        return None

    # Look for a map_subset token later in the filename (index >= 2)
    for idx in range(2, len(parts)):
        if parts[idx].upper() in subset_set:
            subset_token = parts.pop(idx)
            parts.insert(1, subset_token)
            return "-".join(parts) + ".nc"

    return None


def rewrite_filenames_in_text(text, map_subsets=DEFAULT_MAP_SUBSETS):
    """
    Finds any old-format .nc filenames inside a metadata string and replaces
    them with the new format. Returns (new_text, num_replacements).
    """
    replacements = 0

    def _replace(match):
        nonlocal replacements
        old_name = match.group(1)
        new_name = convert_old_filename(old_name, map_subsets=map_subsets)
        if new_name:
            replacements += 1
            return new_name
        return old_name

    new_text = NC_FILENAME_RE.sub(_replace, text)
    return new_text, replacements


def update_nc_metadata(filepath, map_subsets=DEFAULT_MAP_SUBSETS, execute=False,
                       preserve_mtime=True, verbose=False):
    """
    Inspects global string attributes of a NetCDF file and updates any embedded
    old-format product filenames (e.g., in input_files, source_files, history).

    Returns:
        int: Total number of filename references updated in global attributes.
    """
    stat_before = os.stat(filepath)
    total_updates = 0
    pending_attrs = {}

    mode = "r+" if execute else "r"
    with nc.Dataset(filepath, mode) as ds:
        for attr_name in ds.ncattrs():
            val = ds.getncattr(attr_name)
            if isinstance(val, str):
                new_val, n_rep = rewrite_filenames_in_text(val, map_subsets=map_subsets)
                if n_rep > 0:
                    total_updates += n_rep
                    pending_attrs[attr_name] = new_val
                    if verbose:
                        print(f"      📝 Attr '{attr_name}': {n_rep} filename(s) to update")

        if execute and pending_attrs:
            for attr_name, new_val in pending_attrs.items():
                ds.setncattr(attr_name, new_val)

    if execute and pending_attrs and preserve_mtime:
        os.utime(filepath, (stat_before.st_atime, stat_before.st_mtime))

    return total_updates

def resolve_target_subdirs(pdir, subdirs=None):
    """
    Returns a sorted list of subdirectories to scan inside a PRODUCTS directory.
    - If `subdirs` is provided (e.g., ['CHL', 'NWA/CHL/M']), resolves them
      relative to `pdir`.
    - If `subdirs` is None, returns all immediate subdirectories of `pdir`.
    """
    if subdirs:
        targets = []
        for s in subdirs:
            candidate = pdir / s
            if candidate.is_dir():
                targets.append(candidate)
            else:
                print(f"  ⚠️ Subdirectory not found under {pdir.name}: '{s}' (skipping)")
        return sorted(set(targets))

    return sorted(p for p in pdir.iterdir() if p.is_dir())

def find_products_dirs(base_dir, datasets=None):
    """
    Finds `PRODUCTS` directories under `base_dir` without crawling inside
    data-heavy folders (PRODUCTS, SOURCE, etc.) or unrelated datasets.
    """
    base_path = Path(base_dir)
    if base_path.name.upper() == "PRODUCTS":
        return [base_path]

    ds_filter = {d.upper() for d in datasets} if datasets else None
    found = []

    # Fast path: check direct <base_dir>/<DATASET>/PRODUCTS first
    if ds_filter:
        for entry in base_path.iterdir():
            if entry.is_dir() and entry.name.upper() in ds_filter:
                candidate = entry / "PRODUCTS"
                if candidate.is_dir():
                    found.append(candidate)
        if found:
            return sorted(found)

    # Fallback: shallow pruned walk (never descends into PRODUCTS, SOURCE, etc.)
    skip_dirs = {"SOURCE", "EXTRACTED_DATA", "LOGS", "FIGURES"}
    for root, dirs, _ in os.walk(base_path):
        root_path = Path(root)
        matched_products = [d for d in dirs if d.upper() == "PRODUCTS"]

        if matched_products:
            for d in matched_products:
                p = root_path / d
                if not ds_filter or (ds_filter & {part.upper() for part in p.parts}):
                    found.append(p)
            # Don't descend into PRODUCTS or sibling data folders
            dirs[:] = [d for d in dirs if d.upper() not in ({"PRODUCTS"} | skip_dirs)]
        else:
            dirs[:] = [d for d in dirs if d.upper() not in skip_dirs]

    return sorted(found)

def find_nc_files_fast(directory):
    """Faster alternative to Path.rglob('*.nc') for directories with 10,000+ files."""
    nc_files = []
    for root, _, files in os.walk(directory):
        for fname in files:
            if fname.endswith(".nc"):
                nc_files.append(Path(root) / fname)
    nc_files.sort()
    return nc_files

def migrate_products(base_dir, datasets=None, subdirs=None,
                     map_subsets=DEFAULT_MAP_SUBSETS,
                     preserve_mtime=True, delete_duplicate=False,
                     execute=False, verbose=False):
    products_dirs = find_products_dirs(base_dir, datasets=datasets)
    if not products_dirs:
        print(f"⚠️ No PRODUCTS directories found under: {base_dir}")
        return

    mode_label = "EXECUTE (LIVE CHANGES)" if execute else "DRY RUN (PREVIEW ONLY)"
    print("=" * 80)
    print(f"🔧 PRODUCT FILENAME MIGRATION — {mode_label}")
    print(f"📂 Base Dir:     {base_dir}")
    print(f"🗺️ Map Subsets:  {', '.join(map_subsets)}")
    print(f"📁 Target Dirs:  {len(products_dirs)}")
    if subdirs:
        print(f"🎯 Subdirs:      {', '.join(subdirs)}")
    print("=" * 80)

    stats = {
        "scanned": 0,
        "renamed": 0,
        "already_new": 0,
        "collisions": 0,
        "duplicates_deleted": 0,
        "meta_files_updated": 0,
        "meta_refs_updated": 0,
        "errors": 0,
    }

    for pdir in products_dirs:
        print(f"\n📁 PRODUCTS Dir: {pdir}")
        target_subdirs = resolve_target_subdirs(pdir, subdirs=subdirs)

        # Build list of (label, list_of_nc_paths) to scan
        scan_groups = []
        if not subdirs:
            top_level_ncs = sorted(pdir.glob("*.nc"))
            if top_level_ncs:
                scan_groups.append(("(root)", top_level_ncs))

        for sdir in target_subdirs:
            rel_label = str(sdir.relative_to(pdir))
            scan_groups.append((rel_label, find_nc_files_fast(sdir)))

        if not scan_groups:
            print("  ℹ️ No matching subdirectories or .nc files to scan.")
            continue

        for rel_label, nc_files in scan_groups:
            # --- PASS 1: Fast in-memory filename triage ---
            to_rename = []
            already_new_count = 0
            for nc_path in nc_files:
                new_name = convert_old_filename(nc_path.name, map_subsets=map_subsets)
                if new_name:
                    to_rename.append((nc_path, new_name))
                else:
                    already_new_count += 1

            stats["scanned"] += len(nc_files)
            stats["already_new"] += already_new_count
            print(f"  📂 Subdir: {rel_label} ({len(nc_files)} total | {len(to_rename)} to update)")

            # Fast exit: nothing in this subdirectory needs renaming or metadata updates
            if not to_rename:
                continue

            # --- PASS 2: Rename (or delete duplicates) ---
            meta_targets = []
            for nc_path, new_name in to_rename:
                old_name = nc_path.name
                new_path = nc_path.with_name(new_name)

                if new_path.exists():
                    if delete_duplicate:
                        if execute:
                            try:
                                nc_path.unlink()
                                stats["duplicates_deleted"] += 1
                                print(f"    🗑️ DELETED DUPLICATE: {old_name} (target exists: {new_name})")
                            except Exception as e:
                                stats["errors"] += 1
                                print(f"    ❌ Failed to delete duplicate {old_name}: {e}")
                        else:
                            stats["duplicates_deleted"] += 1
                            print(f"    [DRY-RUN] DELETE DUPLICATE: {old_name} (target exists: {new_name})")
                    else:
                        stats["collisions"] += 1
                        print(f"    ⚠️ COLLISION (target exists, skipping): {old_name} -> {new_name}")
                    continue

                stats["renamed"] += 1
                if verbose or not execute:
                    prefix = "    ✅ RENAME:" if execute else "    [DRY-RUN] RENAME:"
                    print(f"{prefix} {old_name}  -->  {new_name}")

                if execute:
                    try:
                        nc_path.rename(new_path)
                        meta_targets.append(new_path)
                    except Exception as e:
                        stats["errors"] += 1
                        print(f"    ❌ Rename failed for {old_name}: {e}")
                else:
                    meta_targets.append(nc_path)

            # --- PASS 3: Always update metadata on renamed files ---
            for target_path in meta_targets:
                try:
                    n_refs = update_nc_metadata(
                        target_path,
                        map_subsets=map_subsets,
                        execute=execute,
                        preserve_mtime=preserve_mtime,
                        verbose=verbose,
                    )
                    if n_refs > 0:
                        stats["meta_files_updated"] += 1
                        stats["meta_refs_updated"] += n_refs
                        if not verbose:
                            prefix = "    📝 META UPDATED:" if execute else "    [DRY-RUN] META UPDATE:"
                            print(f"{prefix} {target_path.name} ({n_refs} ref(s))")
                except Exception as e:
                    stats["errors"] += 1
                    print(f"    ❌ Metadata error in {target_path.name}: {e}")

    # Final Summary
    print("\n" + "=" * 80)
    print(f"🏁 MIGRATION SUMMARY ({mode_label})")
    print("=" * 80)
    print(f"🔍 Files scanned:             {stats['scanned']}")
    print(f"🔄 Files renamed:             {stats['renamed']}")
    print(f"✅ Already new/unchanged:     {stats['already_new']}")
    print(f"⚠️ Collisions skipped:        {stats['collisions']}")
    print(f"🗑️ Duplicates deleted:        {stats['duplicates_deleted']}")
    print(f"📝 Files w/ metadata updates: {stats['meta_files_updated']} ({stats['meta_refs_updated']} total filename refs)")
    print(f"❌ Errors:                    {stats['errors']}")
    if not execute:
        print("\n💡 This was a DRY RUN. Re-run with --execute to apply these changes.")
    print("=" * 80)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Rename old-format product NetCDF files and update embedded metadata references."
    )
    parser.add_argument(
        "--base_dir", type=str, required=True,
        help="Root DATASETS directory (or a specific dataset/PRODUCTS directory)."
    )
    parser.add_argument(
        "--datasets", type=str, nargs="+", default=None,
        help="Optional dataset name(s) to filter (e.g., OCCCI ACSPO GLOBCOLOUR)."
    )
    parser.add_argument(
        "--map_subsets", type=str, nargs="+", default=DEFAULT_MAP_SUBSETS,
        help="Known map_subset tokens to move to position 2 (default: NWA NES GLOBAL)."
    )
    parser.add_argument(
        "--subdirs", type=str, nargs="+", default=None,
        help="Optional subdirectory path(s) relative to PRODUCTS to scan (e.g., CHL SST/M). If omitted, scans all subdirectories."
    )
    parser.add_argument(
        "--delete_duplicate", action="store_true",
        help="If a target filename already exists (collision), delete the old-format duplicate file."
    )
    parser.add_argument(
        "--no_preserve_mtime", action="store_true",
        help="Allow file mtimes to update when metadata is edited (default preserves original mtime)."
    )
    parser.add_argument(
        "--execute", action="store_true",
        help="Apply changes on disk. Without this flag, runs in dry-run preview mode."
    )
    parser.add_argument(
        "--verbose", action="store_true",
        help="Print detailed per-attribute metadata changes."
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    migrate_products(
        base_dir=args.base_dir,
        datasets=args.datasets,
        map_subsets=args.map_subsets,
        subdirs=args.subdirs,
        delete_duplicate=args.delete_duplicate,
        preserve_mtime=not args.no_preserve_mtime,
        execute=args.execute,
        verbose=args.verbose,
    )