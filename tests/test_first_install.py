"""First use with only a local model catalog. No CLI, network, or real Codex home."""
import json
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from backend.editor import UNDO, request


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

    def test_clear_undo_removes_only_the_confirmed_copy_without_reading_it(self):
        state = self.load()
        draft = dict(state["profiles"][0], limit=7)
        saved = request(self.home, dict(action="save", profile=draft, revision=state["revision"]))
        backup = self.home / UNDO
        before = self.files()
        before.pop(backup)
        read = Path.read_bytes

        def read_settings(path):
            self.assertNotEqual(path, backup, "Only save and restore need the undo contents")
            return read(path)

        with patch.object(Path, "read_bytes", read_settings):
            self.assertEqual(self.load()["undoVersion"], saved["undoVersion"])
            preview = request(self.home, dict(action="preview", profile=dict(draft, limit=9),
                                             overwrite=True, revision=saved["revision"]))
            self.assertEqual(preview, {"files": ["config.toml"], "removed": []})
            result = request(self.home, dict(action="clearUndo", revision=saved["revision"],
                                            undoVersion=saved["undoVersion"]))
        self.assertEqual(result, {"undo": False, "undoVersion": None})
        self.assertEqual(self.files(), before)
        self.assertFalse(self.load()["undo"])
        self.assertEqual(self.load()["revision"], saved["revision"])

    def test_clear_undo_rejects_missing_confirmation_stale_state_and_replaced_files(self):
        backup = self.home / UNDO
        backup.write_bytes(b"old copy")
        state = self.load()
        message = dict(action="clearUndo", revision=state["revision"], undoVersion=state["undoVersion"])
        for changed in (dict(undoVersion=None), dict(revision="outdated")):
            with self.assertRaises(ValueError):
                request(self.home, message | changed)
            self.assertEqual(backup.read_bytes(), b"old copy")
        other = self.home / "new-copy"
        other.write_bytes(b"new copy")
        other.replace(backup)
        with self.assertRaises(ValueError):
            request(self.home, message)
        self.assertEqual(backup.read_bytes(), b"new copy")
        backup.unlink()
        backup.symlink_to(self.cache)
        original = self.cache.read_bytes()
        self.assertFalse(self.load()["undo"])
        with self.assertRaises(ValueError):
            request(self.home, message)
        self.assertTrue(backup.is_symlink())
        self.assertEqual(self.cache.read_bytes(), original)

    def test_second_window_cannot_write_between_confirmation_check_and_deletion(self):
        state = self.load()
        first = dict(state["profiles"][0], limit=7)
        saved = request(self.home, dict(action="save", profile=first, revision=state["revision"]))
        undo = dict(revision=saved["revision"], undoVersion=saved["undoVersion"])
        edit = dict(action="save", revision=saved["revision"], overwrite=True, profile=dict(first, limit=9))
        unlink = Path.unlink

        def during_delete(path):
            self.assertEqual(path, self.home / UNDO)
            for message in (edit, dict(undo, action="undo"), dict(undo, action="clearUndo")):
                with self.assertRaisesRegex(ValueError, "Another window"):
                    request(self.home, message)
            unlink(path)

        with patch.object(Path, "unlink", during_delete):
            request(self.home, dict(undo, action="clearUndo"))
        self.assertFalse((self.home / UNDO).exists())
        self.assertEqual(self.load()["profiles"][0]["limit"], 7)
        # The lock ends with the request, and a later save creates a fresh undo copy.
        updated = request(self.home, edit)
        self.assertTrue(updated["undo"])
        self.assertEqual(updated["undoVersion"], self.load()["undoVersion"])

    def test_replacing_an_undo_copy_reports_the_new_version_on_save(self):
        state = self.load()
        first = dict(state["profiles"][0], limit=7)
        saved = request(self.home, dict(action="save", profile=first, revision=state["revision"]))
        updated = request(self.home, dict(action="save", revision=saved["revision"],
                                          overwrite=True, profile=dict(first, limit=9)))
        self.assertNotEqual(updated["undoVersion"], saved["undoVersion"])
        self.assertEqual(updated["undoVersion"], self.load()["undoVersion"])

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
        for action in ("load", "firstLaunch"):
            with self.assertRaises(ValueError):
                request(self.home, {"action":action})
        self.assertEqual(self.files(), before)

    def test_missing_or_invalid_cache_gives_recovery_steps_without_creating_files(self):
        for contents in (None, "", "{}", "null"):
            with self.subTest(contents=contents):
                self.cache.unlink(missing_ok=True)
                if contents is not None:
                    self.cache.write_text(contents)
                before = self.files()
                for action in ("load", "firstLaunch"):
                    with self.assertRaisesRegex(ValueError, "model picker"):
                        request(self.home, {"action":action})
                self.assertEqual(self.files(), before)

    def test_first_launch_discovers_existing_specialists_and_tracks_changes_without_config(self):
        agents = self.home/"agents"
        agents.mkdir()
        existing = agents/"custom.toml"
        existing.write_text('name = "custom"\ndescription = "Find defects."\ndeveloper_instructions = "Read tests."\n')
        original = self.files()
        state = request(self.home, {"action":"firstLaunch"})
        self.assertEqual(state["delegationSetup"], "added")
        self.assertFalse(state["undo"])
        guide = self.home/"AGENTS.md"
        rule = guide.read_bytes()
        self.assertNotIn(b"custom", rule)
        self.assertEqual(self.files(), original | {guide:rule})
        profile, = state["profiles"]
        role, = profile["roles"]
        self.assertEqual((role["name"], role["source"]), ("custom", "agents/custom.toml"))
        role["remove"] = True
        profile["roles"].append(dict(name="tester", new=True, model="", effort="",
                                     description="Review tests.", instructions="Find gaps."))
        message = dict(profile=profile, revision=state["revision"], overwrite=True)
        preview = request(self.home, dict(message, action="preview"))
        self.assertCountEqual(preview["files"], ["agents/custom.toml", "agents/tester.toml"])
        saved = request(self.home, dict(message, action="save"))
        self.assertEqual([role["name"] for role in self.load()["profiles"][0]["roles"]], ["tester"])
        self.assertFalse(self.config.exists())
        self.assertEqual(guide.read_bytes(), rule)
        request(self.home, dict(action="undo", revision=saved["revision"]))
        self.assertEqual(self.files(), original | {guide:rule})

    def test_first_specialist_needs_no_global_config(self):
        state = request(self.home, {"action":"firstLaunch"})
        self.assertEqual(state["delegationSetup"], "added")
        before = self.files()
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
