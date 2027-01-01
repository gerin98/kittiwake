"""Prepare a patch version for CI, or publish the same tree after testing."""
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys


PLIST = Path("macos/Info.plist")
MAIN = "refs/heads/main"


def next_info():
    info = plistlib.loads(PLIST.read_bytes())
    version = info["CFBundleShortVersionString"]
    build = info["CFBundleVersion"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or not re.fullmatch(r"[0-9]+", build):
        raise SystemExit("Expected a major.minor.patch version and an integer build number.")
    # Count merges on main, independent of tag creation, retry order or job timing.
    history = git("rev-list", "--first-parent", "HEAD").splitlines()
    base = os.environ["RELEASE_BASE_SHA"]
    if base not in history[1:]:
        raise SystemExit("Expected the release baseline in the first-parent history.")
    distance = history.index(base)
    baseline = plistlib.loads(git("show", f"{base}:{PLIST}").encode())
    if (version, build) != (baseline["CFBundleShortVersionString"], baseline["CFBundleVersion"]):
        raise SystemExit("Version fields changed. Review the release baseline before publishing.")
    prefix, patch = version.rsplit(".", 1)
    info["CFBundleShortVersionString"] = f"{prefix}.{int(patch) + distance}"
    info["CFBundleVersion"] = str(int(build) + distance)
    return info


def prepare():
    info = next_info()
    version = info["CFBundleShortVersionString"]
    PLIST.write_bytes(plistlib.dumps(info, sort_keys=False))
    print(f"Kittiwake {version} (build {info['CFBundleVersion']})")
    return "v" + version


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def remote_tips(tag):
    ref = "refs/tags/" + tag
    lines = git("ls-remote", "origin", MAIN, ref, ref + "^{}").splitlines()
    refs = {name: sha for sha, name in (line.split() for line in lines)}
    return refs.get(MAIN), refs.get(ref + "^{}")


def publish(tested_tree):
    head = git("rev-parse", "HEAD")
    if head != os.environ["GITHUB_SHA"] or git("status", "--porcelain"):
        raise SystemExit("Expected a clean checkout of the triggering commit.")
    tag = "v" + next_info()["CFBundleShortVersionString"]
    main, tagged = remote_tips(tag)
    if main != head:
        print("main has moved. Skipping this superseded run.")
        return
    if tagged:
        # Only resume a tag for this exact triggering commit and tested tree.
        git("fetch", "--no-tags", "origin", "refs/tags/" + tag)
        if (git("show", "-s", "--format=%P", tagged) != head
                or git("rev-parse", tagged + "^{tree}") != tested_tree):
            raise SystemExit("Existing release tag does not match this build.")
        return tag, tagged
    prepare()
    git("add", "--", str(PLIST))
    if git("write-tree") != tested_tree:
        raise SystemExit("The version update does not match the tested files.")
    identity = ("-c", "user.name=github-actions[bot]", "-c",
                "user.email=41898282+github-actions[bot]@users.noreply.github.com")
    git(*identity, "commit", "-m", f"Bump Kittiwake to {tag}")
    git(*identity, "tag", "-a", tag, "-m", f"Kittiwake {tag}")
    # Keep the version commit reachable through the tag only. Never write main.
    git("push", "origin", "refs/tags/" + tag)
    return tag, git("rev-parse", "HEAD")


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        print("Candidate version:", next_info()["CFBundleShortVersionString"])
    elif sys.argv[1:] == ["prepare"]:
        prepare()
    elif len(sys.argv) == 3 and sys.argv[1] == "publish":
        result = publish(sys.argv[2])
        if result:
            print(f"Ready to release {result[0]}")
    else:
        raise SystemExit("Usage: version.py check | prepare | publish TESTED_TREE")
