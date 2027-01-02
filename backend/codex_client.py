"""Read-only Codex discovery. Keep the native app server on local stdio."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import select
import subprocess
import time


def codex_env(home, executable):
    env = os.environ.copy()
    if home is not None:
        env["CODEX_HOME"] = str(home)
    # An npm launcher can use /usr/bin/env node. Finder may omit its sibling
    # runtime and Homebrew even when we found the Codex launcher directly.
    paths = os.get_exec_path(env)
    folder = Path(executable).parent
    if folder.is_absolute():
        paths.append(str(folder))
    paths.extend(["/opt/homebrew/bin", "/usr/local/bin"])
    env["PATH"] = os.pathsep.join(dict.fromkeys(paths))
    return env


def included_plugin(plugin_id):
    return plugin_id.partition("@")[2] in {"openai-bundled", "openai-primary-runtime"}


def record_key(*values):
    # The UI gets an opaque identifier. Resolve it against fresh records at save time.
    return hashlib.sha256(json.dumps(values, ensure_ascii=True).encode()).hexdigest()


def public_items(records, *, global_plugins=None):
    result = []
    for item in records:
        fields = {k:v for k,v in item.items() if not k.startswith("_")}
        if item.get("plugin") and "@" in item.get("_pluginId", ""):
            fields["pluginMarketplace"] = item["_pluginId"].partition("@")[2]
            # A pending "Use global" must follow later default saves and Undo
            # even when the Plugins page hasn't been opened in this profile.
            settings = (global_plugins or {}).get(item["_pluginId"])
            if isinstance(settings, dict) and type(settings.get("enabled")) is bool:
                fields["pluginGlobalEnabled"] = settings["enabled"]
        result.append(fields)
    return result


def codex_executable():
    home = Path.home()
    candidates = [home/".local/bin/codex", home/".codex/packages/standalone/current/bin/codex",
                  Path("/opt/homebrew/bin/codex"), Path("/usr/local/bin/codex"),
                  home/"Applications/Codex.app/Contents/Resources/codex",
                  Path("/Applications/Codex.app/Contents/Resources/codex")]
    candidates.extend(Path(folder)/"codex" for folder in os.get_exec_path() if Path(folder).is_absolute())
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return path
    raise FileNotFoundError("Codex CLI is unavailable.")


def plugin_options(profile):
    # Forward only activation flags. Keep private server settings off the command line.
    plugins = [f'{json.dumps(key, ensure_ascii=False)} = {{enabled = {str(value["enabled"]).lower()}}}'
               for key, value in profile.get("plugins", {}).items() if type(value.get("enabled")) is bool]
    return ["-c", "plugins={" + ", ".join(plugins) + "}"] if plugins else []


def with_server(executable, cwd, query, timeout=10, home=None, *, profile=None):
    # Local, read-only queries. No TCP listener, conversation, model call or shell.
    # app-server doesn't accept -p. Forward only switches that change discovery.
    options = plugin_options(profile) if profile else []
    if profile:
        bundled = profile.get("skills", {}).get("bundled", {}).get("enabled")
        if type(bundled) is bool:
            options.extend(["-c", "skills.bundled.enabled=" + str(bundled).lower()])
    process = subprocess.Popen([str(executable), *options, "app-server", "--stdio"], cwd=cwd,
                               env=codex_env(home, executable),
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + timeout
    pending = bytearray()

    def send(method, params, request_id=None):
        packet = {"method":method, "params":params}
        if request_id is not None:
            packet["id"] = request_id
        process.stdin.write((json.dumps(packet) + "\n").encode())
        process.stdin.flush()

    def receive(request_id):
        while time.monotonic() < deadline:
            if b"\n" not in pending:
                remaining = max(0, deadline-time.monotonic())
                if not select.select([process.stdout], [], [], remaining)[0]:
                    break
                block = os.read(process.stdout.fileno(), 65536)
                if not block:
                    raise ValueError("Codex stopped before returning its inventory.")
                pending.extend(block)
                if len(pending) > 32 * 1024 * 1024:
                    raise ValueError("Inventory exceeded the response limit.")
                continue
            line, _, rest = pending.partition(b"\n")
            pending[:] = rest
            response = json.loads(line)
            if response.get("id") == request_id and "method" not in response:
                if "error" in response:
                    raise ValueError("Codex could not read the inventory.")
                return response["result"]
        raise TimeoutError("Codex did not respond in time.")

    try:
        # The build includes the same plist alongside the Python sources.
        with (Path(__file__).resolve().parents[1]/"macos/Info.plist").open("rb") as source:
            version = plistlib.load(source)["CFBundleShortVersionString"]
        send("initialize", {"clientInfo":{"name":"kittiwake", "title":"Kittiwake", "version":version}}, 1)
        receive(1)
        send("initialized", {})
        seq = 1

        def call(method, params):
            nonlocal seq
            if method not in ("skills/list", "plugin/installed", "plugin/read"):
                raise ValueError("Unknown inventory request.")
            seq += 1
            send(method, params, seq)
            return receive(seq)

        return query(call)
    finally:
        process.stdin.close()
        process.stdout.close()
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
