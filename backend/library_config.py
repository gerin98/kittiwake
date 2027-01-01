"""Apply a batch of skill, MCP or plugin switches to the user's Codex defaults."""
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import tomllib

from backend import EditorError
from backend.codex_client import codex_executable
from backend.mcp_inventory import read_servers
from backend.plugin_inventory import read_plugins
from backend.skill_inventory import read_skills

LIBRARIES = ("skills", "mcps", "plugins")


def require(condition, message="Unsupported Codex settings layout. No files were changed."):
    if not condition:
        raise EditorError(message)


def header(line):
    """Return the actual TOML key path, preserving quoted keys and dots in identifiers."""
    if not line.lstrip().startswith("["):
        return None
    try:
        node = tomllib.loads(line)
    except tomllib.TOMLDecodeError:
        return None
    path = []
    while isinstance(node, dict) and len(node) == 1:
        key, node = next(iter(node.items()))
        path.append(key)
    return tuple(path), isinstance(node, list)


def quote(key):
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else json.dumps(key, ensure_ascii=False)


def set_flag(text, path, enabled, index=None):
    """Edit a single enabled field while leaving comments, secrets and nested tables intact."""
    lines = text.splitlines(keepends=True)
    nl = "\r\n" if "\r\n" in text else "\n"
    fields = [(i, h) for i, line in enumerate(lines) if (h := header(line))]
    positions = [i for i, h in fields if h == (path, index is not None)]
    value = "true" if enabled else "false"
    if index is not None:
        require(index < len(positions))
        start = positions[index]
    elif positions:
        require(len(positions) == 1)
        start = positions[0]
    else:
        section = ".".join(quote(k) for k in path)
        return text + ("" if not text or text.endswith("\n") else nl) + nl + f"[{section}]{nl}enabled = {value}{nl}"
    stop = next((i for i, _ in fields if i > start), len(lines))
    toggle = re.compile(r'''^([ \t]*(?:enabled|"enabled"|'enabled')[ \t]*=[ \t]*)(?:true|false)([ \t]*(?:#[^\r\n]*)?\r?\n?)$''')
    for i in range(start+1, stop):
        if match := toggle.fullmatch(lines[i]):
            lines[i] = match[1]+value+match[2]
            return "".join(lines)
    if not lines[start].endswith("\n"):
        lines[start] += nl
    lines.insert(start+1, f"enabled = {value}{nl}")
    return "".join(lines)


def set_skill(text, expected, item, enabled, unique):
    name, path = item["name"], item["_path"]
    require(path.startswith("/") and path.endswith("/SKILL.md"), "This skill has no local definition.")
    rules = expected.setdefault("skills", {}).setdefault("config", [])
    require(isinstance(rules, list))
    # Unique plugin names survive cache version changes. Limit ambiguous names to one file.
    selector = "name" if unique and item["category"] == "plugins" and ":" in name else "path"
    value = name if selector == "name" else path
    for i in reversed(range(len(rules))):
        rule = rules[i]
        require(isinstance(rule, dict))
        same_path = rule.get("path") == path
        if not same_path and rule.get("name") != name:
            continue
        require(rule.get("enabled", True) is item["enabled"],
                "A different rule controls this skill. Review the override before changing it.")
        # A broad matching rule must stay intact for other skills of the same name.
        if rule.get(selector) != value:
            break
        rule["enabled"] = enabled
        return set_flag(text, ("skills","config"), enabled, i)
    rules.append({selector:value, "enabled":enabled})
    nl = "\r\n" if "\r\n" in text else "\n"
    before = "" if not text else nl if text.endswith("\n") else nl+nl
    return text + before + nl.join(("[[skills.config]]", f"{selector} = {json.dumps(value, ensure_ascii=False)}",
                                    "enabled = "+str(enabled).lower(), ""))


def set_server(text, expected, item, enabled):
    name = item["name"]
    if item["category"] == "personal":
        settings = expected.get("mcp_servers", {}).get(name)
        require(isinstance(settings, dict) and ("command" in settings or "url" in settings),
                "The MCP server definition has changed. Refresh the list.")
        path = ("mcp_servers", name)
    else:
        owner = item["_pluginId"]
        plugin = expected.get("plugins", {}).get(owner)
        require(item["category"] == "plugins" and plugin and plugin.get("enabled") is True,
                "This plugin is no longer enabled. Refresh the list.")
        settings = plugin.setdefault("mcp_servers", {}).setdefault(name, {})
        path = ("plugins", owner, "mcp_servers", name)
    settings["enabled"] = enabled
    return set_flag(text, path, enabled)


def set_plugin(text, expected, item, enabled):
    owner = item["_pluginId"]
    settings = expected.get("plugins", {}).get(owner)
    require(isinstance(settings, dict) and settings.get("enabled") is item["enabled"],
            "The plugin settings have changed. Refresh the list.")
    settings["enabled"] = enabled
    return set_flag(text, ("plugins", owner), enabled)


def update_settings(data, kind, changes, records):
    require(kind in LIBRARIES and isinstance(changes, list) and changes, "No valid switches selected.")
    by_key = {s["key"]:s for s in records}
    counts = Counter(s["name"] for s in records)
    require(len(by_key) == len(records), "Ambiguous entries. Refresh the list.")
    text = data.decode("utf-8")
    expected = tomllib.loads(text)
    for change in changes:
        require(isinstance(change, dict) and set(change) == {"key","enabled"}
                and isinstance(change["key"],str) and type(change["enabled"]) is bool, "Invalid switch request.")
        item = by_key.pop(change["key"], None)
        enabled = change["enabled"]
        require(item and item["editable"] and item["enabled"] is not enabled,
                "This item has changed or is managed elsewhere. Refresh the list and try again.")
        previous = text
        if kind == "skills":
            text = set_skill(text, expected, item, enabled, counts[item["name"]] == 1)
        elif kind == "plugins":
            text = set_plugin(text, expected, item, enabled)
        else:
            text = set_server(text, expected, item, enabled)
        require(text != previous, "A different rule controls this item. Review the override before changing it.")
    try:
        actual = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise EditorError("Unsupported Codex settings layout. No files were changed.") from None
    require(actual == expected)
    return text.encode("utf-8")


def library_plan(home, data, kind, changes):
    """Re-discover trusted selectors instead of taking paths or TOML keys from the UI."""
    require(kind in LIBRARIES, "Unknown inventory.")
    try:
        executable = codex_executable()
        if kind == "skills":
            records, issues = read_skills(executable, Path.home(), home=home)
        else:
            read = read_plugins if kind == "plugins" else read_servers
            records, issues = read(executable, Path.home(), home, tomllib.loads(data.decode("utf-8")))
    except (ValueError, OSError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
        raise EditorError("Codex could not verify the current list. Refresh and try again.") from None
    require(not issues, "Codex returned an incomplete list. Refresh before saving changes.")
    return {"config.toml": update_settings(data, kind, changes, records)}
