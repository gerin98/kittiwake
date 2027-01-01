"""Test the built macOS bundle using a temporary home, without launching the installed app."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
APP = "Kittiwake.app"


def bundle_files(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def verify(home):
    dest = home/"Applications"/APP
    support = home/"Library/Application Support/Kittiwake"
    codex = home/".codex"
    binary = dest/"Contents/MacOS/Kittiwake"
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
    # macOS may expose the same checkout under both /var and /private/var.
    recorded = Path((support/"Source.txt").read_text())
    assert recorded.is_absolute() and recorded.samefile(ROOT)
    resources = dest/"Contents/Resources"
    info = plistlib.loads((dest/"Contents/Info.plist").read_bytes())
    assert info["CFBundleIdentifier"] == "local.kittiwake.editor"
    assert info["CFBundleName"] == info["CFBundleExecutable"] == binary.name
    assert info["CFBundleIconFile"] == "Kittiwake.icns"
    assert (resources/info["CFBundleIconFile"]).read_bytes().startswith(b"icns")
    assert (resources/"Sparkle-LICENSE.txt").is_file()
    assert (dest/"Contents/Frameworks/Sparkle.framework/Sparkle").is_file()
    # Show Source in Finder falls back to a copy of the checkout inside the bundle.
    for pattern in ("LICENSE", "README.md", "SECURITY.md", "build", "install",
                    "macos/*.swift", "macos/*.zsh", "macos/Info.plist", "backend/*.py",
                    "web/*.html", "web/*.js", "web/*.css", "web/*.svg",
                    "tests/**/*.py", "tests/*.cjs", "docs/*.md", "docs/images/*.png"):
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
    # A valid signature alone doesn't identify the bundle being installed.
    source = home/"source"
    source.mkdir()
    run("ditto", ROOT/"install", source/"install")
    run("ditto", ROOT/APP, source/APP)
    run("plutil", "-replace", "CFBundleIdentifier", "-string", "local.other.app",
        source/APP/"Contents/Info.plist")
    run("codesign", "--force", "--sign", "-", source/APP)
    result = run(source/"install", "--replace", "--no-launch", ok=False)
    assert "Unexpected app identifier" in result.stderr
    assert bundle_files(dest) == before and not (support/"Backups").exists()

    # Simulate someone changing the destination while the installer is staging.
    tool = home/"ditto"
    tool.write_text('#!/bin/zsh\nset -e\n/usr/bin/ditto "$@"\n'
                    f'mv "$HOME/Applications/{APP}" "$HOME/old"\n'
                    f'mkdir "$HOME/Applications/{APP}"\n')
    tool.chmod(0o700)
    run("./install", "--replace", "--no-launch", ok=False, path=str(home)+":"+env["PATH"])
    assert (home/"old").is_dir() and not bundle_files(dest)
    tool.unlink()

    # Even --replace must leave a different app at the destination untouched.
    (dest/"Contents").mkdir()
    (dest/"Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "local.other.app"}))
    unrelated = bundle_files(dest)
    run("./install", "--replace", "--no-launch", ok=False)
    assert bundle_files(dest) == unrelated
    other = dest.with_name("Other.app")
    dest.rename(other)
    (home/"old").rename(dest)

    # Fail only the new app's move into place, allowing the rollback to succeed.
    move = home/"mv"
    move.write_text('#!/bin/zsh\n'
                    'if [[ "$1" == -n && "$2" == */Kittiwake.app ]]; then\n'
                    '  touch "$HOME/move-failed"\n'
                    '  exit 1\n'
                    'fi\n'
                    'exec /bin/mv "$@"\n')
    move.chmod(0o700)
    run("./install", "--replace", "--no-launch", ok=False, path=str(home)+":"+env["PATH"])
    assert (home/"move-failed").exists() and bundle_files(dest) == before

    run("./install", "--replace", "--no-launch")
    backup, = (support/"Backups").glob("previous.*/Kittiwake.bundle")
    assert bundle_files(backup) == before
    assert bundle_files(other) == unrelated
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", dest)
    run(binary, "--check-ui")
    assert list(codex.iterdir()) == [cache] and cache.read_text() == catalog
    print("Passed first install, missing catalog guidance, one-model startup, source and destination guards, "
          "rollback, upgrade and backup.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="test home ") as tmp:
        verify(Path(tmp).resolve())
