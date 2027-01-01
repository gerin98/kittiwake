"""Manage only the opt-in Kittiwake section of global Codex instructions."""
import tomllib

from backend import EditorError

PATH = "AGENTS.md"
START = b"<!-- Kittiwake:delegation:start -->"
END = b"<!-- Kittiwake:delegation:end -->"


def enabled(files):
    return START in files.get(PATH, b"")


def section(files):
    lines = [
        "## Automatic specialist delegation",
        "",
        "When delegation would improve the result, use a matching specialist available",
        "in the active session. Follow explicit delegation rules first. Use the active",
        "profile’s descriptions for private roles and overrides. Subagents should",
        "complete their assignments directly without spawning more agents.",
    ]
    shared = []
    for path, content in files.items():
        if path.startswith("agents/") and content is not None:
            role = tomllib.loads(content.decode())
            description = " ".join(role.get("description", "").split())
            description = description.replace("<", "&lt;").replace(">", "&gt;")
            shared.append(f"- `{role['name']}`" + (f" — {description}" if description else ""))
    if shared:
        lines.extend(["", "Shared specialists", "", *sorted(shared)])
    return START + b"\n" + "\n".join(lines).encode() + b"\n" + END


def update(files, active):
    original = files.get(PATH, b"")
    block = section(files) if active else b""
    if START not in original and END not in original:
        if not active:
            return files.get(PATH)
        return original + (b"\n\n" if original else b"") + block + b"\n"

    before, _, rest = original.partition(START)
    body, end, after = rest.partition(END)
    if (not end or original.count(START) != 1 or original.count(END) != 1
            or not body.startswith((b"\n", b"\r\n")) or not body.endswith(b"\n")
            or (before and not before.endswith(b"\n"))
            or (after and not after.startswith((b"\n", b"\r\n")))):
        raise EditorError("Check the Kittiwake delegation markers in AGENTS.md before saving.")
    if active:
        return before + block + after
    # Remove the separators added on enable, preserving all surrounding text.
    newline = b"\r\n" if after.startswith(b"\r\n") else b"\n"
    after = after.removeprefix(newline)
    if not after:
        before = before.removesuffix(newline * 2)
    return before + after or None
