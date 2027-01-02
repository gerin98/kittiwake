"""Produce safe, display-only MCP details without executing or connecting to any server."""
from ipaddress import IPv6Address
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit


# Short guides for known server IDs. The MCP list itself provides no descriptions.
DESCRIPTIONS = {
    "codex_app": "Provides tools for interacting with the Codex desktop app.",
    "cua_repl": "Controls browser tabs and supported desktop apps to navigate, fill forms and test interfaces.",
    "figma": "Reads Figma designs, captures screenshots and works with components and design files.",
    "node_repl": "Runs JavaScript in a persistent Node.js session for calculations, data analysis and testing.",
    "notion": "Searches and updates Notion pages, databases and meeting notes.",
}


def description(name, transport, plugin):
    if name in DESCRIPTIONS:
        return DESCRIPTIONS[name]
    if plugin:
        return f"Provides tools from the {plugin} plugin."
    if transport == "stdio":
        return "Provides tools through a local process started by Codex."
    if transport == "streamable_http":
        return "Provides tools through an HTTP connection."
    return "Provides tools to Codex through the Model Context Protocol."


def http_origin(url):
    """Never include user information, routes, query strings, fragments or headers."""
    if not isinstance(url, str) or "\\" in url or any(ord(c) < 32 for c in url):
        return ""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        if parts.scheme not in ("http", "https") or not host or "%" in host:
            return ""
        if ":" in host:
            host = f"[{IPv6Address(host)}]"
        elif not re.fullmatch(r"[a-z0-9_.-]+", host):
            return ""
        port = f":{parts.port}" if parts.port is not None else ""
        return f"{parts.scheme}://{host}{port}"
    except ValueError:
        return ""


def verified_file(value, cwd=None):
    """Use the regular file itself for both display and Finder, including linked launchers."""
    if not isinstance(value, (str, Path)) or not value:
        return None
    try:
        path = Path(value)
        if not path.is_absolute():
            if not cwd or not Path(cwd).is_absolute() or str(value).startswith(("-", "~", "$")):
                return None
            path = Path(cwd)/path
        if re.search(r"[\x00-\x1f\x7f]", str(path)):
            return None
        path = path.resolve(strict=True)
        if not re.search(r"[\x00-\x1f\x7f]", str(path)) and path.is_file():
            return path
    except (OSError, TypeError, ValueError, RuntimeError):
        pass
    return None


SCRIPT_SUFFIXES = {
    "node": {".js", ".cjs", ".mjs", ".ts"},
    "python": {".py", ".pyw"},
    "sh": {".sh"}, "bash": {".sh", ".bash"}, "zsh": {".sh", ".zsh"},
}


def local_entry(transport):
    """Recognize direct executables and a small set of unambiguous interpreter forms."""
    command = transport.get("command")
    if not isinstance(command, str) or not command:
        return None
    cwd = transport.get("cwd")
    program = Path(command).name
    if re.fullmatch(r"python(?:[23](?:\.\d+)?)?", program):
        program = "python"
    if program not in SCRIPT_SUFFIXES:
        # Package runners and shell wrappers are not the installed server.
        if program in ("env","npx","npm","uv","uvx","pnpm","yarn","bunx","pipx","docker","deno","bun"):
            return None
        binary = verified_file(command, cwd if "/" in command else None)
        if binary and os.access(binary, os.X_OK):
            return {"label":"Executable", "path":str(binary)}
        return None
    args = transport.get("args")
    if not isinstance(args, list) or not args or not isinstance(args[0], str):
        return None
    if program == "python" and args[0] == "-m" and len(args) >= 2:
        module = args[1]
        if isinstance(module, str) and re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", module):
            base = Path(*module.split("."))
            for file in (base/"__main__.py", base.with_suffix(".py")):
                entry = verified_file(file, cwd)
                if entry:
                    return {"label":"Python module", "path":str(entry)}
        return None
    # Never scan later arguments or parse inline code such as sh -c or node -e.
    if not args[0].startswith("-") and Path(args[0]).suffix.lower() in SCRIPT_SUFFIXES[program]:
        entry = verified_file(args[0], cwd)
        if entry:
            return {"label":"Launch script", "path":str(entry)}
    return None


def installed_plugin(home, plugin_id, version):
    """Find an unambiguous, installed copy. Cache folders can be versions or content hashes."""
    plugin, _, marketplace = plugin_id.partition("@")
    if not all(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", k) for k in (plugin, marketplace)):
        return None
    root = home/"plugins"/"cache"/marketplace/plugin
    candidates = []
    try:
        if root.resolve() != root or not root.is_dir():
            return None
        folders = list(root.iterdir())
    except (OSError, RuntimeError):
        return None
    for folder in folders:
        try:
            manifest = folder/".codex-plugin"/"plugin.json"
            if manifest.resolve() != manifest or not manifest.is_file() or manifest.stat().st_size > 1024*1024:
                continue
            info = json.loads(manifest.read_bytes())
            if not isinstance(info, dict) or info.get("name") != plugin:
                continue
            if version and info.get("version") != version:
                continue
            candidates.append((manifest, info))
        except (OSError, ValueError, TypeError, RuntimeError):
            continue
    return candidates[0] if len(candidates) == 1 else None


def plugin_definition(home, plugin_id, version, server):
    match = installed_plugin(home, plugin_id, version)
    if not match:
        return None
    manifest, info = match
    # Prefer the file that actually defines this server to an upstream marketplace copy.
    declared = info.get("mcpServers", "./.mcp.json")
    target = manifest
    if isinstance(declared, str) and declared.endswith(".json"):
        file = manifest.parents[1]/declared
        try:
            if (not Path(declared).is_absolute() and ".." not in Path(declared).parts and file.resolve() == file
                    and file.is_file() and file.stat().st_size <= 1024*1024):
                contents = json.loads(file.read_bytes())
                definitions = contents.get("mcpServers", contents) if isinstance(contents, dict) else None
                if isinstance(definitions, dict) and server in definitions:
                    target = file
        except (OSError, ValueError, TypeError, RuntimeError):
            return None
    return {"label":"Plugin manifest" if target.name == "plugin.json" else "Plugin definition",
            "path":str(target)}


def locations(home, transport, category, plugin_id, version, name):
    items = []
    if transport.get("type") == "stdio":
        entry = local_entry(transport)
        if entry:
            items.append(entry)
    if home is not None:
        if category == "plugins":
            plugin = plugin_definition(home, plugin_id, version, name)
            if plugin:
                items.append(plugin)
        if category in ("plugins", "personal"):
            config = verified_file(home/"config.toml")
            if config:
                items.append({"label":"Codex settings", "path":str(config)})
    return items
