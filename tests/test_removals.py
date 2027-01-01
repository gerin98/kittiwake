"""Offline specialist removal checks using a disposable Codex home."""
import json
import tomllib
import unittest

from backend.editor import request, UNDO
from tests.test_editor import ASTRA, SOL, LUNA
from tests import test_specialists as fixtures


NAME = fixtures.NAME
EXPLORER = "code_explorer"


class RemovalTests(unittest.TestCase):
    setUp = fixtures.SpecialistTests.setUp
    select = fixtures.SpecialistTests.select
    add = fixtures.SpecialistTests.add
    files = fixtures.SpecialistTests.files
    load = fixtures.SpecialistTests.load
    profile = staticmethod(fixtures.SpecialistTests.profile)
    save = fixtures.SpecialistTests.save
    undo = fixtures.SpecialistTests.undo

    def roles(self, profile):
        return {r["name"]: r for r in self.profile(self.load(), profile)["roles"]}

    def mark(self, profile, key):
        self.select(profile)
        role = next(r for r in self.draft["roles"] if r["name"] == key)
        role["remove"] = True
        return role

    def settings(self):
        return {p: data for p, data in self.files().items() if p != self.home / UNDO}

    def preview(self, expected):
        before = self.files()
        result = request(self.home, dict(action="preview", profile=self.draft,
                                         revision=self.revision, overwrite=True))
        self.assertEqual(result["removed"], [str(expected.relative_to(self.home))])
        self.assertEqual(self.files(), before)

    def reject(self):
        before = self.files()
        with self.assertRaises(ValueError):
            self.save(overwrite=True)
        self.assertEqual(self.files(), before)

    def make_override(self):
        self.select("everyday")
        self.draft["roles"][0].update(model=ASTRA, effort="high")
        self.save(overwrite=True)
        return self.scoped.parent / self.agent.name

    def test_global_removal_preserves_independent_named_copy(self):
        override = self.make_override()
        self.add_global()
        before = self.settings()
        self.mark("", EXPLORER)
        self.preview(self.agent)
        saved = self.save(overwrite=True)
        self.assertNotIn(EXPLORER, self.roles(""))
        self.assertEqual(self.roles("everyday")[EXPLORER]["model"], ASTRA)
        self.assertIn(NAME, self.roles(""))
        self.assertEqual(override.read_bytes(), before[override])
        self.assertEqual(self.settings(), {p: b for p, b in before.items() if p != self.agent})
        self.undo(saved["revision"])
        self.assertEqual(self.settings(), before)

    def add_global(self):
        self.select("")
        self.add()
        self.save(overwrite=True)

    def test_remove_override_reveals_global_specialist(self):
        override = self.make_override()
        before = self.settings()
        self.mark("everyday", EXPLORER)
        self.preview(override)
        saved = self.save(overwrite=True)
        self.assertFalse(override.exists())
        self.assertNotIn(EXPLORER, tomllib.loads(self.everyday.read_text())["agents"])
        self.assertEqual(self.roles("everyday")[EXPLORER], self.roles("")[EXPLORER])
        self.assertEqual(self.roles("everyday")[EXPLORER]["model"], SOL)
        self.assertEqual(self.agent.read_bytes(), before[self.agent])
        self.undo(saved["revision"])
        self.assertEqual(self.settings(), before)

    def test_validate_inherited_effort_before_removing_override(self):
        self.make_override()
        self.agent.write_text(self.agent.read_text().replace(SOL, LUNA).replace('model_reasoning_effort = "medium"\n', ''))
        self.mark("everyday", EXPLORER)
        self.draft["defaultEffort"] = "high"
        self.reject()
        self.draft["defaultEffort"] = "medium"
        self.save(overwrite=True)
        self.assertEqual(self.roles("everyday")[EXPLORER]["model"], LUNA)

    def test_profile_only_removal_preserves_other_tables_comments_and_inheritance(self):
        self.everyday.write_text("# inherited lead\n[agents]\nmax_concurrent_threads_per_session = 8\n")
        self.select("everyday")
        self.add(name="build_auditor")
        self.add()
        self.save(overwrite=True)
        self.everyday.write_text(self.everyday.read_text() + '\n# UI preferences\n[tui]\nanimations = false\n')
        before = self.settings()
        original = tomllib.loads(self.everyday.read_text())
        del original["agents"][NAME]
        self.mark("everyday", NAME)
        self.preview(self.scoped)
        saved = self.save(overwrite=True)
        self.assertFalse(self.scoped.exists())
        self.assertNotIn(NAME, self.roles("everyday"))
        self.assertEqual(tomllib.loads(self.everyday.read_text()), original)
        self.assertIn("# inherited lead", self.everyday.read_text())
        self.assertIn("# UI preferences", self.everyday.read_text())
        for p, data in before.items():
            if p not in (self.everyday, self.scoped):
                self.assertEqual(p.read_bytes(), data)
        self.undo(saved["revision"])
        self.assertEqual(self.settings(), before)

    def test_inherited_omitted_unsaved_and_invalid_roles_cannot_be_removed(self):
        self.mark("everyday", EXPLORER)
        self.reject()
        self.mark("", EXPLORER)
        self.draft["name"] = "fresh"
        self.reject()
        self.select("")
        self.draft["roles"].clear()
        self.reject()
        self.select("")
        self.add(remove=True)
        self.reject()
        for name in ("../config", "unknown", "roles/other", "default_subagent_model"):
            with self.subTest(name=name):
                self.mark("", EXPLORER)["name"] = name
                self.reject()

    def test_source_field_cannot_redirect_deletion(self):
        self.add_global()
        self.mark("", NAME)["source"] = "agents/code_explorer.toml"
        before = self.files()
        try:
            self.save(overwrite=True)
        except ValueError:
            self.assertEqual(self.files(), before)
        else:
            self.assertFalse(self.shared.exists())
            self.assertEqual(self.agent.read_bytes(), before[self.agent])

    def test_named_removal_refuses_shared_aliases(self):
        self.select("everyday")
        self.add()
        self.save(overwrite=True)
        alias = self.home / "alias.config.toml"
        for ref in (str(self.scoped), "./" + str(self.scoped.relative_to(self.home))):
            with self.subTest(ref=ref):
                alias.write_text(f'[agents.alias]\nconfig_file = {json.dumps(ref)}\n')
                self.mark("everyday", NAME)
                self.reject()

    def test_global_removal_rejects_description_only_registrations(self):
        for path in (self.home / "config.toml", self.everyday):
            with self.subTest(config=path.name):
                before = path.read_bytes()
                path.write_bytes(before + b'\n[agents.code_explorer]\ndescription = "Separate registration"\n')
                self.mark("", EXPLORER)
                self.reject()
                path.write_bytes(before)

    def test_named_removal_refuses_to_expose_an_unmanaged_registration(self):
        self.select("everyday")
        self.add()
        self.save(overwrite=True)
        config = self.home / "config.toml"
        config.write_text(config.read_text() + f'\n[agents.{NAME}]\ndescription = "Shared definition"\n')
        self.mark("everyday", NAME)
        self.reject()

    def test_undo_named_override_with_shared_role_and_existing_description(self):
        for path in (self.home / "config.toml", self.everyday):
            with self.subTest(config=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b'\n[agents.code_explorer]\ndescription = "Shared role"\n')
                before = self.settings()
                self.make_override()
                self.undo(self.load()["revision"])
                self.assertEqual(self.settings(), before)
                path.write_bytes(original)

    def test_change_after_preview_blocks_removal(self):
        self.mark("", EXPLORER)
        self.preview(self.agent)
        self.agent.write_bytes(self.agent.read_bytes() + b"# updated externally\n")
        self.reject()

    def test_undo_preserves_recreated_specialist(self):
        before = self.agent.read_bytes()
        self.mark("", EXPLORER)
        self.save(overwrite=True)
        self.agent.write_bytes(before + b"# recreated externally\n")
        files = self.files()
        with self.assertRaises(ValueError):
            self.undo(self.load()["revision"])
        self.assertEqual(self.files(), files)

    def test_undo_never_restores_a_missing_file_outside_role_paths(self):
        self.mark("", EXPLORER)
        saved = self.save(overwrite=True)
        journal = self.home / UNDO
        original = json.loads(journal.read_bytes())
        for rel in ("unrelated.toml", "agents/../other.toml", "agents/extra/file.toml",
                    "profile-editor-roles/other.toml", "agents/file.txt", "../outside.toml"):
            with self.subTest(rel=rel):
                journal.write_text(json.dumps({rel: original["agents/code_explorer.toml"]}))
                files = self.files()
                with self.assertRaises(ValueError):
                    self.undo(saved["revision"])
                self.assertEqual(self.files(), files)
                self.assertFalse((self.home.parent / "outside.toml").exists())


if __name__ == "__main__":
    unittest.main()
