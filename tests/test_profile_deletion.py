"""Profile deletion previews, ownership checks and recovery in a temporary home."""
import json
import unittest
from unittest.mock import patch

from backend import EditorError
from backend.editor import UNDO, request, write_one
from tests import test_editor, test_specialists


class ProfileDeletionTests(unittest.TestCase):
    setUp = test_editor.ProfileTests.setUp
    profile = staticmethod(test_editor.ProfileTests.profile)
    load = test_editor.ProfileTests.load
    save = test_editor.ProfileTests.save
    undo = test_editor.ProfileTests.undo
    files = test_specialists.SpecialistTests.files

    def settings(self):
        return {path: data for path, data in self.files().items() if path != self.home / UNDO}

    def delete(self, action="save", name="everyday", **extra):
        return request(self.home, dict(action=action, revision=self.revision, deleteProfile=name, **extra))

    def reject(self, **kwargs):
        before = self.files()
        with self.assertRaises(EditorError):
            self.delete(**kwargs)
        self.assertEqual(self.files(), before)

    def install_focus(self):
        # The fixture changes code_explorer, so this installs a private override too.
        self.draft["ultraEffort"] = "medium"
        test_specialists.SpecialistTests.add(self)
        self.revision = self.save()["revision"]
        self.focus = self.home / "focus.config.toml"
        self.private = self.home / "profile-editor-roles/focus"
        self.catalog = self.home / "profile-editor-catalogs/profile-focus.json"

    def test_preview_removes_only_profile_and_registered_private_files_then_undo(self):
        self.install_focus()
        (self.private / "unused.toml").write_text('name = "unused"\n')
        (self.home / "AGENTS.md").write_text("Global delegation stays here.\n")
        self.revision = self.load()["revision"]
        original = self.files()
        expected = {self.focus, self.catalog, self.private / "code_explorer.toml",
                    self.private / f"{test_specialists.NAME}.toml"}
        preview = self.delete("preview", "focus")
        self.assertEqual(set(preview["removed"]), {str(path.relative_to(self.home)) for path in expected})
        self.assertEqual(preview["files"], preview["removed"])
        self.assertEqual(self.files(), original)
        saved = self.delete(name="focus")
        self.assertEqual({p["name"] for p in saved["profiles"]}, {"", "everyday"})
        self.assertTrue(saved["undo"])
        del original[self.home / UNDO]
        self.assertEqual(self.settings(), {k: v for k, v in original.items() if k not in expected})
        self.undo(saved["revision"])
        self.assertEqual(self.files(), original)

    def test_last_profile_with_no_global_config_and_empty_file(self):
        (self.home / "config.toml").unlink()
        self.everyday.write_bytes(b"")
        self.revision = self.load()["revision"]
        original = self.files()
        saved = self.delete()
        self.assertEqual([p["name"] for p in saved["profiles"]], [""])
        self.assertFalse((self.home / "config.toml").exists())
        self.assertFalse(self.everyday.exists())
        self.undo(saved["revision"])
        self.assertEqual(self.files(), original)

    def test_global_unknown_and_mixed_requests_rejected(self):
        for name in ("", "missing", "Everyday", "../everyday", "config.toml", None, True, []):
            with self.subTest(name=name):
                self.reject(name=name)
        self.reject(profile=self.draft)
        self.reject(library="skills", changes=[])

    def test_external_catalog_and_specialist_remain_untouched(self):
        external = self.home / "manual.json"
        external.write_text('{"models": []}')
        role = self.home / "local.toml"
        role.write_text('name = "local"\n')
        self.everyday.write_text('model_catalog_json = "manual.json"\n[agents.local]\nconfig_file = "local.toml"\n')
        self.revision = self.load()["revision"]
        original = self.files()
        self.assertEqual(self.delete("preview")["removed"], ["everyday.config.toml"])
        saved = self.delete()
        self.assertEqual(self.settings(), {k: v for k, v in original.items() if k != self.everyday})
        self.undo(saved["revision"])
        self.assertEqual(self.files(), original)

    def test_default_profile_and_profile_used_by_another_role_are_protected(self):
        config = self.home / "config.toml"
        original = config.read_text()
        for settings in ('profile = "everyday"\n' + original, 'profile = "Everyday"\n' + original,
                         original + '\n[agents.alias]\nconfig_file = "./everyday.config.toml"\n'):
            with self.subTest(settings=settings):
                config.write_text(settings)
                self.revision = self.load()["revision"]
                self.reject(action="preview")
                self.reject()

    def test_independent_global_registration_with_same_name_is_preserved(self):
        self.install_focus()
        config = self.home / "config.toml"
        external = self.home / "external.toml"
        external.write_text('name = "release_auditor"\n')
        config.write_text(config.read_text() + '\n[agents.release_auditor]\nconfig_file = "external.toml"\n')
        original = self.settings()
        self.revision = self.load()["revision"]
        saved = self.delete(name="focus")
        self.assertEqual(config.read_bytes(), original[config])
        self.assertEqual(external.read_bytes(), original[external])
        self.undo(saved["revision"])
        self.assertEqual(self.settings(), original)

    def test_shared_private_files_block_deletion(self):
        self.install_focus()
        for ref in (f'model_catalog_json = {json.dumps(str(self.catalog))}',
                    '[agents.alias]\nconfig_file = "./profile-editor-roles/focus/code_explorer.toml"'):
            with self.subTest(ref=ref):
                self.everyday.write_text(ref + "\n")
                self.revision = self.load()["revision"]
                self.reject(name="focus", action="preview")
                self.reject(name="focus")

    def test_external_edit_after_preview_stops_save(self):
        self.install_focus()
        self.delete("preview", "focus")
        self.focus.write_bytes(self.focus.read_bytes() + b"# edited elsewhere\n")
        self.reject(name="focus")

    def test_undo_never_overwrites_recreated_profile(self):
        self.delete()
        self.everyday.write_text("# independent replacement\n")
        original = self.files()
        with self.assertRaises(EditorError):
            self.undo(self.load()["revision"])
        self.assertEqual(self.files(), original)

    def test_undo_only_restores_valid_named_profile_paths(self):
        saved = self.delete()
        journal = self.home / UNDO
        entry = json.loads(journal.read_bytes())[self.everyday.name]
        for rel in ("../other.config.toml", "agents/../other.config.toml", "extra.config.toml.bak",
                    "invalid.name.config.toml", ".config.toml"):
            with self.subTest(rel=rel):
                journal.write_text(json.dumps({rel: entry}))
                before = self.files()
                with self.assertRaises(EditorError):
                    self.undo(saved["revision"])
                self.assertEqual(self.files(), before)
                self.assertFalse((self.home.parent / "other.config.toml").exists())

    def test_failure_to_record_undo_restores_all_deleted_files_and_previous_undo(self):
        self.install_focus()
        before = self.files()

        def fail_journal(path, old, new):
            if path == self.home / UNDO:
                raise OSError("simulated undo write failure")
            return write_one(path, old, new)

        with patch("backend.editor.write_one", fail_journal):
            with self.assertRaisesRegex(OSError, "simulated undo write failure"):
                self.delete(name="focus")
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
