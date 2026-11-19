#!/usr/bin/env python3
"""Fetch the recorded source revisions without changing existing checkouts."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def git(args, cwd=None, capture=False):
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    command = ["git", *args]
    print("+ " + shlex.join(command), flush=True)
    result = subprocess.run(
        command, cwd=cwd, env=env, check=True, text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout.strip() if capture else ""


def fetch(repo, destination, dry_run):
    name, revision = repo["name"], repo["commit"]
    if not re.fullmatch(r"[a-z0-9-]+", name):
        raise ValueError("Invalid repository name")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError(f"Invalid pinned commit for {name}")
    target = destination / name
    print(f"\n{name}: {revision}\nDestination: {target}", flush=True)
    if dry_run:
        print("Would fetch this exact commit and check it out detached.")
        return
    if target.is_symlink():
        raise RuntimeError(f"Refusing a symlink destination: {target}")
    if target.exists():
        if not (target / ".git").exists():
            raise RuntimeError(f"Existing non-repository directory: {target}")
        actual = git(["rev-parse", "HEAD"], cwd=target, capture=True)
        status = git(["status", "--porcelain"], cwd=target, capture=True)
        if actual != revision:
            raise RuntimeError(f"Existing checkout differs: {target}; no changes were made")
        if status:
            raise RuntimeError(f"Existing checkout has local changes: {target}; no changes were made")
        print("Already present at the pinned revision; unchanged.")
        return
    target.mkdir(parents=True)
    git(["init", "--quiet"], cwd=target)
    git(["remote", "add", "origin", repo["url"]], cwd=target)
    git(["fetch", "--depth", "1", "origin", revision], cwd=target)
    git(["checkout", "--detach", "FETCH_HEAD"], cwd=target)
    actual = git(["rev-parse", "HEAD"], cwd=target, capture=True)
    if actual != revision:
        raise RuntimeError(f"Commit mismatch for {name}: {actual}")
    print(f"Verified {name}: {actual}")


def main():
    manifest = json.loads((ROOT / "sources.lock.json").read_text(encoding="utf-8"))
    repos = manifest["repositories"]
    by_name = {r["name"]: r for r in repos}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="+", choices=sorted(by_name),
                        help="Repositories to fetch; default is gem5, mcpat, hotspot")
    parser.add_argument("--dest", type=Path, default=ROOT / "external")
    parser.add_argument("--dry-run", action="store_true", help="Print the plan without writing")
    args = parser.parse_args()
    if not shutil.which("git"):
        parser.error("git is required")
    names = args.only or [r["name"] for r in repos if r.get("default")]
    destination = args.dest.expanduser().resolve()
    try:
        for name in dict.fromkeys(names):
            fetch(by_name[name], destination, args.dry_run)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"\nStopped: {exc}", file=sys.stderr)
        print("No existing checkout was reset or deleted. Inspect any partial new checkout before retrying.", file=sys.stderr)
        return 1
    if args.dry_run:
        print("\nDry-run complete. No files were written.")
    else:
        print("\nSource preparation complete. This does not build tools or download PARSEC images.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
