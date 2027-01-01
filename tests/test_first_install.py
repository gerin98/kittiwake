"""First use with only a local model catalog. No CLI, network, or real Codex home."""
import json
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from backend.editor import request


def model(slug, efforts, default):
    return {"slug": slug, "visibility": "list", "default_reasoning_level": default,
            "supported_reasoning_levels": [{"effort": level} for level in efforts]}


class FirstInstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.config = self.home / "config.toml"
        self.cache = self.home / "models_cache.json"
        self.models = [
            {**model("hidden", ["high"], "high"), "visibility": "hide"},
            model("sample-model", ["low", "medium"], "low"),
            model("alternate", ["medium"], "medium"),
        ]
        self.cache.write_text(json.dumps({"models": self.models}))

    def files(self):
        return {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}

    def load(self):
        return request(self.home, {"action": "load"})

    def save_and_undo(self, state, draft, target):
        before = self.files()
        message = dict(profile=draft, revision=state["revision"], overwrite=not draft["name"])
        preview = request(self.home, dict(message, action="preview"))
        self.assertEqual(preview["files"], [target.name])
        self.assertEqual(self.files(), before)
        request(self.home, dict(message, action="save"))
        after = self.load()
        self.assertTrue(after["undo"])
        self.assertEqual(tomllib.loads(target.read_text())["agents"]["max_concurrent_threads_per_session"],
                         draft["limit"])
        if target != self.config:
            self.assertFalse(self.config.exists())
        self.assertEqual(self.cache.read_bytes(), before[self.cache])
        request(self.home, dict(action="undo", revision=after["revision"]))
        self.assertEqual(self.files(), before)
        self.assertFalse(self.load()["undo"])

    def test_absent_config_load_preview_save_and_undo(self):
        before = self.files()
        state = self.load()
        self.assertEqual(self.files(), before)
        self.assertFalse((self.home / "agents").exists())
        global_profile, = state["profiles"]
        self.assertEqual(global_profile["name"], "")
        self.assertEqual(global_profile["roles"], [])
        self.assertEqual(global_profile["model"], "sample-model")
        self.assertEqual(global_profile["effort"], "low")
        self.save_and_undo(state, dict(global_profile, limit=7), self.config)
        self.assertFalse(self.config.exists())

    def test_empty_config_undo_preserves_empty_file(self):
        self.config.write_bytes(b"")
        state = self.load()
        global_profile, = state["profiles"]
        self.assertIn(global_profile["effort"], ("low", "medium"))
        self.save_and_undo(state, dict(global_profile, limit=8), self.config)
        self.assertEqual(self.config.read_bytes(), b"")

    def test_first_named_profile_does_not_create_global_settings(self):
        state = self.load()
        draft = dict(state["profiles"][0], name="focus", model="alternate", effort="medium", limit=6)
        self.save_and_undo(state, draft, self.home / "focus.config.toml")

    def test_existing_named_profile_without_config_still_has_global_first(self):
        (self.home / "a.config.toml").write_text('model = "alternate"\n')
        before = self.files()
        global_profile, named = self.load()["profiles"]
        self.assertEqual((global_profile["name"], named["name"]), ("", "a"))
        self.assertEqual((named["model"], named["effort"]), ("alternate", "medium"))
        self.assertEqual(self.files(), before)

    def test_config_created_after_load_even_if_empty_blocks_stale_save(self):
        state = self.load()
        self.config.write_bytes(b"")
        before = self.files()
        with self.assertRaises(ValueError):
            request(self.home, dict(action="save", revision=state["revision"], overwrite=True,
                                    profile=dict(state["profiles"][0], limit=7)))
        self.assertEqual(self.files(), before)

    def test_unsupported_default_falls_back_to_available_standard_effort(self):
        self.cache.write_text(json.dumps({"models": [model("only-model", ["low"], "high")]}))
        state = self.load()
        global_profile, = state["profiles"]
        self.assertEqual((global_profile["model"], global_profile["effort"]), ("only-model", "low"))
        self.save_and_undo(state, dict(global_profile, limit=5), self.config)

    def test_no_visible_models_does_not_create_settings(self):
        self.cache.write_text(json.dumps({"models": self.models[:1]}))
        before = self.files()
        with self.assertRaises(ValueError):
            self.load()
        self.assertEqual(self.files(), before)

    def test_missing_or_invalid_cache_gives_recovery_steps_without_creating_files(self):
        for contents in (None, "", "{}", "null"):
            with self.subTest(contents=contents):
                self.cache.unlink(missing_ok=True)
                if contents is not None:
                    self.cache.write_text(contents)
                before = self.files()
                with self.assertRaisesRegex(ValueError, "model picker"):
                    self.load()
                self.assertEqual(self.files(), before)

    def test_first_specialist_needs_no_global_config(self):
        before = self.files()
        state = self.load()
        role = dict(name="tester", new=True, model="", effort="", description="Review tests.",
                    instructions="Find gaps in coverage.")
        draft = dict(state["profiles"][0], roles=[role])
        message = dict(profile=draft, revision=state["revision"], overwrite=True)
        self.assertEqual(request(self.home, dict(message, action="preview"))["files"], ["agents/tester.toml"])
        self.assertEqual(self.files(), before)
        saved = request(self.home, dict(message, action="save"))
        self.assertEqual(saved["profiles"][0]["roles"][0]["name"], "tester")
        self.assertFalse(self.config.exists())
        request(self.home, dict(action="undo", revision=saved["revision"]))
        self.assertEqual(self.files(), before)

    def test_first_skill_switch_creates_config_only_on_save(self):
        before = self.files()
        record = dict(key="demo", enabled=True, editable=True, name="demo", category="personal",
                      _path=str(self.home/"skills/demo/SKILL.md"))
        message = dict(revision=self.load()["revision"], library="skills",
                       changes=[dict(key="demo", enabled=False)])
        with (
            patch("backend.library_config.codex_executable"),
            patch("backend.library_config.read_skills", return_value=([record], 0)),
        ):
            self.assertEqual(request(self.home, dict(message, action="preview"))["files"], ["config.toml"])
            self.assertEqual(self.files(), before)
            saved = request(self.home, dict(message, action="save"))
        self.assertEqual(tomllib.loads(self.config.read_text()),
                         {"skills":{"config":[{"path":record["_path"], "enabled":False}]}})
        request(self.home, dict(action="undo", revision=saved["revision"]))
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
