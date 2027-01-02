"""Check profile handling against the local CLI in an empty, disposable home."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib

from backend.codex_client import codex_executable
from backend.editor import request


def cli(home, *args):
    result = subprocess.run([str(codex_executable()), *args], cwd=home,
                            env=dict(os.environ, HOME=str(home), CODEX_HOME=str(home)),
                            text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr[:300]
    return result.stdout


def verify_roles(home, profile, expect_specialist, *flags):
    args = ["-p", profile] if profile else []
    prompt = cli(home, *args, *flags, "debug", "prompt-input")
    loaded = request(home, {"action":"load"})
    selected = next(p for p in loaded["profiles"] if p["name"] == profile)
    roles = {r["name"]:r for r in selected["roles"]}
    if selected["effort"] == "ultra":
        assert "Proactive multi-agent delegation is active" in prompt
    explorer = prompt.split("code_explorer: {", 1)[1].split("}", 1)[0]
    assert roles["code_explorer"]["model"] in explorer
    assert ("release_auditor: {" in prompt) == expect_specialist
    if expect_specialist:
        info = prompt.split("release_auditor: {", 1)[1].split("}", 1)[0]
        role = roles["release_auditor"]
        assert "Check release readiness" in info and role["model"] in info and role["effort"] in info
    print(profile or "global", "with" if expect_specialist else "without", "release_auditor")


def check_removal(source, name):
    # One undo point per home. Check removal and undo separately from installation and undo.
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        for pattern in ("*.toml", "*.json"):
            for path in source.rglob(pattern):
                target = home / path.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(path, target)
        original = {p:p.read_bytes() for p in home.rglob("*.toml")}
        loaded = request(home, {"action":"load"})
        draft = next(p for p in loaded["profiles"] if p["name"] == name)
        for role in draft["roles"]:
            role["remove"] = True
        message = dict(action="preview", profile=draft, revision=loaded["revision"], overwrite=True)
        assert len(request(home, message)["removed"]) == 2
        result = request(home, dict(message, action="save"))
        if name:
            # The private role disappears. The overridden role falls back to the shared one.
            verify_roles(home, name, False)
            verify_roles(home, "everyday", False)
        else:
            for args in ([], ["-p","everyday"]):
                prompt = cli(home, *args, "debug", "prompt-input")
                assert "release_auditor: {" not in prompt and "code_explorer: {" not in prompt
        request(home, dict(action="undo", revision=result["revision"]))
        assert original == {p:p.read_bytes() for p in home.rglob("*.toml")}
        verify_roles(home, name, True)
        print(name or "global", "specialist removal and undo verified")
        if name:
            loaded = request(home, {"action":"load"})
            renamed = request(home, dict(action="save", revision=loaded["revision"],
                                         renameProfile={"from":name, "to":"travel"}))
            verify_roles(home, "travel", True, "--cd", str(home))
            request(home, dict(action="undo", revision=renamed["revision"]))
            assert original == {p:p.read_bytes() for p in home.rglob("*.toml")}
            verify_roles(home, name, True)
            print(name, "profile rename and undo verified")


def check(home, name):
    original = {p:p.read_bytes() for p in home.rglob("*.toml")}
    loaded = request(home, {"action":"load"})
    draft = copy.deepcopy(loaded["profiles"][0])
    models = loaded["models"]
    lead = next((m for m in models if m["ultraDefault"]), models[0])
    helper = next((m for m in models if m != lead), lead)
    explorer = next((m for m in models if m not in (lead, helper)), lead)
    draft.update(name=name, model=lead["id"], limit=6, defaultModel=helper["id"],
                 effort="ultra" if lead["ultraDefault"] else lead["defaultEffort"],
                 ultraEffort=lead["defaultEffort"] if lead["ultraDefault"] else "")
    draft["roles"][0].update(model=explorer["id"], effort=explorer["defaultEffort"])
    draft["roles"].append(dict(name="release_auditor", new=True, description="Check release readiness.",
                               instructions="Check version codes.\nReport any blockers.",
                               model=helper["id"], effort=helper["defaultEffort"]))
    message = dict(action="preview", revision=loaded["revision"], profile=draft, overwrite=not name)
    print(request(home, message))
    result = request(home, dict(message, action="save"))
    # The catalog debugger accepts an override. The prompt check loads -p directly.
    if draft["ultraEffort"]:
        args = ["debug","models"]
        if name:
            ref = tomllib.loads((home/f"{name}.config.toml").read_text())["model_catalog_json"]
            args.extend(["-c","model_catalog_json=" + json.dumps(ref)])
        catalog = json.loads(cli(home, *args))["models"]
        actual = next(m for m in catalog if m["slug"] == draft["model"])
        assert actual["multi_agent_reasoning_effort"] == draft["ultraEffort"]
    verify_roles(home, name, True)
    verify_roles(home, "everyday", not name)
    check_removal(home, name)
    request(home, dict(action="undo", revision=result["revision"]))
    assert original == {p:p.read_bytes() for p in home.rglob("*.toml")}
    assert not list((home/"profile-editor-catalogs").glob("*.json"))


def run(home):
    # Ask the CLI in an isolated home for its bundled models. Never copy a user's cache.
    (home/"models_cache.json").write_text(cli(home, "debug", "models"))
    models = request(home, {"action":"load"})["models"]
    model, helper = models[0], models[min(1, len(models)-1)]
    (home/"agents").mkdir()
    # Leave effort inherited so the draft creates an override even with a single model.
    (home/"agents/code_explorer.toml").write_text(
        'name="code_explorer"\ndescription="Trace the current code path."\n'
        'developer_instructions="Find affected files."\n'
        f'model={json.dumps(helper["id"])}\n')
    for config in ("config.toml", "everyday.config.toml"):
        (home/config).write_text(f'model={json.dumps(model["id"])}\n'
                                 f'model_reasoning_effort={json.dumps(model["defaultEffort"])}\n')
    check(home, "focus")
    check(home, "")
    loaded = request(home, {"action":"load"})
    draft = dict(loaded["profiles"][0], autoDelegate=True)
    saved = request(home, dict(action="save", profile=draft, revision=loaded["revision"], overwrite=True))
    for args in ([], ["-p", "everyday"]):
        prompt = cli(home, *args, "debug", "prompt-input")
        assert "Automatic specialist delegation" in prompt
        # The native specialist description should appear only in the role definition.
        assert prompt.count("Trace the current code path.") == 1
    request(home, dict(action="undo", revision=saved["revision"]))
    assert not (home/"AGENTS.md").exists()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp).resolve())
