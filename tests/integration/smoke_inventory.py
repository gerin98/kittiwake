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
    put(home/"skills/harvest/SKILL.md", "---\nname: harvest\ndescription: A sample personal skill\n---\nTest.\n")
    put(root/".agents/plugins/marketplace.json", json.dumps({"name":"garden","plugins":[{
        "name":"orchard", "source":{"source":"local","path":"./plugins/orchard"},
        "policy":{"installation":"AVAILABLE","authentication":"ON_USE"}, "category":"Productivity"}]}))
    for directory in (root/"plugins/orchard", home/"plugins/cache/garden/orchard/1.0.0"):
        put(directory/".codex-plugin/plugin.json", json.dumps({"name":"orchard","version":"1.0.0",
            "description":"Sample plugin","skills":"./skills/","mcpServers":"./.mcp.json"}))
        put(directory/".mcp.json", json.dumps({"mcpServers":{
            "orchard_live":{"command":"/no-such-stdio-command"},
            "orchard_off":{"command":"/no-such-stdio-command","enabled":False}}}))
        for name in ("harvest","sibling"):
            put(directory/f"skills/{name}/SKILL.md", f"---\nname: {name}\ndescription: Example plugin skill\n---\nTest.\n")
    return home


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

    check_profile(root, home)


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
                for args in (["--check-plugins"], ["--check-profile-tools"]):
                    subprocess.run([binary, "--check-ui", "--check-skills", "--check-mcps", *args],
                                   check=True, timeout=90)
            run_tests(root, home)
