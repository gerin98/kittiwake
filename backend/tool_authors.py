"""Optional local Git and SKILL.md attribution for the tool catalog."""
from functools import cache
import json
import os
from pathlib import Path
import re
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


def skill_author(path):
    """Read only simple author strings in the opening SKILL.md frontmatter."""
    try:
        with path.open("rb") as stream:
            header = stream.read(16384)
        match = re.match(rb"\A---[ \t]*\r?\n(.*?)^---[ \t]*\r?(?:\n|\Z)", header, re.M | re.S)
        if not match:
            return "", ""
        lines = match[1].decode("utf-8").splitlines()
    except (OSError, UnicodeError):
        return "", ""

    # Accept top-level author or a direct child of metadata. Ignore nested
    # examples, block scalars, aliases and complex YAML values.
    metadata = False
    indent = None
    values = []
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        level = len(line) - len(line.lstrip(" "))
        if level == 0:
            metadata = re.fullmatch(r"metadata:(?:\s+#.*)?", line.rstrip()) is not None
            indent = None
        elif not metadata:
            continue
        elif indent is None:
            indent = level
        elif level != indent:
            continue
        field = re.fullmatch(r"author:\s+(.+)", line[level:])
        if field:
            values.append(field[1].strip())
    if len(values) != 1:
        return "", ""
    value = values[0]
    quoted = re.fullmatch(r'''('(?:[^']|'')*'|"(?:[^"\\]|\\.)*")(?:\s+#.*)?''', value)
    if quoted:
        try:
            value = (quoted[1][1:-1].replace("''", "'") if value[0] == "'" else json.loads(quoted[1])).strip()
        except ValueError:
            return "", ""
    else:
        value = re.split(r"\s+#", value, maxsplit=1)[0]
        if value.casefold() in ("", "~", "null", "true", "false") or value[0] in "'\"!&*|>#[{" or ": " in value:
            return "", ""
    name_email = re.fullmatch(r"([^<>@]*)<([^<>@\s]+@[^<>@\s]+)>", value)
    if name_email:
        return name_email[1].strip(), name_email[2]
    if re.fullmatch(r"[^<>@\s]+@[^<>@\s]+", value):
        return "", value
    return value, ""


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


def configured_email(executable, root, deadline):
    # Use the configured author identity without falling back to a guessed
    # address based on the machine's login and hostname.
    config = git(executable, root, deadline, "config", "--null", "--get-regexp", r"^(author|user)\.email$")
    emails = {}
    for field in config.split("\0"):
        key, _, value = field.partition("\n")
        emails[key] = value.strip().casefold()
    return emails.get("author.email", emails.get("user.email", ""))


def global_emails(executable, deadline):
    """Outside a repository, also consider identities in conditional Git includes."""
    home = Path.home()
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or home/".config")
    pending = [xdg/"git/config", home/".gitconfig"]
    seen = set()
    emails = set()
    # Follow only the user's global config tree. Never use a path supplied
    # by SKILL.md or a project to find additional identities.
    while pending and len(seen) < 32 and time.monotonic() < deadline:
        path = pending.pop()
        file = verified_file(path)
        if not file or file in seen:
            continue
        seen.add(file)
        config = git(executable, home, deadline, "config", "--file", str(file), "--no-includes",
                     "--null", "--get-regexp", r"^(user|author)\.email$|^include(if\..*)?\.path$")
        for field in config.split("\0"):
            key, _, value = field.partition("\n")
            if key in ("user.email", "author.email"):
                emails.add(value.strip().casefold())
            elif value and key.endswith(".path"):
                pending.append(home/value[2:] if value.startswith("~/") else path.parent/value)
    return emails


def add_git_authors(kind, rows):
    """Keep author emails inside this request. A match only suggests a local group."""
    deadline = time.monotonic() + 2

    @cache
    def executable():
        return git_executable()

    @cache
    def identities(root):
        if not executable():
            return set()
        if root:
            return {configured_email(executable(), root, deadline)}
        return global_emails(executable(), deadline)

    @cache
    def complete_history(root):
        # The boundary of a shallow clone can look like a root commit.
        return git(executable(), root, deadline, "rev-parse", "--is-shallow-repository") == "false"

    @cache
    def file_author(root, path):
        if not root or not executable():
            return ""
        relative = str(path.relative_to(root))
        # A deleted file's old history does not identify an untracked replacement.
        entry = git(executable(), root, deadline, "ls-tree", "HEAD", "--", relative)
        if not entry.startswith(("100644 blob ", "100755 blob ")):
            return ""
        return git(executable(), root, deadline, "-c", f"log.showRoot={complete_history(root)}",
                   "log", "-1", "--diff-filter=A", "--no-renames", "--no-follow",
                   "--no-show-signature", "--no-ext-diff", "--no-textconv", "--no-notes",
                   "--format=%an%x00%ae", "HEAD", "--", relative)

    for row in rows:
        path = tool_file(kind, row)
        if not path:
            continue
        try:
            root = next((parent for parent in path.parents if (parent/".git").exists()), None)
        except OSError:
            continue
        author = file_author(root, path)
        if author:
            name, _, email = author.partition("\0")
            field = "gitAuthor"
        elif kind == "skills":
            name, email = skill_author(path)
            field = "skillAuthor"
        else:
            continue
        if name and len(name) <= 100 and name.isprintable() and "@" not in name:
            row[field] = name
        if email and email.casefold() in identities(root):
            row["suggestCustom"] = True
