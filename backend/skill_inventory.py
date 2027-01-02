"""Read Codex's skill list. Keep private selectors out of the web view."""
from collections import Counter
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.codex_client import codex_executable, included_plugin, public_items, record_key, with_server


def skill_records(entries):
    seen = set()
    items = []
    for raw in entries:
        if not isinstance(raw, dict):
            continue
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        path = raw.get("path")
        if not isinstance(path, str):
            path = ""
        scope = raw.get("scope")
        cached = re.search(r"/plugins/cache/([^/]+)/([^/]+)/[^/]+/skills/(.+)$", path)
        cache_id = cached[2]+"@"+cached[1] if cached else ""
        plugin_id = str(raw.get("pluginId") or cache_id)
        plugin = plugin_id.partition("@")[0]
        if plugin:
            group = "plugins"
        elif scope == "system":
            group = "builtin"
        elif scope == "user":
            group = "personal"
        else:
            group = "other"
        key = record_key("skill", name, path, plugin_id, group)
        if key in seen:
            continue
        seen.add(key)
        # Keep the exact path for switches. For group preferences, omit just the
        # cache version so updates and partial lists preserve each skill's identity.
        group_key = key
        if cached and cache_id == plugin_id:
            group_key = record_key("skill-group", name, plugin_id, path[:cached.start()], cached[3])
        interface = raw.get("interface")
        if not isinstance(interface, dict):
            interface = {}
        title = str(interface.get("displayName") or "").strip() or name.split(":")[-1]
        description = str(raw.get("description") or "").strip()
        short = str(interface.get("shortDescription") or raw.get("shortDescription") or "").strip() or description
        local = path.startswith("/") and path.endswith("/SKILL.md") and "\0" not in path
        editable = group != "other" and local and type(raw.get("enabled")) is bool
        items.append(dict(name=name, title=title, description=description, short=short, key=key, groupKey=group_key,
                          category=group, plugin=plugin, path=path if group == "personal" else "",
                          enabled=raw.get("enabled") is not False, included=included_plugin(plugin_id),
                          editable=editable, _path=path, _pluginId=plugin_id))
    counts = Counter(s["_path"] for s in items)
    groups = Counter(s["groupKey"] for s in items)
    for item in items:
        if counts[item["_path"]] > 1:
            item["editable"] = False
        if groups[item["groupKey"]] > 1:
            # Wait for a refresh to resolve two versions of the same plugin entry.
            item["groupKey"] = ""
    return sorted(items, key=lambda s: (s["plugin"].casefold(), s["name"].casefold(), s["_path"]))


def normalize_skills(entries):
    return public_items(skill_records(entries))


def read_skills(executable, cwd, timeout=10, home=None, *, profile=None):
    def query(call):
        rows = call("skills/list", {"cwds":[str(cwd)], "forceReload":True})["data"]
        if not rows:
            raise ValueError("No inventory returned by Codex.")
        items = skill_records(skill for row in rows for skill in row["skills"])
        return items, sum(len(row.get("errors", [])) for row in rows)
    return with_server(executable, cwd, query, timeout, home, profile=profile)


def inventory(executable, cwd, timeout=10):
    items, issues = read_skills(executable, cwd, timeout)
    return {"skills":public_items(items), "issues":issues}


if __name__ == "__main__":
    try:
        result = inventory(codex_executable(), Path.home())
    except FileNotFoundError:
        result = {"error":"Couldn’t find the Codex CLI. Install Codex and try again."}
    except TimeoutError:
        result = {"error":"Codex took too long to respond. Try refreshing the list."}
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        result = {"error":"Couldn’t get the skill list from Codex. Check the CLI and try again."}
    print(json.dumps(result))
