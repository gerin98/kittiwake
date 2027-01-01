"""Offline coverage for global and profile-only specialist creation."""
import json
import tomllib
import unittest

from backend.editor import request
from tests import test_editor as fixtures


NAME = "release_auditor"
DESCRIPTION = 'Check "release" builds & regressions.'
INSTRUCTIONS = (
    'Inspect “release” builds 🚀 and verify paths like C:\\project.\n'
    'Treat these lines as text, including """ and single quotes.\n'
    '[agents]\nmodel = "not-a-setting" # literal\n'
    'Report the résumé in 日本語.'
)


class SpecialistTests(unittest.TestCase):
    load = fixtures.ProfileTests.load
    profile = staticmethod(fixtures.ProfileTests.profile)
    save = fixtures.ProfileTests.save
    undo = fixtures.ProfileTests.undo

    def setUp(self):
        fixtures.ProfileTests.setUp(self)
        self.shared = self.home / "agents" / f"{NAME}.toml"
        self.scoped = self.home / "profile-editor-roles" / "everyday" / f"{NAME}.toml"
        self.select("")

    def select(self, name):
        state = self.load()
        self.revision = state["revision"]
        self.draft = self.profile(state, name)

    def add(self, **kwargs):
        role = dict(name=NAME, description=DESCRIPTION, instructions=INSTRUCTIONS,
                    model="", effort="", new=True)
        role.update(kwargs)
        self.draft["roles"].append(role)
        return role

    def files(self):
        return {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}

    def preview(self):
        before = self.files()
        result = request(self.home, dict(action="preview", profile=self.draft,
                                         revision=self.revision, overwrite=True))
        self.assertEqual(self.files(), before)
        return result["files"]

    def role(self, name):
        return next(r for r in self.profile(self.load(), name)["roles"] if r["name"] == NAME)

    def test_global_inherits_defaults_and_round_trips_literal_instructions(self):
        original = self.files()
        self.add()
        source = str(self.shared.relative_to(self.home))
        self.assertIn(source, self.preview())
        saved = self.save(overwrite=True)
        doc = tomllib.loads(self.shared.read_text())
        self.assertEqual(doc, dict(name=NAME, description=DESCRIPTION,
                                   developer_instructions=INSTRUCTIONS))
        for profile in ("", "everyday"):
            role = self.role(profile)
            self.assertEqual((role["source"], role["instructions"], role["description"]),
                             (source, INSTRUCTIONS, DESCRIPTION))
            self.assertEqual((role["model"], role["effort"]), ("", ""))
        self.undo(saved["revision"])
        self.assertEqual(self.files(), original)

    def test_named_specialist_is_isolated_and_reversible(self):
        self.select("everyday")
        original = self.files()
        self.add(model=fixtures.SOL, effort="high")
        source = str(self.scoped.relative_to(self.home))
        self.assertEqual(set(self.preview()), {source, self.everyday.name})
        saved = self.save(overwrite=True)
        settings = tomllib.loads(self.everyday.read_text())["agents"][NAME]
        self.assertEqual(settings["config_file"], source)
        self.assertEqual(settings["description"], DESCRIPTION)
        role = self.role("everyday")
        self.assertEqual((role["source"], role["model"], role["effort"]),
                         (source, fixtures.SOL, "high"))
        self.assertEqual(role["instructions"], INSTRUCTIONS)
        self.assertNotIn(NAME, [r["name"] for r in self.profile(self.load(), "")["roles"]])
        self.assertFalse(self.shared.exists())
        for path in (self.home / "config.toml", self.agent):
            self.assertEqual(path.read_bytes(), original[path])
        self.undo(saved["revision"])
        self.assertEqual(self.files(), original)

    def test_change_model_after_saving_keeps_instructions(self):
        self.select("everyday")
        self.add()
        self.save(overwrite=True)
        before = self.scoped.read_bytes()
        self.select("everyday")
        role = next(r for r in self.draft["roles"] if r["name"] == NAME)
        role.update(model=fixtures.LUNA, effort="low")
        saved = self.save(overwrite=True)
        doc = tomllib.loads(self.scoped.read_text())
        self.assertEqual((doc["model"], doc["model_reasoning_effort"]), (fixtures.LUNA, "low"))
        self.assertEqual(doc["developer_instructions"], INSTRUCTIONS)
        self.undo(saved["revision"])
        self.assertEqual(self.scoped.read_bytes(), before)

    def test_reject_invalid_specialists_before_writing(self):
        cache = self.home / "models_cache.json"
        catalog = json.loads(cache.read_bytes())
        catalog["models"][0]["supported_reasoning_levels"].append({"effort": "persistent"})
        cache.write_text(json.dumps(catalog))
        names = ["", "../escape", "nested/path", "x.y", "bad\nname", "code_explorer", "CODE_explorer",
                 "Worker", "explorer", "default", "max_threads", "max_depth", "interrupt_message",
                 "job_max_runtime_seconds",
                 "enabled", "max_concurrent_threads_per_session", "default_subagent_model",
                 "default_subagent_reasoning_effort"]
        cases = [dict(name=name) for name in names] + [
            dict(instructions=" \t\n "), dict(description=" "), dict(model="unknown"),
            dict(model=fixtures.LUNA, effort="high"),
            dict(model=fixtures.ASTRA, effort="ultra"),
            dict(model=fixtures.ASTRA, effort="persistent"),
        ]
        before = self.files()
        for fields in cases:
            with self.subTest(fields=fields):
                self.select("everyday")
                self.add(**fields)
                with self.assertRaises(ValueError):
                    self.save(overwrite=True)
                self.assertEqual(self.files(), before)

    def test_reject_multiple_new_roles_with_same_name(self):
        self.add()
        self.add(instructions="Other instructions")
        with self.assertRaises(ValueError):
            self.save(overwrite=True)
        self.assertFalse(self.shared.exists())

    def test_fresh_revision_cannot_overwrite_a_different_role_at_target_path(self):
        self.shared.write_text(self.agent.read_text().replace("code_explorer", "other_role"))
        self.select("")
        self.add()
        before = self.files()
        with self.assertRaises(ValueError):
            self.save(overwrite=True)
        self.assertEqual(self.files(), before)

    def test_stale_save_rejects_file_created_after_preview(self):
        self.select("everyday")
        self.add()
        self.preview()
        self.scoped.parent.mkdir(parents=True)
        self.scoped.write_text(self.agent.read_text().replace("code_explorer", NAME))
        before = self.files()
        with self.assertRaises(ValueError):
            self.save(overwrite=True)
        self.assertEqual(self.files(), before)

    def test_reject_symlinked_profile_directory(self):
        self.select("everyday")
        self.add()
        outside = self.home.parent / "outside"
        outside.mkdir()
        self.scoped.parent.parent.mkdir()
        self.scoped.parent.symlink_to(outside, target_is_directory=True)
        before = self.everyday.read_bytes()
        with self.assertRaises(ValueError):
            self.save(overwrite=True)
        self.assertFalse(list(outside.iterdir()))
        self.assertEqual(self.everyday.read_bytes(), before)


    def test_new_role_does_not_pin_inherited_settings(self):
        self.everyday.write_text("# inherit all defaults\n[tui]\nanimations = false\n")
        original = self.everyday.read_bytes()
        self.select("everyday")
        self.add()
        saved = self.save(overwrite=True)
        config = tomllib.loads(self.everyday.read_text())
        self.assertEqual(set(config), {"tui", "agents"})
        self.assertEqual(set(config["agents"]), {NAME})
        self.assertTrue(self.everyday.read_bytes().startswith(original))
        self.undo(saved["revision"])
        self.assertEqual(self.everyday.read_bytes(), original)

    def test_template_and_private_copy_preserve_feature_and_skill_restrictions(self):
        self.agent.write_text(self.agent.read_text() + '\n[features]\nshell_tool = false\n'
                              '[[skills.config]]\npath = "skills/sample"\nenabled = false\n')
        self.select("everyday")
        self.add(template={"profile":"", "name":"code_explorer"}, extraFields=[])
        self.save(overwrite=True)
        doc = tomllib.loads(self.scoped.read_text())
        self.assertFalse(doc["features"]["shell_tool"])
        self.assertFalse(doc["skills"]["config"][0]["enabled"])
        self.assertEqual(doc["developer_instructions"], INSTRUCTIONS)
        self.select("everyday")
        self.draft["name"] = "clone"
        self.draft["roles"][-1].update(new=True, template={"profile":"everyday", "name":NAME})
        self.save()
        clone = self.home / "profile-editor-roles" / "clone" / self.scoped.name
        self.assertEqual(tomllib.loads(clone.read_text()), doc)

    def test_copying_profile_preserves_its_override(self):
        self.select("everyday")
        self.draft["roles"][0]["model"] = fixtures.ASTRA
        self.save(overwrite=True)
        path = self.scoped.parent / "code_explorer.toml"
        path.write_text(path.read_text() + "\n[features]\nshell_tool = false\n")
        self.select("everyday")
        self.draft["name"] = "cloned"
        self.draft["roles"][0]["template"] = {"profile":"everyday","name":"code_explorer"}
        self.save()
        clone = self.home / "profile-editor-roles/cloned/code_explorer.toml"
        self.assertEqual(clone.read_bytes(),path.read_bytes())

    def test_only_saved_specialists_can_be_templates(self):
        self.add(template={"profile":"", "name":"../config.toml"})
        with self.assertRaisesRegex(ValueError, "original specialist"):
            self.save(overwrite=True)
        self.assertFalse(self.shared.exists())

    def test_undo_keeps_specialist_referenced_later_by_another_profile(self):
        self.select("everyday")
        self.add()
        self.save(overwrite=True)
        alias = self.home / "alias.config.toml"
        for path in (str(self.scoped), "./"+str(self.scoped.relative_to(self.home))):
            alias.write_text(f'[agents.{NAME}]\nconfig_file={json.dumps(path)}\n')
            before = self.files()
            with self.assertRaisesRegex(ValueError, "also uses"):
                self.undo(self.load()["revision"])
            self.assertEqual(self.files(),before)


if __name__ == "__main__":
    unittest.main()
