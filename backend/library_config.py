"""Read and update global tool switches and profile-specific overrides."""
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import tomllib

from backend import EditorError
from backend.codex_client import codex_executable
from backend.mcp_inventory import catalog_servers, read_servers, server_path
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


def set_flag(text, path, enabled, index=None, *, remove_table=False):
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
        require(enabled is not None)
        section = ".".join(quote(k) for k in path)
        return text + ("" if not text or text.endswith("\n") else nl) + nl + f"[{section}]{nl}enabled = {value}{nl}"
    stop = next((i for i, _ in fields if i > start), len(lines))
    if remove_table:
        # Only a skill selector + flag, or a table containing just the flag.
        # Leave adjacent comments in place. The caller verifies the parsed result.
        lines[start:stop] = [line for line in lines[start+1:stop]
                             if not line.strip() or line.lstrip().startswith("#")]
        if start and not lines[start-1].strip():
            del lines[start-1]
        return "".join(lines)
    toggle = re.compile(r'''^([ \t]*(?:enabled|"enabled"|'enabled')[ \t]*=[ \t]*)(?:true|false)([ \t]*(?:#[^\r\n]*)?\r?\n?)$''')
    for i in range(start+1, stop):
        if match := toggle.fullmatch(lines[i]):
            lines[i] = "" if enabled is None else match[1]+value+match[2]
            return "".join(lines)
    require(enabled is not None)
    if not lines[start].endswith("\n"):
        lines[start] += nl
    lines.insert(start+1, f"enabled = {value}{nl}")
    return "".join(lines)


def matching_rules(rules, item, home):
    # Codex applies matching profile rules in order, after the global rules.
    for i, rule in enumerate(rules):
        require(isinstance(rule, dict))
        # Codex ignores entries without exactly one selector.
        if ("name" in rule) == ("path" in rule):
            continue
        path = rule.get("path")
        if path and home:
            path = str((home / path).resolve())
        if (path and path == item["_path"]) or rule.get("name", "").strip() == item["name"]:
            yield i


def profile_skills(records, profile, home):
    rules = profile.get("skills", {}).get("config", [])
    counts = Counter(item["name"] for item in records)
    for item in records:
        matches = list(matching_rules(rules, item, home))
        item["overridden"] = bool(matches)
        if item.get("disabledByPlugin"):
            item["globalEnabled"] = None
            continue
        item["globalEnabled"] = item["enabled"]
        if matches:
            item["enabled"] = rules[matches[-1]]["enabled"]
            require(type(item["enabled"]) is bool)
            # Dropping a broad name rule would reset other copies too.
            if counts[item["name"]] > 1 and any("name" in rules[i] for i in matches):
                item["globalEnabled"] = None


def set_skill(text, expected, item, enabled, unique, home):
    name, path = item["name"], item["_path"]
    require(path.startswith("/") and path.endswith("/SKILL.md"), "This skill has no local definition.")
    rules = expected.setdefault("skills", {}).setdefault("config", [])
    require(isinstance(rules, list))
    matches = list(matching_rules(rules, item, home))
    if enabled is None:
        require(matches)
        for i in reversed(matches):
            rule = rules.pop(i)
            require(set(rule) == {"path", "enabled"} or (unique and set(rule) == {"name", "enabled"}))
            text = set_flag(text, ("skills", "config"), None, i, remove_table=True)
        if not rules:
            del expected["skills"]["config"]
        return text
    # Unique plugin names survive cache version changes. Limit ambiguous names to one file.
    selector = "name" if unique and item["category"] == "plugins" and ":" in name else "path"
    value = name if selector == "name" else path
    for i in reversed(matches):
        rule = rules[i]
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


def switch_path(kind, item):
    return ("plugins", item["_pluginId"]) if kind == "plugins" else server_path(item)


def set_scoped_flag(text, expected, path, item, enabled):
    # The fresh, effective inventory verified ownership. Only write the flag.
    settings = expected
    for key in path:
        settings = settings.setdefault(key, {})
        require(isinstance(settings, dict))
    if enabled is None:
        require(settings.pop("enabled", None) is item["enabled"])
        return set_flag(text, path, None, remove_table=not settings)
    settings["enabled"] = enabled
    return set_flag(text, path, enabled)


def set_server(text, expected, item, enabled):
    name = item["name"]
    path = server_path(item)
    if item["category"] == "personal":
        settings = expected.get("mcp_servers", {}).get(name)
        require(isinstance(settings, dict) and ("command" in settings or "url" in settings),
                "The MCP server definition has changed. Refresh the list.")
    else:
        owner = item["_pluginId"]
        plugin = expected.get("plugins", {}).get(owner)
        require(item["category"] == "plugins" and plugin and plugin.get("enabled") is True,
                "This plugin is no longer enabled. Refresh the list.")
        settings = plugin.setdefault("mcp_servers", {}).setdefault(name, {})
    settings["enabled"] = enabled
    return set_flag(text, path, enabled)


