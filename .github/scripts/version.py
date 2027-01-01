"""Prepare a patch version for CI, or publish the same tree after testing."""
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys


PLIST = Path("macos/Info.plist")
MAIN = "refs/heads/main"


def prepare():
    info = plistlib.loads(PLIST.read_bytes())
    version = info["CFBundleShortVersionString"]
    build = info["CFBundleVersion"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or not re.fullmatch(r"[0-9]+", build):
        raise SystemExit("Expected a major.minor.patch version and an integer build number.")
    prefix, patch = version.rsplit(".", 1)
    info["CFBundleShortVersionString"] = version = f"{prefix}.{int(patch) + 1}"
    info["CFBundleVersion"] = str(int(build) + 1)
    PLIST.write_bytes(plistlib.dumps(info, sort_keys=False))
    print(f"Kittiwake {version} (build {info['CFBundleVersion']})")
    return "v" + version


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def publish(tested_tree):
    head = git("rev-parse", "HEAD")
    if head != os.environ["GITHUB_SHA"] or git("status", "--porcelain"):
        raise SystemExit("Expected a clean checkout of the triggering commit.")
    if git("ls-remote", "origin", MAIN) != f"{head}\t{MAIN}":
        print("main has moved. Skipping this superseded run.")
        return
    tag = prepare()
    git("add", "--", str(PLIST))
    if git("write-tree") != tested_tree:
        raise SystemExit("The version update does not match the tested files.")
    identity = ("-c", "user.name=github-actions[bot]", "-c",
                "user.email=41898282+github-actions[bot]@users.noreply.github.com")
    git(*identity, "commit", "-m", f"Bump Kittiwake to {tag}")
    git(*identity, "tag", "-a", tag, "-m", f"Kittiwake {tag}")
    # A concurrent push or existing tag must never produce a partial update.
    git("push", "--atomic", "origin", "HEAD:" + MAIN, "refs/tags/" + tag)


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    elif len(sys.argv) == 3 and sys.argv[1] == "publish":
        publish(sys.argv[2])
    else:
        raise SystemExit("Usage: version.py prepare | publish TESTED_TREE")
