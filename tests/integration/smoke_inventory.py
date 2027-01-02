"""Exercise real Codex discovery, settings, reload and Undo in a disposable home.

This fixture has no credentials or external endpoints. All MCP launch paths are inert.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
from unittest.mock import patch

from backend.codex_client import codex_executable, public_items
from backend.editor import request, UNDO
from backend.mcp_inventory import read_servers
from backend.plugin_inventory import read_plugins
from backend.skill_inventory import read_skills


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fixture(root, executable):
    home = root/".codex"
    home.mkdir()
    binary = root/".local/bin/codex"
    binary.parent.mkdir(parents=True)
    binary.symlink_to(executable)
    put(home/"models_cache.json", json.dumps({"models":[{"slug":"sample", "visibility":"list",
        "supported_reasoning_levels":[{"effort":"medium"}]}]}))
    put(home/"config.toml", '''# Keep this comment and all unrelated settings
model_reasoning_effort = "medium"

[plugins."orchard@garden"]
enabled = true

[plugins."orchard@garden".mcp_servers.orchard_live.tools.example]
approval_mode = "prompt"

[mcp_servers.local_demo]
command = "/no-such-stdio-command"
args = ["never-display-this-argument"]

[mcp_servers.local_demo.env]
TEST_TOKEN = "never-display-this-token"

[mcp_servers."local_off"]
command = "/no-such-stdio-command"
enabled = false # keep inline comment
''')
    put(home/"everyday.config.toml", 'model_reasoning_effort = "medium"\n')
    put(home/"travel.config.toml", '''[mcp_servers.only_here]
url = "https://catalog.invalid/never-display-this-route?auth=never-display-this-token"
enabled = false
''')
    put(home/"skills/harvest/SKILL.md", "---\nname: harvest\ndescription: A sample personal skill\n---\nTest.\n")
    long_name = "long-" + "sample-" * 8 + "id"
    put(home/"skills"/long_name/"SKILL.md", f"---\nname: {long_name}\ndescription: A long path\n---\nTest.\n")
    put(root/".agents/plugins/marketplace.json", json.dumps({"name":"garden","plugins":[{
        "name":"orchard", "source":{"source":"local","path":"./plugins/orchard"},
        "policy":{"installation":"AVAILABLE","authentication":"ON_USE"}, "category":"Productivity"}]}))
    for directory in (root/"plugins/orchard", home/"plugins/cache/garden/orchard/1.0.0"):
        put(directory/".codex-plugin/plugin.json", json.dumps({"name":"orchard","version":"1.0.0",
            "interface":{"logo":"./assets/fruit.svg","logoDark":"./assets/fruit-dark.svg"},
            "description":"Sample plugin","skills":"./skills/","mcpServers":"./.mcp.json"}))
        for filename, color in (("fruit.svg", "#27994f"), ("fruit-dark.svg", "#92edaf")):
            put(directory/"assets"/filename, '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
                f'<circle cx="8" cy="8" r="6" fill="{color}"/></svg>')
        put(directory/".mcp.json", json.dumps({"mcpServers":{
            "orchard_live":{"command":"/no-such-stdio-command"},
            "orchard_off":{"command":"/no-such-stdio-command","enabled":False}}}))
        for name in ("harvest","sibling"):
            put(directory/f"skills/{name}/SKILL.md", f"---\nname: {name}\ndescription: Example plugin skill\n---\nTest.\n")
    return home


def check_blocked_children(home, scope, previous=None):
    for kind, personal, children in (("skills", "harvest", ("orchard:harvest", "orchard:sibling")),
                                     ("mcps", "local_demo", ("orchard_live", "orchard_off"))):
        data = request(home, dict(action=kind, scope=scope))
        assert not data["issues"]
        rows = {row["name"]:row for row in data[kind]}
        assert rows[personal]["editable"] and not rows[personal].get("disabledByPlugin")
        for name in children:
            row = rows[name]
            assert row["disabledByPlugin"] and not row["editable"] and not row["enabled"], (scope, name)
            assert (row["plugin"], row["pluginMarketplace"]) == ("orchard", "garden")
            if previous:
                assert row["key"] == previous[kind][name]["key"], (scope, kind, name)
        # Reject a stale child switch even if the UI hasn't refreshed since disabling the plugin.
        state = request(home, {"action":"load"})
        try:
            request(home, dict(action="preview", library=kind, scope=scope, revision=state["revision"],
                               changes=[dict(key=rows[children[0]]["key"], enabled=True)]))
        except ValueError:
            pass
        else:
            raise AssertionError("Disabled plugin allowed a child edit")


def run_tests(root, home):
    config = home/"config.toml"
    initial = config.read_bytes()
    profile = (home/"everyday.config.toml").read_bytes()

    def load(kind):
        if kind == "skills":
            rows, issues = read_skills(codex_executable(), root, home=home)
        elif kind == "plugins":
            rows, issues = read_plugins(codex_executable(), root, home, tomllib.loads(config.read_text()), details=True)
            orchard = next(r for r in rows if r["_pluginId"] == "orchard@garden")
            assert orchard["skills"] == ["orchard:harvest", "orchard:sibling"]
            assert orchard["servers"] == ["orchard_live", "orchard_off"]
        else:
            rows, issues = read_servers(codex_executable(), root, home, tomllib.loads(config.read_text()))
        assert not issues, kind
        public = json.dumps(public_items(rows))
        assert "never-display" not in public and "no-such-stdio-command" not in public
        if kind == "mcps":
            for row in rows:
                if row["name"] in ("orchard_live", "orchard_off"):
                    assert row["description"] and not row["endpoint"]
                    assert [loc["path"] for loc in row["locations"]] == [
                        str(home/"plugins/cache/garden/orchard/1.0.0/.mcp.json"), str(config)]
        return {item["name"]:item for item in rows}

    for kind, targets in (
        ("skills", {"harvest":False, "orchard:harvest":False, "skill-creator":False}),
        ("mcps", {"local_demo":False, "local_off":True, "orchard_live":False, "orchard_off":True}),
        ("plugins", {"orchard":False}),
    ):
        before = load(kind)
        if kind == "plugins":
            children = {library:load(library) for library in ("skills", "mcps")}
        assert targets.keys() <= before.keys(), (kind, list(before))
        for key in targets:
            assert before[key]["editable"], (key, before[key]["category"])
        original = {name:s["enabled"] for name,s in before.items()}
        state = request(home, {"action":"load"})
        changes = [{"key":before[name]["key"],"enabled":value} for name,value in targets.items()]
        plan = dict(library=kind, changes=changes, revision=state["revision"])
        preview = request(home, dict(plan, action="preview"))
        assert preview == {"files":["config.toml"],"removed":[]}
        assert config.read_bytes() == initial and not (home/UNDO).exists()
        result = request(home, dict(plan, action="save"))
        current = load(kind)
        assert {name:s["enabled"] for name,s in current.items()} == original | targets
        assert b"# keep inline comment" in config.read_bytes()
        assert (home/"everyday.config.toml").read_bytes() == profile
        if kind == "skills":
            assert current["orchard:sibling"]["enabled"]
            assert load("mcps")["orchard_live"]["enabled"]
        elif kind == "mcps":
            assert load("skills")["orchard:harvest"]["enabled"]
            assert tomllib.loads(config.read_text())["plugins"]["orchard@garden"]["enabled"] is True
        else:
            assert current["orchard"]["editable"] and current["orchard"]["marketplace"] == "garden"
            assert config.read_bytes() == initial.replace(b"enabled = true", b"enabled = false", 1)
            assert not load("skills").get("orchard:harvest", {}).get("enabled")
            assert not load("mcps").get("orchard_live", {}).get("enabled")
            check_blocked_children(home, "", children)
        saved, journal = config.read_bytes(), (home/UNDO).read_bytes()
        for stale in (dict(plan,action="save"), dict(plan,action="save",revision=result["revision"]),
                      dict(plan,action="save",revision=result["revision"],changes=[{"key":"bogus","enabled":False}])):
            try:
                request(home, stale)
            except ValueError:
                pass
            else:
                raise AssertionError("Stale switch accepted")
            assert config.read_bytes() == saved and (home/UNDO).read_bytes() == journal
        restored = request(home, dict(action="undo",revision=result["revision"]))
        assert restored["revision"] == state["revision"]
        assert config.read_bytes() == initial and not (home/UNDO).exists()
        assert {name:s["enabled"] for name,s in load(kind).items()} == original
        # Also re-enable via the switches. This exercises changing an existing flag.
        saved_state = request(home, dict(plan, action="save"))
        inverse = [dict(change, enabled=not change["enabled"]) for change in changes]
        request(home, dict(plan, action="save", changes=inverse, revision=saved_state["revision"]))
        assert {name:s["enabled"] for name,s in load(kind).items()} == original
        if kind == "plugins":
            assert config.read_bytes() == initial
            assert load("skills")["orchard:harvest"]["enabled"]
            assert load("mcps")["orchard_live"]["enabled"]
        config.write_bytes(initial)
        (home/UNDO).unlink()
        print(kind, "preview, save, CLI rediscovery, stale edits, sibling isolation and exact Undo passed")

    check_batch(home)
    check_profile(root, home)


def check_batch(home):
    profile, config = home/"everyday.config.toml", home/"config.toml"
    original = {path:path.read_bytes() for path in (profile, config)}
    state = request(home, {"action":"load"})

    def inventory(kind):
        data = request(home, dict(action=kind, scope="everyday"))
        assert not data["issues"]
        return {row["name"]:row for row in data[kind]}

    def catalog(kind):
        result = request(home, dict(action="catalog", kind=kind))
        assert not result["issues"]
        assert "never-display" not in json.dumps(result) and "no-such-stdio" not in json.dumps(result)
        assert all("editable" not in row and "enabled" not in row for row in result[kind])
        return {row["name"]:row for row in result[kind]}

    server = catalog("mcps")["only_here"]
    assert server["profile"] == "travel" and server["endpoint"] == "https://catalog.invalid"
    assert server["locations"] == [dict(label="Profile settings", path=str(home/"travel.config.toml"))]
    # Submit parent first and edit both a child and an independent item in each list.
    targets = {"plugins":{"orchard":False}, "skills":{"harvest":False, "orchard:harvest":False},
               "mcps":{"local_off":True, "orchard_off":True}}
    tools = {}
    for kind, edits in targets.items():
        rows = inventory(kind)
        tools[kind] = [dict(key=rows[name]["key"], enabled=enabled) for name, enabled in edits.items()]
    plan = dict(scope="everyday", revision=state["revision"], tools=tools)
    assert request(home, dict(plan, action="preview")) == {"files":[profile.name], "removed":[]}
    assert all(path.read_bytes() == data for path, data in original.items())
    saved = request(home, dict(plan, action="save"))
    assert set(json.loads((home/UNDO).read_bytes())) == {profile.name}
    assert not inventory("skills")["harvest"]["enabled"]
    assert inventory("mcps")["local_off"]["enabled"]
    check_blocked_children(home, "everyday")
    orchard = catalog("plugins")["orchard"]
    assert orchard["servers"] == ["orchard_live", "orchard_off"]
    assert orchard["icon"].startswith("data:image/svg+xml;base64,")
    assert orchard["iconDark"] != orchard["icon"]
    assert catalog("skills")["orchard:harvest"]["pluginMarketplace"] == "garden"
    assert catalog("mcps")["orchard_off"]["pluginMarketplace"] == "garden"
    switches = tomllib.loads(profile.read_text())
    assert switches["plugins"]["orchard@garden"]["mcp_servers"]["orchard_off"]["enabled"] is True
    assert any(r.get("name") == "orchard:harvest" and not r["enabled"] for r in switches["skills"]["config"])
    assert config.read_bytes() == original[config]
    assert request(home, dict(action="undo", revision=saved["revision"])) == state
    assert all(path.read_bytes() == data for path, data in original.items())

    # Also check the same choices with the plugin disabled globally, so catalog
    # discovery has to fall back to installed manifests.
    config.write_bytes(original[config].replace(b"enabled = true", b"enabled = false", 1))
    try:
        assert catalog("plugins")["orchard"]["icon"] == orchard["icon"]
        assert catalog("skills")["orchard:sibling"]["pluginMarketplace"] == "garden"
        assert catalog("mcps")["orchard_live"]["pluginMarketplace"] == "garden"
    finally:
        config.write_bytes(original[config])
    print("Combined tool save, child preferences, exact Undo and read-only catalog passed")


def check_profile(root, home):
    config, profile, sibling = home/"config.toml", home/"everyday.config.toml", home/"work.config.toml"
    put(sibling, '# Independent profile\nmodel_reasoning_effort = "medium"\n')
    # Enabling the personal skill in Everyday must not re-enable the unrelated plugin skill.
    put(config, config.read_text() + f'''
[[skills.config]]
path = {json.dumps(str(home/"skills/harvest/SKILL.md"))}
enabled = false

[[skills.config]]
name = "orchard:sibling"
enabled = false
''')
    untouched = {path:path.read_bytes() for path in (config, sibling)}

    def cli(*args):
        return subprocess.check_output([codex_executable(), "-p", "everyday", *args],
                                       cwd=root, text=True, timeout=20)

    def inventory(kind):
        data = request(home, dict(action=kind, scope="everyday"))
        assert not data["issues"]
        public = json.dumps(data)
        assert "never-display" not in public and "no-such-stdio-command" not in public
        return {item["name"]:item for item in data[kind]}

    def verify(kind, expected, overrides):
        rows = inventory(kind)
        if kind == "mcps":
            observed = {s["name"]:s["enabled"] for s in json.loads(cli("mcp", "list", "--json"))}
        else:
            prompt = cli("debug", "prompt-input")
            observed = {name:f"- {name}:" in prompt for name in expected}
        for name, enabled in expected.items():
            assert rows[name]["enabled"] is enabled and observed[name] is enabled, (kind, name)
            assert rows[name]["overridden"] is (name in overrides), (kind, name)
        assert all(path.read_bytes() == contents for path, contents in untouched.items())
        return rows

    for kind, defaults, targets in (
        ("mcps", {"local_demo":True, "local_off":False, "orchard_live":True, "orchard_off":False},
         {"local_demo":False, "local_off":True, "orchard_live":False}),
        ("skills", {"harvest":False, "orchard:harvest":True, "orchard:sibling":False},
         {"harvest":True, "orchard:harvest":False}),
    ):
        rows = inventory(kind)
        assert all(rows[name]["editable"] for name in targets)
        changes = [dict(key=rows[name]["key"], enabled=value) for name, value in targets.items()]
        before = profile.read_bytes()
        state = request(home, {"action":"load"})
        plan = dict(library=kind, scope="everyday", changes=changes, revision=state["revision"])
        assert request(home, dict(plan, action="preview")) == {"files":[profile.name], "removed":[]}
        assert profile.read_bytes() == before
        result = request(home, dict(plan, action="save"))
        saved = profile.read_bytes()
        assert b"never-display" not in saved and b"no-such-stdio-command" not in saved
        assert tomllib.loads(saved.decode())["model_reasoning_effort"] == "medium"
        verify(kind, defaults | targets, targets)
        reset = [dict(change, enabled=None) for change in changes]
        restored = request(home, dict(plan, action="save", revision=result["revision"], changes=reset))
        verify(kind, defaults, {})
        request(home, dict(action="undo", revision=restored["revision"]))
        assert profile.read_bytes() == saved
        verify(kind, defaults | targets, targets)
        print(kind, "profile switches, CLI agreement, inheritance, isolation and exact Undo passed")

    # Give each list an enabled and disabled plugin child, including overrides.
    put(profile, '''model_reasoning_effort = "medium"
[[skills.config]]
name = "orchard:harvest"
enabled = false
[[skills.config]]
name = "orchard:sibling"
enabled = true
[plugins."orchard@garden".mcp_servers.orchard_live]
enabled = false
[plugins."orchard@garden".mcp_servers.orchard_off]
enabled = true
''')
    before = profile.read_bytes()

    def verify_plugin(default, overridden):
        enabled = not default if overridden else default
        row = inventory("plugins")["orchard"]
        assert row["editable"] and row["enabled"] is enabled and row["overridden"] is overridden
        assert row["globalEnabled"] is default
        if enabled:
            skills = {"orchard:harvest":False, "orchard:sibling":True}
            servers = {"orchard_live":False, "orchard_off":True}
            skill_rows = verify("skills", skills, skills)
            rows = verify("mcps", servers, servers)
            assert skill_rows["orchard:harvest"]["pluginGlobalEnabled"] is default
            assert rows["orchard_live"]["pluginGlobalEnabled"] is default
            assert rows["orchard_live"]["globalEnabled"] is True
            assert rows["orchard_off"]["globalEnabled"] is False
        else:
            check_blocked_children(home, "everyday")
            assert "- orchard:" not in cli("debug", "prompt-input")
            assert not any(s["name"].startswith("orchard_") for s in json.loads(cli("mcp", "list", "--json")))
        assert all(path.read_bytes() == contents for path, contents in untouched.items())

    for default in (True, False):
        if not default:
            untouched[config] = untouched[config].replace(b"enabled = true", b"enabled = false", 1)
            config.write_bytes(untouched[config])
        profile.write_bytes(before)
        row = inventory("plugins")["orchard"]
        assert row["enabled"] is default and not row["overridden"]
        state = request(home, {"action":"load"})
        change = dict(key=row["key"], enabled=not default)
        plan = dict(library="plugins", scope="everyday", changes=[change], revision=state["revision"])
        assert request(home, dict(plan, action="preview")) == {"files":[profile.name], "removed":[]}
        assert profile.read_bytes() == before
        saved = request(home, dict(plan, action="save"))
        verify_plugin(default, True)
        overridden = profile.read_bytes()
        reset = request(home, dict(plan, action="save", revision=saved["revision"],
                                   changes=[dict(change, enabled=None)]))
        assert tomllib.loads(profile.read_text()) == tomllib.loads(before.decode())
        verify_plugin(default, False)
        request(home, dict(action="undo", revision=reset["revision"]))
        assert profile.read_bytes() == overridden
    print("plugins profile switches, blocked children, saved preferences, CLI agreement and Undo passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-ui", action="store_true", help="Also exercise the built app with the synthetic inventory.")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="kittiwake-switches-") as tmp:
        root = Path(tmp).resolve()
        home = fixture(root, codex_executable())
        with patch.dict(os.environ, {"HOME":str(root), "CODEX_HOME":str(home)}):
            if options.check_ui:
                (root/".local/bin/python3").symlink_to(sys.executable)
                binary = Path(__file__).resolve().parents[2]/"Kittiwake.app/Contents/MacOS/Kittiwake"
                args = [binary, "--check-ui", "--check-skills", "--check-mcps", "--check-plugins"]
                subprocess.run(args, check=True, timeout=90)
                profile = home/"everyday.config.toml"
                original = profile.read_text()
                put(profile, original + '\n[plugins."orchard@garden"]\nenabled = false\n')
                try:
                    subprocess.run([*args, "--check-profile-tools"], check=True, timeout=90)
                finally:
                    put(profile, original)
            run_tests(root, home)
