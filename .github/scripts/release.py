"""Publish the verified test artifact, resuming our own draft on failed-job retries."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from version import next_info, publish, remote_tips


def api(path="", method="GET", **fields):
    endpoint = f"repos/{os.environ['GH_REPO']}/releases{path}"
    args = ["gh", "api", endpoint, "--method", method]
    if fields:
        args.extend(["--input", "-"])
    return json.loads(subprocess.check_output(
        args, text=True, input=json.dumps(fields) if fields else None))


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify_files(directory, version, expected, feed_digest=""):
    dmg = directory / f"Kittiwake-{version}-arm64.dmg"
    checksum = directory / (dmg.name + ".sha256")
    feed = directory / "appcast.xml"
    files = {dmg, checksum}
    if feed_digest:
        files.add(feed)
    if set(directory.iterdir()) != files or any(p.is_symlink() or not p.is_file() for p in files):
        raise SystemExit("Unexpected or missing release files.")
    if sha256(dmg) != expected or checksum.read_bytes() != f"{expected}  {dmg.name}\n".encode():
        raise SystemExit("Download does not match the SHA-256 from the Mac.")
    verified = {dmg: expected, checksum: sha256(checksum)}
    if feed_digest:
        if sha256(feed) != feed_digest:
            raise SystemExit("Update feed does not match the signed appcast.")
        verified[feed] = feed_digest
    return verified


def notes(tag, build, dmg, digest, commit):
    source = f"https://github.com/{os.environ['GH_REPO']}/blob/{tag}"
    return f"""<!-- kittiwake-ci {commit} {digest} -->
Kittiwake is an independent macOS profile manager for Codex. Build {build} requires **Apple silicon** and **macOS 13 or later**.

1. Install [Python 3.11+](https://www.python.org/downloads/macos/) and Codex. Sign in to Codex and open its model picker once.
2. Download **{dmg}** under **Assets**. Open the disk image and drag **Kittiwake** to **Applications**. If updating, quit Kittiwake first and replace your existing copy in the same folder.
3. Eject the disk image and open Kittiwake.

For future updates, choose **Kittiwake → Check for Updates…**. If the repository is private, open GitHub in your signed-in browser to download the DMG.

This build is ad hoc signed and has not been notarized by Apple. If macOS blocks it, review [Apple’s guidance](https://support.apple.com/en-us/102445) and proceed only if you trust the download.

[Setup and troubleshooting]({source}/docs/setup.md) · [MIT + No Capture license]({source}/LICENSE)

SHA-256 for `{dmg}`

`{digest}`"""


def check_draft(draft, tag, body):
    if (not draft["draft"] or draft["tag_name"] != tag
            or (draft["body"] or "").splitlines()[:1] != body.splitlines()[:1]):
        raise SystemExit("Refusing to modify an unrelated draft or a different build.")


def check_assets(release, files, *, complete):
    expected = {path.name: "sha256:" + digest for path, digest in files.items()}
    missing = set(expected)
    for asset in release["assets"]:
        name = asset["name"]
        if name in missing and asset["state"] == "starter" and asset.get("size") == 0:
            raise SystemExit(f"Remove only the empty placeholder for {name} from the matching "
                             "draft, then re-run failed jobs.")
        if (name not in missing or asset["state"] != "uploaded"
                or asset.get("digest") != expected[name]):
            raise SystemExit(f"Unexpected or unverified release asset: {name}")
        missing.remove(name)
    if complete and missing:
        raise SystemExit("Missing release assets: " + ", ".join(sorted(missing)))
    return [str(path) for path in files if path.name in missing]


def release(directory):
    info = next_info()
    version = info["CFBundleShortVersionString"]
    files = verify_files(directory, version, os.environ["DMG_SHA256"], os.environ.get("APPCAST_SHA256"))
    result = publish(os.environ["TESTED_TREE"])
    if not result:
        return
    tag, commit = result
    dmg = next(iter(files))
    body = notes(tag, info["CFBundleVersion"], dmg.name, files[dmg], commit)
    matches = [r for r in api("?per_page=100") if r["tag_name"] == tag]
    if any(not r["draft"] for r in matches):
        print(f"{tag} is already published. Leaving it unchanged.")
        return
    if matches:
        if len(matches) != 1:
            raise SystemExit(f"Multiple drafts found for {tag}.")
        draft = matches[0]
    else:
        draft = api(method="POST", tag_name=tag, target_commitish=commit, draft=True,
                    name=f"Kittiwake {version}", body=body)

    check_draft(draft, tag, body)
    missing = check_assets(draft, files, complete=False)
    if missing:
        subprocess.run(["gh", "release", "upload", tag, *missing], check=True)
    path = f"/{draft['id']}"
    if remote_tips(tag) != (os.environ["GITHUB_SHA"], commit):
        raise SystemExit("main or the tag changed during upload. Leaving the release as a draft.")
    current = api(path)
    check_draft(current, tag, body)
    check_assets(current, files, complete=True)
    published = api(path, "PATCH", draft=False, make_latest="true")
    if published["draft"] or published["tag_name"] != tag:
        raise SystemExit("GitHub did not publish the expected release.")
    check_assets(published, files, complete=True)
    print(f"Published {published['html_url']}")


if __name__ == "__main__":
    release(Path(sys.argv[1]))
