#!/usr/bin/env python3
"""Fetch and verify benchmark input files; never configure or run a simulated machine."""

import argparse
import contextlib
import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
KIND = "project1-parsec-resource-acquisition"
CHUNK = 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exists(path):
    return path.exists() or path.is_symlink()


def regular(path):
    require(not path.is_symlink() and path.is_file(),
            "Not a regular, non-symlink file: {}".format(path))


def displayed(path):
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path.resolve())


def recorded_path(value):
    path = Path(value)
    return (path if path.is_absolute() else ROOT / path).resolve()


def read_manifest(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    require(data.get("schema_version") == 1, "Unsupported input manifest schema")
    catalog = data.get("source_catalog", {})
    require(isinstance(catalog, dict), "Missing source_catalog")
    for key, pattern in (("commit", r"[0-9a-f]{40}"),
                         ("sha256", r"[0-9a-f]{64}")):
        require(re.fullmatch(pattern, str(catalog.get(key, ""))),
                "Invalid source_catalog.{}".format(key))
    require(str(catalog.get("url", "")).startswith("https://")
            and catalog.get("catalog_version"), "Missing official catalog provenance")
    items = data.get("resources", [])
    require(isinstance(items, list) and len(items) == 2,
            "Manifest must contain one kernel and one disk")
    require({item.get("role") for item in items} == {"kernel", "disk"},
            "Resource roles must be kernel and disk")
    for item in items:
        require(isinstance(item.get("id"), str) and item["id"], "Missing resource id")
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", item.get("filename", "")),
                "Unsafe resource filename")
        require(item.get("compression") in ("none", "gzip"), "Unsupported compression")
        require(type(item.get("download_size_bytes")) is int
                and item["download_size_bytes"] > 0, "Invalid transfer size")
        require(re.fullmatch(r"[0-9a-f]{32}", item.get("expected_md5", "")),
                "Invalid expected_md5")
        url = urlsplit(item.get("url", ""))
        local_test = url.scheme == "http" and url.hostname in ("127.0.0.1", "::1")
        require((url.scheme == "https" and url.hostname) or local_test,
                "Payload URLs must use HTTPS (loopback HTTP is allowed for tests)")
        require(not url.username and not url.password and not url.fragment,
                "Credentials/fragments are not permitted in payload URLs")
        if item["role"] == "disk":
            require(item.get("root_partition") == "1", "Expected disk root partition '1'")
    require(len({item["filename"] for item in items}) == 2
            and len({item["id"] for item in items}) == 2, "Duplicate resource targets")
    return data


def hash_stream(source, destination=None):
    md5, sha256, size = hashlib.md5(), hashlib.sha256(), 0
    last_progress = time.monotonic()
    while True:
        block = source.read(CHUNK)
        if not block:
            break
        if destination is not None:
            destination.write(block)
        md5.update(block)
        sha256.update(block)
        size += len(block)
        if time.monotonic() - last_progress >= 10:
            print("HASH_PROGRESS {:.2f} GiB processed".format(size / (1024 ** 3)), flush=True)
            last_progress = time.monotonic()
    return {"size_bytes": size, "md5": md5.hexdigest(), "sha256": sha256.hexdigest()}


def load_lock(output, manifest, cache):
    empty = {"schema_version": 1, "kind": KIND, "status": "acquisition_only",
             "source_catalog": manifest["source_catalog"],
             "cache_directory": displayed(cache), "resources": [],
             "not_verified": ["guest_boot", "PARSEC_version", "requested_workloads_and_simsmall_inputs",
                              "PARSEC_ROI", "O3_measurement"]}
    if not exists(output):
        return empty
    regular(output)
    saved = json.loads(output.read_text(encoding="utf-8"))
    require(saved.get("schema_version") == 1 and saved.get("kind") == KIND
            and saved.get("status") == "acquisition_only"
            and saved.get("source_catalog") == manifest["source_catalog"]
            and recorded_path(saved.get("cache_directory", "")) == cache,
            "Refusing to replace an unrelated or incompatible output lock: {}".format(output))
    expected = {item["role"]: item for item in manifest["resources"]}
    seen = set()
    for entry in saved.get("resources", []):
        role = entry.get("role")
        require(role in expected and role not in seen, "Invalid existing resource records")
        seen.add(role)
        require(all(entry.get(key) == value for key, value in expected[role].items())
                and recorded_path(entry.get("local_path", "")) == cache / entry["filename"]
                and entry.get("md5") == entry["expected_md5"]
                and re.fullmatch(r"[0-9a-f]{64}", entry.get("sha256", "")),
                "Existing lock record differs from the selected inputs/cache")
        target = cache / entry["filename"]
        regular(target)
        require(target.stat().st_size == entry.get("size_bytes"),
                "Previously recorded cache file has changed size: {}".format(target))
    return saved


