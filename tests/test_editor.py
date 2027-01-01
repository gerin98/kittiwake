"""Offline profile editor checks. Only disposable Codex homes are used."""
import base64
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from backend.editor import UNDO, request, write_one


ASTRA = "gpt-0.3-astra"
SOL = "gpt-0.2-sol"
LUNA = "gpt-0-luna"


def model(slug, efforts):
    return dict(slug=slug, display_name=slug, visibility="list",
                default_reasoning_level="medium",
                supported_reasoning_levels=[dict(effort=e, description=e) for e in efforts])


class ProfileTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name) / ".codex"
        (self.home / "agents").mkdir(parents=True)
        models = [model(ASTRA, ["low", "medium", "high", "ultra"]),
                  model(SOL, ["low", "medium", "high"]), model(LUNA, ["low", "medium"])]
        (self.home / "models_cache.json").write_text(json.dumps({"models": models}))
        settings = f'''model = "{ASTRA}"
model_reasoning_effort = "high"

[agents]
max_concurrent_threads_per_session = 4
default_subagent_reasoning_effort = "medium"
'''
        (self.home / "config.toml").write_text(settings + '''
[mcp_servers.sample.env]
API_TOKEN = "private-example-value"
''')
        self.everyday = self.home / "everyday.config.toml"
        self.everyday.write_text(settings + '\n[tui]\nanimations = false\n')
        self.agent = self.home / "agents/code_explorer.toml"
        self.agent.write_text(f'''name = "code_explorer"
description = "Trace dependencies."
model = "{SOL}"
model_reasoning_effort = "medium"
developer_instructions = "Cite the actual callers."
''')
        state = self.load()
        self.revision = state["revision"]
        self.draft = self.profile(state, "everyday")
        self.draft.update(name="focus", effort="ultra", limit=6, defaultModel=SOL,
                          defaultEffort="low")
        self.draft["roles"][0].update(model=ASTRA, effort="high")

    def load(self):
        return request(self.home, {"action": "load"})

    @staticmethod
    def profile(state, name):
        return next(p for p in state["profiles"] if p["name"] == name)

    def save(self, overwrite=False):
        return request(self.home, dict(action="save", profile=self.draft,
                                       revision=self.revision, overwrite=overwrite))

    def undo(self, revision):
        return request(self.home, dict(action="undo", revision=revision))

    def cli_error(self, **message):
        script = Path(__file__).resolve().parents[1] / "backend/editor.py"
        result = subprocess.run([sys.executable, "-I", "-B", str(script)],
                                env={"HOME": str(self.home.parent), "CODEX_HOME": str(self.home)},
                                input=json.dumps(message), capture_output=True, text=True,
                                timeout=10, check=True)
        self.assertEqual(result.stderr, "")
        response = json.loads(result.stdout)
        self.assertEqual(set(response), {"error"})
        error = response["error"]
        self.assertTrue(error.strip())
        self.assertNotIn(self.home.parent.name, error)
        self.assertNotIn("private-example-value", error)
        return error

    def test_cli_hides_filesystem_details(self):
        # Reading a directory as bytes raises OSError even for privileged test runs.
        cache = self.home / "models_cache.json"
        cache.unlink()
        cache.mkdir()
        error = self.cli_error(action="load")
        self.assertNotIn("Errno", error)
        self.assertTrue(cache.is_dir())

    def test_cli_hides_toml_parser_details(self):
        config = self.home / "config.toml"
        invalid = "[private-example-value]\n" * 2
        config.write_text(invalid)
        with self.assertRaises(tomllib.TOMLDecodeError) as raw:
            tomllib.loads(invalid)
        error = self.cli_error(action="load")
        self.assertNotIn(str(raw.exception), error)
        self.assertIn("toml", error.lower())
        self.assertEqual(config.read_text(), invalid)

    def test_cli_hides_undo_parser_details(self):
        journal = self.home / UNDO
        invalid = '{"private-example-value":'
        journal.write_text(invalid)
        journal.chmod(0o600)
        with self.assertRaises(json.JSONDecodeError) as raw:
            json.loads(invalid)
        error = self.cli_error(action="undo", revision=self.revision)
        self.assertNotIn(str(raw.exception), error)
        self.assertIn("undo", error.lower())
        self.assertEqual(journal.read_text(), invalid)

    def test_cli_preserves_recovery_guidance(self):
        stale = self.cli_error(action="save", revision="outdated", profile=self.draft)
        self.assertIn("reload", stale.lower())
        (self.home / "models_cache.json").unlink()
        self.assertIn("model picker", self.cli_error(action="load").lower())

    def test_named_profile_isolates_specialists_and_defaults(self):
        protected = [self.home / "config.toml", self.everyday, self.agent]
        before = [p.read_bytes() for p in protected]
        saved = self.save()
        state = self.load()
        focus = self.profile(state, "focus")
        for key in ("model", "effort", "limit", "defaultModel", "defaultEffort"):
            self.assertEqual(focus[key], self.draft[key])
        for name, model_name, effort in [("", SOL, "medium"), ("everyday", SOL, "medium"),
                                          ("focus", ASTRA, "high")]:
            role = self.profile(state, name)["roles"][0]
            self.assertEqual((role["name"], role["model"], role["effort"]),
                             ("code_explorer", model_name, effort))
        self.assertEqual([p.read_bytes() for p in protected], before)
        self.assertNotIn("private-example-value", json.dumps(state))
        self.assertNotIn("private-example-value", (self.home / "focus.config.toml").read_text())
        self.undo(saved["revision"])
        self.assertFalse((self.home / "focus.config.toml").exists())
        self.assertEqual([p.read_bytes() for p in protected], before)

    def test_replace_needs_consent_preserves_settings_and_undo_restores_bytes(self):
        before = self.everyday.read_bytes()
        self.draft["name"] = "everyday"
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(before, self.everyday.read_bytes())
        saved = self.save(overwrite=True)
        doc = tomllib.loads(self.everyday.read_text())
        self.assertEqual(doc["model_reasoning_effort"], "ultra")
        self.assertIs(doc["tui"]["animations"], False)
        self.undo(saved["revision"])
        self.assertEqual(before, self.everyday.read_bytes())

    def test_invalid_names_cannot_escape_home(self):
        for name in ("../escaped", "nested/profile", "bad\nname", "a.b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.draft["name"] = name
                self.save(overwrite=True)
        self.assertFalse((self.home.parent / "escaped.config.toml").exists())

    def test_invalid_model_effort_and_limit(self):
        for fields in ({"model": SOL, "effort": "ultra"}, {"model": "unknown"},
                       {"defaultModel": LUNA, "defaultEffort": "high"}, {"limit": 0}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                request(self.home, dict(action="save", profile={**self.draft, **fields},
                                        revision=self.revision, overwrite=False))
        self.draft["roles"][0].update(model=LUNA, effort="high")
        with self.assertRaises(ValueError):
            self.save()
        self.assertFalse((self.home / "focus.config.toml").exists())

    def test_stale_save_preserves_external_edits(self):
        self.draft["name"] = "everyday"
        changed = self.everyday.read_text().replace("= 4", "= 7")
        self.everyday.write_text(changed)
        with self.assertRaises(ValueError):
            self.save(overwrite=True)
        self.assertEqual(self.everyday.read_text(), changed)

    def test_symlinked_folder_is_rejected(self):
        root = self.home / "profile-editor-roles"
        root.mkdir()
        outside = self.home.parent / "outside"
        outside.mkdir()
        (root / "focus").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.save()
        self.assertFalse(list(outside.iterdir()))
        self.assertFalse((self.home / "focus.config.toml").exists())

    def test_global_edit_only_changes_intended_settings(self):
        config = self.home / "config.toml"
        journal = self.home / UNDO
        before = config.read_bytes()
        old_role = self.agent.read_bytes()
        self.draft["name"] = ""
        loaded = self.load()
        preview = request(self.home, dict(action="preview", revision=self.revision,
                                          profile=self.draft, overwrite=True))
        self.assertEqual(set(preview), {"files", "removed"})
        self.assertCountEqual(preview["files"], ["agents/code_explorer.toml", "config.toml"])
        self.assertEqual(preview["removed"], [])
        saved = self.save(overwrite=True)
        for path in (config, journal):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertIn(b"private-example-value", config.read_bytes())
        self.assertEqual(tomllib.loads(self.agent.read_text())["model"], ASTRA)
        restored = self.undo(saved["revision"])
        for response in (loaded, preview, saved, restored):
            payload = json.dumps(response)
            self.assertNotIn("private-example-value", payload)
            self.assertNotIn(base64.b64encode(before).decode(), payload)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(self.agent.read_bytes(), old_role)
        self.assertFalse(journal.exists())

    def test_partial_write_removes_temporary_settings_file(self):
        config = self.home / "config.toml"
        before = config.read_bytes()
        files = set(self.home.iterdir())
        create_temp = tempfile.NamedTemporaryFile

        def failing_temp(*args, **kwargs):
            handle = create_temp(*args, **kwargs)
            write = handle.write

            def partial(data):
                write(data[:8])
                raise OSError("simulated write failure")

            handle.write = partial
            return handle

        with patch("backend.editor.tempfile.NamedTemporaryFile", failing_temp):
            with self.assertRaisesRegex(OSError, "simulated write failure"):
                write_one(config, before, b"private-example-value")
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(set(self.home.iterdir()), files)

    def test_undo_preserves_external_edits(self):
        saved = self.save()
        target = self.home / "focus.config.toml"
        changed = target.read_text().replace('"ultra"', '"high"')
        target.write_text(changed)
        with self.assertRaises(ValueError):
            self.undo(saved["revision"])
        self.assertEqual(target.read_text(), changed)


if __name__ == "__main__":
    unittest.main()
