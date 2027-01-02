"""First-launch setup and reviewed upgrades of Kittiwake's global delegation rule."""
import re

from backend import EditorError

PATH = "AGENTS.md"
START = b"<!-- Kittiwake:delegation:start -->"
END = b"<!-- Kittiwake:delegation:end -->"


def section():
    # Codex already supplies specialist descriptions for the active profile.
    return b"\n".join((
        START,
        b"## Automatic specialist delegation",
        b"",
        b"Follow explicit delegation rules first. When helpful, use a matching",
        b"specialist available in this session. Subagents should complete their",
        b"assignments without delegating further.",
        END,
    ))


def marked_section(original):
    before, _, rest = original.partition(START)
    body, end, after = rest.partition(END)
    if (not end or original.count(START) != 1 or original.count(END) != 1
            or not body.startswith((b"\n", b"\r\n")) or not body.endswith(b"\n")
            or (before and not before.endswith(b"\n"))
            or (after and not after.startswith((b"\n", b"\r\n")))):
        raise EditorError("Check the Kittiwake delegation markers in AGENTS.md before saving.")
    return before, after


def initial_update(original):
    """Only append. Existing rules, including instructions against delegation, take priority."""
    if START in original or END in original:
        marked_section(original)
        return None
    text = original.decode("utf-8")
    if "\0" in text:
        raise EditorError("Cannot safely edit AGENTS.md.")
    # Prefer leaving ambiguous instructions alone to adding a competing policy.
    if re.search(r"\b(?:delegat(?:e[ds]?|ing|ion)|sub[ _-]?agents?|specialists?|spawn_agent|"
                 r"(?:spawn|use|assign|other|multiple|parallel|more)\b[^\n.]*\bagents?(?!\.md))\b", text, re.I):
        return None
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    block = section().replace(b"\n", newline)
    return original + (newline * 2 if original else b"") + block + newline


def refresh(original):
    before, after = marked_section(original)
    return before + section() + after
