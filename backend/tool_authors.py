"""Optional local Git attribution for files in the tool catalog."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from backend.mcp_details import verified_file


def tool_file(kind, row):
    if row.get("category") != "personal":
        return None
    if kind == "skills":
        path = verified_file(row.get("path"))
        return path if path and path.name == "SKILL.md" else None
    if kind == "mcps" and row.get("transport") == "stdio":
        # The author of a config file may just have installed someone else's server.
        for location in row.get("locations", []):
            if location["label"] in ("Launch script", "Python module", "Executable"):
                return verified_file(location["path"])
    return None


def git_executable():
    if sys.platform != "darwin":
        return shutil.which("git", path=os.defpath)
    # /usr/bin/git can trigger an installation prompt on a Mac without the
    # developer tools. Look for the real binary, including Finder launches.
    try:
        developer = subprocess.run(["/usr/bin/xcode-select", "-p"], check=True, timeout=0.5,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        folder = Path(developer.stdout.strip())
        if folder.is_absolute() and (folder/"usr/bin/git").is_file():
            return str(folder/"usr/bin/git")
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return shutil.which("git", path="/opt/homebrew/bin:/usr/local/bin:/opt/local/bin")


def git(executable, folder, deadline, *args):
    # Ignore ambient repository overrides, never fetch missing objects and do
    # not let repository settings launch a pager, signature check or diff tool.
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return ""
    env = {k:os.environ[k] for k in ("HOME", "XDG_CONFIG_HOME") if k in os.environ}
    env.update(PATH=os.defpath, GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
    try:
        result = subprocess.run(
            [executable, "--no-pager", "--literal-pathspecs", "--no-replace-objects",
             "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *args],
            cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=min(0.5, remaining), check=True)
        return result.stdout.decode("utf-8").strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def repository_info(executable, root, deadline):
    # Use the configured author identity without falling back to a guessed
    # address based on the machine's login and hostname.
    config = git(executable, root, deadline, "config", "--null", "--get-regexp", r"^(author|user)\.email$")
    emails = {}
    for field in config.split("\0"):
        key, _, value = field.partition("\n")
        emails[key] = value.strip().casefold()
    identity = emails.get("author.email", emails.get("user.email", ""))
    # In a shallow clone Git treats the oldest available commit like a root.
    # Its author may never have touched this file.
    complete = git(executable, root, deadline, "rev-parse", "--is-shallow-repository") == "false"
    return identity, complete


def add_git_authors(kind, rows):
    """Keep author emails inside this request. A match only suggests a local group."""
    deadline = time.monotonic() + 2
    executable = None
    repositories = {}
    authors = {}
    for row in rows:
        if time.monotonic() >= deadline:
            break
        path = tool_file(kind, row)
        if not path:
            continue
        try:
            root = next((parent for parent in path.parents if (parent/".git").exists()), None)
        except OSError:
            continue
        if not root:
            continue
        if executable is None:
            executable = git_executable()
            if not executable:
                return
        if root not in repositories:
            repositories[root] = repository_info(executable, root, deadline)
        identity, complete = repositories[root]
        if path not in authors:
            relative = str(path.relative_to(root))
            # A deleted file's old history does not identify an untracked replacement.
            entry = git(executable, root, deadline, "ls-tree", "HEAD", "--", relative)
            if not entry.startswith(("100644 blob ", "100755 blob ")):
                continue
            authors[path] = git(executable, root, deadline, "-c", f"log.showRoot={complete}",
                                "log", "-1", "--diff-filter=A", "--no-renames", "--no-follow",
                                "--no-show-signature", "--no-ext-diff", "--no-textconv", "--no-notes",
                                "--format=%an%x00%ae", "HEAD", "--", relative)
        name, _, email = authors[path].partition("\0")
        if name and len(name) <= 100 and name.isprintable() and "@" not in name:
            row["gitAuthor"] = name
        if email and email.casefold() == identity:
            row["suggestCustom"] = True