def set_plugin(text, expected, item, enabled):
    owner = item["_pluginId"]
    settings = expected.get("plugins", {}).get(owner)
    require(isinstance(settings, dict) and settings.get("enabled") is item["enabled"],
            "The plugin settings have changed. Refresh the list.")
    settings["enabled"] = enabled
    return set_flag(text, ("plugins", owner), enabled)


def prune_implicit_tables(expected, actual, path):
    # Removing the final child also removes implicit TOML parents. Explicit empty
    # headers, comments and other settings must survive.
    key = path[0]
    if key not in expected:
        return
    if len(path) > 1:
        prune_implicit_tables(expected[key], actual.get(key, {}), path[1:])
    if expected[key] == {} and key not in actual:
        del expected[key]


def update_settings(data, kind, changes, records, *, scoped=False, home=None):
    require(kind in LIBRARIES and isinstance(changes, list) and changes, "No valid switches selected.")
    by_key = {s["key"]:s for s in records}
    counts = Counter(s["name"] for s in records)
    require(len(by_key) == len(records), "Ambiguous entries. Refresh the list.")
    text = data.decode("utf-8")
    expected = tomllib.loads(text)
    removed = []
    for change in changes:
        require(isinstance(change, dict) and set(change) == {"key","enabled"}
                and isinstance(change["key"],str) and (type(change["enabled"]) is bool
                or (scoped and change["enabled"] is None)), "Invalid switch request.")
        item = by_key.pop(change["key"], None)
        enabled = change["enabled"]
        # A profile can explicitly pin an inherited value, even when it already
        # matches (e.g. keeping just one server enabled across global edits).
        require(item and item["editable"] and (item["enabled"] is not enabled
                or (scoped and not item.get("overridden"))),
                "This item has changed or is managed elsewhere. Refresh the list and try again.")
        if enabled is None:
            require(item.get("overridden") and type(item.get("globalEnabled")) is bool,
                    "This switch cannot safely inherit global defaults.")
            removed.append(("skills",) if kind == "skills" else switch_path(kind, item))
        previous = text
        if kind == "skills":
            text = set_skill(text, expected, item, enabled, counts[item["name"]] == 1, home)
        elif scoped:
            text = set_scoped_flag(text, expected, switch_path(kind, item), item, enabled)
        elif kind == "plugins":
            text = set_plugin(text, expected, item, enabled)
        else:
            text = set_server(text, expected, item, enabled)
        require(text != previous, "A different rule controls this item. Review the override before changing it.")
    try:
        actual = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise EditorError("Unsupported Codex settings layout. No files were changed.") from None
    for path in removed:
        prune_implicit_tables(expected, actual, path)
    require(actual == expected)
    return text.encode("utf-8")


def library_records(home, data, kind, scope="", local=b"", *, details=False, catalog_profiles=None):
    require(kind in LIBRARIES, "Unknown inventory.")
    try:
        executable = codex_executable()
        profile = tomllib.loads(local.decode("utf-8")) if scope else None
        if kind == "skills":
            records, issues = read_skills(executable, Path.home(), home=home, profile=profile,
                                          catalog=catalog_profiles is not None)
            if scope:
                profile_skills(records, profile, home)
            return records, issues
        config = tomllib.loads(data.decode("utf-8"))
        if kind == "plugins":
            return read_plugins(executable, Path.home(), home, config, profile=profile, details=details)
        if catalog_profiles is not None:
            return catalog_servers(executable, Path.home(), home, config, catalog_profiles)
        try:
            return read_servers(executable, Path.home(), home, config, scope=scope, profile=profile)
        except subprocess.CalledProcessError:
            # A sparse override needs its global transport. Codex rejects the
            # whole profile if a direct server was subsequently uninstalled.
            for name, settings in (profile or {}).get("mcp_servers", {}).items():
                if set(settings) == {"enabled"} and name not in config.get("mcp_servers", {}):
                    raise EditorError(f"Restore the missing MCP server {name} in config.toml or remove "
                                      f"the [mcp_servers.{quote(name)}] switch from {scope}.config.toml. "
                                      "Then reload settings.") from None
            raise
    except EditorError:
        raise
    except (ValueError, OSError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
        raise EditorError("Codex could not verify the current list. Refresh and try again.") from None


def tools_plan(home, data, tools, *, scope="", local=b"", new=False):
    """Discover from saved inputs only. Stage child flags before disabling any parent."""
    require(isinstance(tools, dict) and tools and tools.keys() <= set(LIBRARIES),
            "Choose valid tool switches.")
    result = local if scope or new else data
    for kind in LIBRARIES:
        if kind not in tools:
            continue
        records, issues = library_records(home, data, kind, scope, local)
        require(not issues, "Codex returned an incomplete list. Refresh before saving changes.")
        result = update_settings(result, kind, tools[kind], records, scoped=bool(scope or new), home=home)
    return result