def save_record(output, manifest, cache, item, hashes):
    saved = load_lock(output, manifest, cache)
    entry = dict(item, **hashes)
    entry.update(local_path=displayed(cache / item["filename"]),
                 verified_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    saved["resources"] = [old for old in saved["resources"] if old["role"] != item["role"]]
    saved["resources"].append(entry)
    saved["resources"].sort(key=lambda value: value["role"])
    output.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=str(output.parent),
                                         prefix=".resources-lock-", delete=False) as handle:
            name = Path(handle.name)
            json.dump(saved, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if exists(output):
            load_lock(output, manifest, cache)
            os.replace(str(name), str(output))
        else:
            os.link(str(name), str(output))
    finally:
        if name is not None and name.exists():
            name.unlink()


@contextlib.contextmanager
def cache_lock(cache):
    try:
        import fcntl
    except ImportError:
        raise RuntimeError("Downloads require the WSL/Linux file-lock API; use WSL")
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / ".prepare-parsec.lock"
    require(not path.is_symlink(), "Refusing a symlinked process lock")
    with path.open("a+") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another resource preparation process is using this cache")
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def paths_for(cache, item):
    final = cache / item["filename"]
    archive = cache / (item["filename"] + ".gz") if item["compression"] == "gzip" else None
    suffix = item["filename"] + "-" + item["expected_md5"] + ".part"
    partial = cache / (".resources-" + suffix)
    archived_partial = cache / (".m1-" + suffix)
    if not exists(partial) and exists(archived_partial):
        partial = archived_partial
    return final, archive, partial


def promote(source, destination):
    # Hard-link publication fails if destination exists; it never replaces a user's file.
    os.link(str(source), str(destination))
    source.unlink()


def acquire(cache, item):
    final, archive, partial = paths_for(cache, item)
    if exists(final):
        regular(final)
        print("VERIFYING_EXISTING {}".format(final), flush=True)
        with final.open("rb") as source:
            hashes = hash_stream(source)
        require(hashes["md5"] == item["expected_md5"],
                "Cached final file has wrong MD5; preserved without replacement: {}".format(final))
        print("REUSED_VERIFIED {}".format(final), flush=True)
        return hashes
    transfer = archive if archive is not None and exists(archive) else partial
    if exists(transfer):
        regular(transfer)
        require(transfer.stat().st_size <= item["download_size_bytes"],
                "Transfer file exceeds declared size; preserved: {}".format(transfer))
    size = transfer.stat().st_size if exists(transfer) else 0
    if transfer == archive:
        require(size == item["download_size_bytes"], "Retained archive has wrong size; preserved")
    elif size < item["download_size_bytes"]:
        require(shutil.which("curl") is not None, "curl is required for downloading")
        if exists(partial):
            require(partial.stat().st_nlink == 1, "Refusing to modify a hard-linked partial file")
        print("DOWNLOADING {} (resume offset {} bytes)".format(item["id"], size), flush=True)
        result = subprocess.run([
            "curl", "--fail", "--location", "--continue-at", "-", "--retry", "3",
            "--connect-timeout", "30", "--output", str(partial), item["url"],
        ])
        require(result.returncode == 0,
                "curl failed (exit {}); partial retained at {}".format(result.returncode, partial))
    regular(transfer)
    require(transfer.stat().st_size == item["download_size_bytes"],
            "Downloaded byte count differs from manifest; transfer file preserved")
    unpacked = None
    try:
        if archive is not None:
            print("DECOMPRESSING_AND_VERIFYING {}".format(transfer), flush=True)
            with tempfile.NamedTemporaryFile(dir=str(cache), prefix=".resources-unpack-",
                                             delete=False) as destination:
                unpacked = Path(destination.name)
                with gzip.open(str(transfer), "rb") as source:
                    hashes = hash_stream(source, destination)
                destination.flush()
                os.fsync(destination.fileno())
        else:
            print("VERIFYING_DOWNLOAD {}".format(transfer), flush=True)
            with transfer.open("rb") as source:
                hashes = hash_stream(source)
        require(hashes["md5"] == item["expected_md5"],
                "Final-content MD5 mismatch; downloaded transfer preserved, no final published")
        if archive is not None:
            if transfer == partial:
                promote(partial, archive)
            promote(unpacked, final)
        else:
            promote(partial, final)
        print("VERIFIED {} MD5={} SHA256={}".format(final, hashes["md5"], hashes["sha256"]),
              flush=True)
        return hashes
    finally:
        if unpacked is not None and unpacked.exists():
            unpacked.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download/verify; default only prints plan")
    parser.add_argument("--only", choices=("kernel", "disk", "all"), default="all")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "external/resources")
    parser.add_argument("--output", type=Path, default=ROOT / "resources.lock.json")
    parser.add_argument("--manifest", type=Path, default=ROOT / "configs/benchmark-resources.json")
    args = parser.parse_args()
    manifest_path = args.manifest.expanduser().resolve()
    manifest = read_manifest(manifest_path)
    cache = args.cache_dir.expanduser().resolve()
    output = args.output.expanduser().absolute()
    require(output.resolve() != manifest_path, "Output cannot replace the input manifest")
    forbidden = {cache / ".prepare-parsec.lock"}
    for item in manifest["resources"]:
        forbidden.update(path for path in paths_for(cache, item) if path is not None)
    require(output.resolve() not in forbidden, "Output cannot replace a cache payload or process lock")
    selected = [item for item in manifest["resources"] if args.only in ("all", item["role"])]
    print("BENCHMARK RESOURCE ACQUISITION: no CPU/cache/memory/clock configuration or simulation.")
    print("Catalog: {} ({}); no modern resource-version claim.".format(
        manifest["source_catalog"]["catalog_version"], manifest["source_catalog"]["commit"]))
    for item in selected:
        print("{}: planned transfer {} bytes; {}\n  -> {}".format(
            item["role"], item["download_size_bytes"], item["url"], cache / item["filename"]))
    print("Gzip archives are retained. Output lock: {}".format(output))
    if not args.download:
        print("PLAN ONLY: no network requests or filesystem writes. Use --download to proceed.")
        return
    with cache_lock(cache):
        load_lock(output, manifest, cache)
        for item in selected:
            hashes = acquire(cache, item)
            save_record(output, manifest, cache, item, hashes)
    print("ACQUISITION_VERIFIED {}. Guest boot, PARSEC ROI and O3 remain unverified.".format(args.only))


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        print("ERROR: {}".format(error or "Interrupted; transfer partials are retained"), file=sys.stderr)
        sys.exit(1)
