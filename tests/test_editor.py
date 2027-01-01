"""Offline profile editor checks. Only disposable Codex homes are used."""
import json
from pathlib import Path
import tempfile
import tomllib
import unittest

from backend.editor import request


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
        before = (self.home / "config.toml").read_bytes()
        old_role = self.agent.read_bytes()
        self.draft["name"] = ""
        saved = self.save(overwrite=True)
        self.assertIn(b"private-example-value", (self.home / "config.toml").read_bytes())
        self.assertNotIn("private-example-value",json.dumps(saved))
        self.assertEqual(tomllib.loads(self.agent.read_text())["model"], ASTRA)
        self.undo(saved["revision"])
        self.assertEqual((self.home / "config.toml").read_bytes(),before)
        self.assertEqual(self.agent.read_bytes(),old_role)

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
