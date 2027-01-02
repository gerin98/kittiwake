"""Inventory configured MCPs without connecting to the servers or exposing their settings."""
from collections import defaultdict
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.codex_client import (codex_env, codex_executable, included_plugin, public_items,
                                  plugin_options, record_key, with_server)
from backend.mcp_details import description, http_origin, locations, verified_file
from backend.plugin_inventory import disabled_plugins, label


def plugin_owners(call, cwd):
    """Look up installed plugin manifests. A server can be declared by multiple plugins."""
    owners = defaultdict(set)
    versions = {}
    catalogs = call("plugin/installed", {"cwds":[str(cwd)]})
    for catalog in catalogs["marketplaces"]:
        path = catalog.get("path")
        if not path:
            continue
        for plugin in catalog["plugins"]:
            if not (plugin.get("enabled") and plugin.get("installed")):
                continue
            detail = call("plugin/read", {"pluginName":plugin["name"], "marketplacePath":path})["plugin"]
            if detail["summary"]["id"] != plugin["id"]:
                raise ValueError("Plugin identity mismatch.")
            versions[plugin["id"]] = plugin.get("localVersion")
            for name in detail.get("mcpServers", []):
                owners[name].add(plugin["id"])
    disabled = []
    for plugin, detail in disabled_plugins(call, catalogs["marketplaces"]):
        owner = plugin["_pluginId"]
        versions[owner] = plugin["version"]
        for name in detail["mcpServers"]:
            if label(name):
                disabled.append((name, owner))
    return owners, versions, disabled


def server_records(servers, config, owners, home=None, versions=None):
    records = []
    direct = config.get("mcp_servers", {})
    plugins = config.get("plugins", {})
    seen = set()
    for server in servers:
        name = server.get("name")
        if not isinstance(name, str) or not name.strip() or name in seen or type(server.get("enabled")) is not bool:
            raise ValueError("Ambiguous MCP inventory.")
        seen.add(name)
        details = server.get("transport") or {}
        transport = details.get("type")
        if transport not in ("stdio","streamable_http"):
            transport = "other"
        plugin_id = ""
        group = "other"
        settings = {}
        if name in direct and isinstance(direct[name], dict):
            settings = direct[name]
            if "command" in settings or "url" in settings:
                group = "personal"
        elif len(owners.get(name, ())) == 1:
            plugin_id = next(iter(owners[name]))
            group = "plugins"
            settings = plugins.get(plugin_id, {}).get("mcp_servers", {}).get(name, {})
        known_owner = group == "personal" or (group == "plugins" and plugins.get(plugin_id, {}).get("enabled") is True)
        enabled = server["enabled"]
        editable = (known_owner and not server.get("disabled_reason")
                    and settings.get("enabled", enabled) is enabled and transport != "other")
        # Project display fields only. Do not serialize the underlying transport or configuration.
        plugin = plugin_id.partition("@")[0]
        paths = locations(home, details, group, plugin_id, (versions or {}).get(plugin_id), name)
        endpoint = http_origin(details.get("url")) if transport == "streamable_http" else ""
        records.append(dict(key=record_key("mcp", group, name, plugin_id), name=name, enabled=enabled,
                            editable=editable, required=settings.get("required") is True, category=group,
                            plugin=plugin, included=included_plugin(plugin_id),
                            description=description(name, transport, plugin), locations=paths, endpoint=endpoint,
                            transport=transport, _pluginId=plugin_id))
    return sorted(records, key=lambda r: (r["plugin"].casefold(), r["name"].casefold()))


def list_servers(executable, cwd, home, scope="", *, plugin_profile=None):
    args = ["-p", scope] if scope else plugin_options(plugin_profile or {})
    result = subprocess.run([str(executable), *args, "mcp", "list", "--json"], cwd=cwd, env=codex_env(home, executable),
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, check=True)
    servers = json.loads(result.stdout)
    if not isinstance(servers, list):
        raise ValueError("Unexpected server inventory.")
    return servers


def server_path(item):
    prefix = ("plugins", item["_pluginId"]) if item["category"] == "plugins" else ()
    return (*prefix, "mcp_servers", item["name"])


def overlay(base, local):
    # Codex merges nested tables. Never serialize the merged config back to disk.
    if not isinstance(base, dict) or not isinstance(local, dict):
        return local
    return base | {k:overlay(base.get(k), v) for k,v in local.items()}


def read_servers(executable, cwd, home, config, *, scope="", profile=None):
    servers = list_servers(executable, cwd, home, scope)
    effective = overlay(config, profile) if scope else config
    owners = {}
    versions = {}
    disabled = []
    issues = 0
    unknown = any(s.get("name") not in effective.get("mcp_servers", {}) for s in servers)
    if unknown or effective.get("plugins"):
        try:
            owners, versions, disabled = with_server(executable, cwd, lambda call: plugin_owners(call, cwd),
                                                    7, home, profile=profile)
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            issues = int(unknown)
    records = server_records(servers, effective, owners, home, versions)
    # A live server with the same name (including a direct definition) wins.
    live = {item["name"] for item in records}
    for name, owner in sorted(set(disabled)):
        if name in live:
            continue
        plugin = owner.partition("@")[0]
        records.append(dict(key=record_key("mcp", "plugins", name, owner), name=name, enabled=False,
                            editable=False, disabledByPlugin=True, required=False, category="plugins",
                            plugin=plugin, included=included_plugin(owner), description=description(name, "", plugin),
                            locations=locations(home, {}, "plugins", owner, versions[owner], name),
                            endpoint="", transport="", _pluginId=owner))
    if scope:
        defaults = None
        for item in records:
            local, base = profile, config
            for key in server_path(item):
                local, base = local.get(key, {}), base.get(key, {})
            item["overridden"] = "enabled" in local
            if local:
                path = verified_file(home / f"{scope}.config.toml")
                if path:
                    item["locations"].append({"label":"Profile settings", "path":str(path)})
            if item.get("disabledByPlugin"):
                item["globalEnabled"] = None
            elif item["category"] == "personal":
                # A server defined only in this profile has no global switch.
                if not base:
                    item["locations"] = [loc for loc in item["locations"] if loc["label"] != "Codex settings"]
                item["globalEnabled"] = base.get("enabled", True) if base else None
            elif item["overridden"] and item["category"] == "plugins":
                # Keep profile plugin activation when probing inherited child flags.
                # Otherwise a plugin enabled only here has no global server list.
                if defaults is None:
                    defaults = {s["name"]:s["enabled"] for s in
                                list_servers(executable, cwd, home, plugin_profile=profile)}
                item["globalEnabled"] = defaults.get(item["name"])
            else:
                item["globalEnabled"] = item["enabled"]
    return records, issues


if __name__ == "__main__":
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()
        settings = home/"config.toml"
        config = tomllib.loads(settings.read_text()) if settings.exists() else {}
        items, issues = read_servers(codex_executable(), Path.home(), home, config)
        result = {"mcps":public_items(items), "issues":issues}
    except (OSError, KeyError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        result = {"error":"Couldn’t get the MCP server list from Codex. Check the CLI and try again."}
    print(json.dumps(result))
