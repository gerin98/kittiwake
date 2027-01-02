"""Installed plugins reported by Codex. Project only display fields into the web view."""
import json
import os
from pathlib import Path
import sys
import tomllib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.codex_client import codex_executable, included_plugin, public_items, record_key, with_server


def label(value):
    return value.strip() if isinstance(value, str) else ""


def plugin_records(marketplaces, config, profile=None):
    seen = set()
    items = []
    for catalog in marketplaces:
        market = catalog["name"]
        for plugin in catalog["plugins"]:
            if plugin["installed"] is not True:
                continue
            name, owner, enabled = plugin["name"], plugin["id"], plugin["enabled"]
            if (not label(name) or not label(market) or "@" in name or "@" in market
                    or owner != name + "@" + market or owner in seen or type(enabled) is not bool):
                raise ValueError("Ambiguous plugin inventory.")
            seen.add(owner)
            settings = config.get("plugins", {}).get(owner)
            default = settings.get("enabled") if isinstance(settings, dict) else None
            local = (profile or {}).get("plugins", {}).get(owner, {})
            editable = (type(default) is bool and local.get("enabled", default) is enabled
                        and plugin.get("availability") == "AVAILABLE"
                        and plugin.get("installPolicy") == "AVAILABLE"
                        and not plugin.get("disabledReason"))
            interface = plugin.get("interface") or {}
            included = included_plugin(owner)
            version = label(plugin.get("localVersion"))
            items.append(dict(key=record_key("plugin", owner, version), name=name, marketplace=market,
                              title=label(interface.get("displayName")) or name,
                              description=label(interface.get("shortDescription")),
                              developer=label(interface.get("developerName")), version=version,
                              included=included, category="included" if included else "marketplace",
                              enabled=enabled, editable=editable, _pluginId=owner,
                              _marketplacePath=catalog.get("path")))
            if profile is not None:
                items[-1].update(overridden="enabled" in local, globalEnabled=default if type(default) is bool else None)
    return sorted(items, key=lambda r: (r["title"].casefold(), r["marketplace"].casefold()))


def plugin_detail(call, item):
    # Remote-only marketplaces may have no local manifest. Never use a URL or
    # values from the web view to request additional plugin information.
    path = item["_marketplacePath"]
    if not isinstance(path, str) or not Path(path).is_absolute():
        return
    detail = call("plugin/read", {"pluginName":item["name"], "marketplacePath":path})["plugin"]
    summary = detail["summary"]
    if (summary["id"] != item["_pluginId"] or
            label(summary.get("localVersion")) != item["version"]):
        return
    if (not isinstance(detail.get("skills"), list) or not isinstance(detail.get("mcpServers"), list)
            or not all(isinstance(s, dict) for s in detail["skills"])):
        return
    return detail


def plugin_details(call, items):
    for item in items:
        try:
            detail = plugin_detail(call, item)
            if detail is not None:
                yield item, detail
        except TimeoutError:
            break
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # A missing manifest need not hide the installed plugin or its switch.
            continue


def disabled_plugins(call, marketplaces):
    # Runtime lists omit these children. Only use their manifests for display.
    try:
        items = plugin_records(marketplaces, {})
    except (KeyError, ValueError, TypeError, AttributeError):
        # Ambiguous metadata cannot invalidate the independently verified live tools.
        return ()
    return plugin_details(call, (item for item in items if not item["enabled"]))


def read_plugins(executable, cwd, home, config, *, details=False, profile=None):
    def query(call):
        response = call("plugin/installed", {"cwds":[str(cwd)]})
        items = plugin_records(response["marketplaces"], config, profile)
        if details:
            for item, detail in plugin_details(call, items):
                skills = sorted(s["name"] for s in detail["skills"] if label(s.get("name")))
                servers = sorted(s for s in detail["mcpServers"] if label(s))
                item.update(skills=skills, servers=servers,
                            description=item["description"] or label(detail.get("description")))
        return items, len(response.get("marketplaceLoadErrors", []))
    return with_server(executable, cwd, query, home=home, profile=profile)


if __name__ == "__main__":
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()
        settings = home/"config.toml"
        config = tomllib.loads(settings.read_text()) if settings.exists() else {}
        items, issues = read_plugins(codex_executable(), Path.home(), home, config, details=True)
        result = {"plugins":public_items(items), "issues":issues}
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        result = {"error":"Couldn’t get installed plugins from Codex. Check the CLI and try again."}
    print(json.dumps(result))
