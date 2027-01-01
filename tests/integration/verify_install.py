"""Test the built macOS bundle using a temporary home, without launching the installed app."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
APP = "Codex Profiles.app"


def bundle_files(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def verify(home):
    dest = home/"Applications"/APP
    support = home/"Library/Application Support/Codex Profiles"
    codex = home/".codex"
    binary = dest/"Contents/MacOS/CodexProfiles"
    python = home/".local/bin"
    python.mkdir(parents=True)
    # Simulate a Finder launch with an unusable python3 and a versioned alternative.
    (python/"python3").symlink_to("/usr/bin/false")
    (python/f"python3.{sys.version_info.minor}").symlink_to(sys.executable)
    env = dict(os.environ, HOME=str(home), CODEX_HOME=str(codex), PATH="/usr/bin:/bin:/usr/sbin:/sbin")

    def run(*args, ok=True, path=None):
        result = subprocess.run(args, cwd=ROOT, env=dict(env, PATH=path or env["PATH"]),
                                text=True, capture_output=True, timeout=40)
        assert (result.returncode == 0) == ok, (args, result.stdout, result.stderr)
        return result

    run("./install", "--no-launch")
    assert not codex.exists()
    assert (support/"Source.txt").read_text() == str(ROOT)
    resources = dest/"Contents/Resources"
    # Show Source in Finder falls back to a copy of the checkout inside the bundle.
    for pattern in ("LICENSE", "README.md", "SECURITY.md", "build", "install",
                    "macos/*.swift", "macos/Info.plist", "macos/icon.py",
                    "backend/*.py", "web/*.html", "web/*.js", "web/*.css", "tests/**/*.py", "tests/*.cjs",
                    "docs/*.md", "docs/images/*.png"):
        for source in ROOT.glob(pattern):
            relative = source.relative_to(ROOT)
            assert (resources/relative).read_bytes() == source.read_bytes(), relative
    assert "model picker" in run(binary, "--check-ui", ok=False).stderr
    assert not codex.exists()
    codex.mkdir()
    cache = codex/"models_cache.json"
    catalog = json.dumps({"models":[dict(slug="example", visibility="list", default_reasoning_level="low",
                                       supported_reasoning_levels=[{"effort":"low"}])]})
    cache.write_text(catalog)
    run(binary, "--check")
    run(binary, "--check-ui")
    assert list(codex.iterdir()) == [cache] and cache.read_text() == catalog
    # With an existing undo copy the native UI check opens the confirmation and cancels it.
    backup = codex/".profile-editor-undo.json"
    sample = b'{"config.toml":{"before":"c2FtcGxl","after":null}}'
    backup.write_bytes(sample)
    run(binary, "--check-ui")
    assert backup.read_bytes() == sample
    backup.unlink()

    before = bundle_files(dest)
    run("./install", "--no-launch", ok=False)
    assert before == bundle_files(dest)
    # Simulate someone changing the destination while the installer is staging.
    tool = home/"ditto"
    tool.write_text('#!/bin/zsh\nset -e\n/usr/bin/ditto "$@"\n'
                    'mv "$HOME/Applications/Codex Profiles.app" "$HOME/old"\n'
                    'mkdir "$HOME/Applications/Codex Profiles.app"\n')
    tool.chmod(0o700)
    run("./install", "--replace", "--no-launch", ok=False, path=str(home)+":"+env["PATH"])
    assert (home/"old").is_dir() and not bundle_files(dest)
    dest.rmdir()
    (home/"old").rename(dest)

    run("./install", "--replace", "--no-launch")
    backup, = (support/"Backups").glob("previous.*/Codex Profiles.bundle")
    assert before == bundle_files(backup)
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", dest)
    run(binary, "--check-ui")
    assert list(codex.iterdir()) == [cache] and cache.read_text() == catalog
    print("Passed first install, missing catalog guidance, one-model startup, destination guards, upgrade and backup.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="test home ") as tmp:
        verify(Path(tmp).resolve())
