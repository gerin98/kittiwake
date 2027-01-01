"""Offline coverage for reasoning modes and profile-local model catalogs."""
import json
from pathlib import Path
import tomllib
import unittest

from backend.editor import request
from backend.profile_catalog import catalog_path
from tests import test_editor as fixtures


class ModeTests(unittest.TestCase):
    load = fixtures.ProfileTests.load
    profile = staticmethod(fixtures.ProfileTests.profile)
    save = fixtures.ProfileTests.save
    undo = fixtures.ProfileTests.undo

    def setUp(self):
        fixtures.ProfileTests.setUp(self)
        self.cache = self.home / "models_cache.json"
        self.astra = fixtures.model(fixtures.ASTRA, [
            "low", "medium", "high", "xhigh", "max", "ultra", "persistent",
        ])
        self.astra.update(multi_agent_reasoning_effort="xhigh", context_window=500000)
        sol = fixtures.model(fixtures.SOL, ["low", "medium", "high", "ultra"])
        sol["multi_agent_reasoning_effort"] = "high"
        hidden = fixtures.model("hidden-helper", ["medium"])
        hidden["visibility"] = "hide"
        self.catalog = [self.astra, sol, hidden]
        self.cache.write_text(json.dumps({"models": self.catalog, "etag": "cache-only"}))
        self.focus = self.home / "focus.config.toml"
        self.revision = self.load()["revision"]

    def select(self, name):
        state = self.load()
        self.revision = state["revision"]
        self.draft = self.profile(state, name)

    def snapshot(self, config):
        path = Path(tomllib.loads(config.read_text())["model_catalog_json"])
        return self.home / path

    def test_modes_without_override_use_codex_defaults(self):
        listed = {m["id"]: m for m in self.load()["models"]}
        self.assertEqual(listed[fixtures.ASTRA]["ultraDefault"], "xhigh")
        self.assertEqual(listed[fixtures.SOL]["ultraDefault"], "high")
        for effort in ("high", "persistent", "ultra"):
            with self.subTest(effort=effort):
                self.draft.update(name=effort, effort=effort)
                self.draft.pop("ultraEffort", None)
                self.save()
                doc = tomllib.loads((self.home / f"{effort}.config.toml").read_text())
                self.assertEqual(doc["model_reasoning_effort"], effort)
                self.assertNotIn("model_catalog_json", doc)
                self.select(effort)
                self.assertEqual(self.draft["effort"], effort)
                self.assertFalse(self.draft.get("ultraEffort"))

    def test_preview_and_save_change_only_selected_model_in_private_copy(self):
        protected = [self.home / "config.toml", self.everyday, self.cache, self.agent]
        original = [p.read_bytes() for p in protected]
        self.draft["ultraEffort"] = "high"
        preview = request(self.home, dict(action="preview", profile=self.draft,
                                          revision=self.revision, overwrite=False))
        self.assertFalse(self.focus.exists())
        self.assertEqual(list(self.home.rglob("*.json")), [self.cache])
        saved = self.save()
        path = self.snapshot(self.focus)
        self.assertIn(str(path.relative_to(self.home)), preview["files"])
        expected = [{**self.astra, "multi_agent_reasoning_effort": "high"}, *self.catalog[1:]]
        snapshot = json.loads(path.read_bytes())
        self.assertEqual(snapshot["models"], expected)
        self.assertEqual(snapshot["_kittiwake"]["effort"], "high")
        self.assertEqual([p.read_bytes() for p in protected], original)
        self.select("focus")
        self.assertEqual(self.draft["effort"], "ultra")
        self.assertEqual(self.draft["ultraEffort"], "high")
        self.undo(saved["revision"])
        self.assertFalse(self.focus.exists())
        self.assertFalse(path.exists())
        self.assertEqual([p.read_bytes() for p in protected], original)

    def test_revert_or_change_mode_removes_override_and_undo_restores_it(self):
        self.draft["ultraEffort"] = "medium"
        self.save()
        path = self.snapshot(self.focus)
        before = [p.read_bytes() for p in (self.focus, path)]
        for effort in ("ultra", "persistent", "high"):
            with self.subTest(effort=effort):
                self.select("focus")
                self.draft.update(effort=effort, ultraEffort="")
                saved = self.save(overwrite=True)
                self.assertNotIn("model_catalog_json", tomllib.loads(self.focus.read_text()))
                self.assertFalse(path.exists())
                self.undo(saved["revision"])
                self.assertEqual([p.read_bytes() for p in (self.focus, path)], before)

    def test_reject_unsupported_mode_or_underlying_effort(self):
        for model, mode, underlying in [
            (fixtures.ASTRA, "persistent", "high"),
            (fixtures.ASTRA, "high", "medium"),
            (fixtures.ASTRA, "ultra", "ultra"),
            (fixtures.ASTRA, "ultra", "persistent"),
            (fixtures.SOL, "ultra", "max"),
            (fixtures.SOL, "persistent", ""),
        ]:
            with self.subTest(model=model, mode=mode, underlying=underlying):
                self.draft.update(model=model, effort=mode, ultraEffort=underlying)
                with self.assertRaises(ValueError):
                    self.save()
        self.assertFalse(self.focus.exists())
        self.assertEqual(list(self.home.rglob("*.json")), [self.cache])

    def test_managed_catalog_edits_block_even_freshly_requested_undo(self):
        self.draft["ultraEffort"] = "medium"
        self.save()
        path = self.snapshot(self.focus)
        edited = path.read_bytes() + b"\n"
        path.write_bytes(edited)
        with self.assertRaises(ValueError):
            self.undo(self.load()["revision"])
        self.assertTrue(self.focus.exists())
        self.assertEqual(path.read_bytes(), edited)

    def test_leave_user_owned_catalog_and_reference_intact(self):
        external = self.home.parent / "manual-catalog.json"
        external.write_text(json.dumps({"models": self.catalog}))
        self.everyday.write_text(f'model_catalog_json = {json.dumps(str(external))}\n'
                                 + self.everyday.read_text())
        before = [p.read_bytes() for p in (self.everyday, external)]
        with self.assertRaises(ValueError):
            self.select("everyday")
            self.draft.update(effort="ultra", ultraEffort="high")
            self.save(overwrite=True)
        self.assertEqual([p.read_bytes() for p in (self.everyday, external)], before)

    def test_model_cache_refresh_and_undo(self):
        self.draft.update(ultraEffort="medium")
        self.save()
        path = self.snapshot(self.focus)
        old = path.read_bytes()
        self.select("focus")
        self.astra["context_window"] = 1000000
        self.cache.write_text(json.dumps({"models": self.catalog}))
        with self.assertRaisesRegex(ValueError, "Reload"):
            self.save(overwrite=True)
        self.select("focus")
        self.assertTrue(self.draft["catalogStale"])
        saved = self.save(overwrite=True)
        self.assertFalse(self.profile(saved, "focus")["catalogStale"])
        self.assertEqual(json.loads(path.read_bytes())["models"][0]["context_window"], 1000000)
        self.undo(saved["revision"])
        self.assertEqual(path.read_bytes(), old)

    def test_existing_unowned_file_and_symlink_are_protected(self):
        path = self.home / catalog_path("focus")
        path.parent.mkdir()
        path.write_bytes(b"personal file")
        self.select("everyday")
        self.draft.update(name="focus", effort="ultra", ultraEffort="high")
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(path.read_bytes(), b"personal file")
        path.unlink()
        path.symlink_to(self.cache)
        with self.assertRaises(ValueError):
            self.load()
        self.assertFalse(self.focus.exists())

    def test_external_change_of_mode_leaves_reasoning_editable(self):
        self.draft.update(ultraEffort="xhigh")
        self.save()
        path = self.snapshot(self.focus)
        self.focus.write_text(self.focus.read_text().replace('"ultra"', '"high"'))
        self.select("focus")
        self.assertEqual(self.draft["ultraEffort"], "")
        self.assertEqual(self.draft["catalogEffort"], "xhigh")
        self.draft["effort"] = "medium"
        self.save(overwrite=True)
        self.assertFalse(path.exists())

    def test_global_and_named_pins_stay_independent(self):
        self.draft.update(name="", ultraEffort="low")
        self.save(overwrite=True)
        root = self.snapshot(self.home / "config.toml")
        root_before = root.read_bytes()
        self.select("everyday")
        self.assertEqual(self.draft["ultraEffort"], "")
        self.draft.update(effort="ultra", ultraEffort="high")
        self.save(overwrite=True)
        named = self.snapshot(self.everyday)
        self.assertNotEqual(named, root)
        self.assertEqual(root.read_bytes(), root_before)
        self.select("everyday")
        self.draft["ultraEffort"] = ""
        self.save(overwrite=True)
        self.assertFalse(named.exists())
        self.assertEqual(root.read_bytes(), root_before)

    def test_shared_alias_blocks_removal_and_undo(self):
        self.draft.update(ultraEffort="high")
        self.save()
        path = self.snapshot(self.focus)
        before = path.read_bytes()
        other = self.home / "shared.config.toml"
        for alias in (str(path), "./"+catalog_path("focus")):
            other.write_text(f'model_catalog_json = {json.dumps(alias)}\n')
            self.select("focus")
            self.draft.update(ultraEffort="")
            with self.assertRaisesRegex(ValueError, "also uses"):
                self.save(overwrite=True)
            with self.assertRaisesRegex(ValueError, "also uses"):
                self.undo(self.revision)
            self.assertEqual(path.read_bytes(), before)
            self.assertTrue(self.focus.is_file())

    def test_switching_lead_outside_editor_allows_rebinding(self):
        self.draft.update(ultraEffort="medium")
        self.save()
        self.focus.write_text(self.focus.read_text().replace(fixtures.ASTRA, fixtures.SOL, 1))
        self.select("focus")
        self.assertEqual(self.draft["catalogModel"], fixtures.ASTRA)
        self.assertEqual(self.draft["ultraEffort"], "")
        self.draft.update(ultraEffort="high")
        self.save(overwrite=True)
        self.select("focus")
        self.assertEqual(self.draft["catalogModel"], fixtures.SOL)
        self.assertEqual(self.draft["ultraEffort"], "high")


if __name__ == "__main__":
    unittest.main()
