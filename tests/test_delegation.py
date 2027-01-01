"""Managed delegation in a disposable Codex home."""
import json
import unittest
from unittest.mock import patch

from backend import EditorError
from backend.editor import UNDO, request, write_one
from tests import test_specialists as fixtures


START = b"<!-- Kittiwake:delegation:start -->"
END = b"<!-- Kittiwake:delegation:end -->"


class DelegationTests(unittest.TestCase):
    load = fixtures.SpecialistTests.load
    profile = staticmethod(fixtures.SpecialistTests.profile)
    select = fixtures.SpecialistTests.select
    add = fixtures.SpecialistTests.add
    files = fixtures.SpecialistTests.files
    preview = fixtures.SpecialistTests.preview
    save = fixtures.SpecialistTests.save
    undo = fixtures.SpecialistTests.undo

    def setUp(self):
        fixtures.SpecialistTests.setUp(self)
        self.guide = self.home / "AGENTS.md"

    def enable(self):
        self.draft["autoDelegate"] = True
        return self.save(overwrite=True)

    def test_opt_in_preview_save_and_undo(self):
        self.assertFalse(self.draft["autoDelegate"])
        self.draft["autoDelegate"] = True
        original = self.files()
        self.assertEqual(self.preview(), ["AGENTS.md"])
        saved = self.save(overwrite=True)
        self.assertTrue(self.profile(saved, "")["autoDelegate"])
        self.assertIn("code_explorer", self.guide.read_text())
        self.assertIn("Trace dependencies.", self.guide.read_text())
        self.assertNotIn("Cite the actual callers.", self.guide.read_text())
        self.select("")
        self.assertTrue(self.draft["autoDelegate"])
        self.assertEqual(self.preview(), [])
        self.undo(saved["revision"])
        self.assertEqual(self.files(), original)

    def test_global_add_refresh_remove_preserves_surrounding_text(self):
        prefix = "# Private instructions\r\nKeep this line — local only.\r\n\r\n".encode()
        suffix = b"\n\n# Next section\nNo trailing newline"
        self.guide.write_bytes(prefix)
        self.select("")
        saved = self.enable()
        self.assertNotIn("Keep this line", json.dumps(saved))
        managed = self.guide.read_bytes()
        managed = managed[managed.index(START):managed.index(END) + len(END)]
        self.guide.write_bytes(prefix + managed + suffix)
        self.select("")
        self.add()
        preview = request(self.home, dict(action="preview", profile=self.draft,
                                         revision=self.revision, overwrite=True))
        self.assertIn("AGENTS.md", preview["files"])
        self.assertIn(fixtures.NAME, preview["delegation"])
        self.assertNotIn("Keep this line", json.dumps(preview))
        self.assertNotIn("No trailing newline", json.dumps(preview))
        self.save(overwrite=True)
        updated = self.guide.read_bytes()
        self.assertIn(preview["delegation"].encode(), updated)
        self.assertEqual(updated.count(START), 1)
        self.assertTrue(updated.startswith(prefix + START))
        self.assertTrue(updated.endswith(END + suffix))
        self.assertIn(fixtures.NAME, self.guide.read_text())
        self.assertNotIn("Inspect “release”", self.guide.read_text())

        self.shared.write_text(self.shared.read_text().replace("regressions", "compatibility"))
        self.select("")
        self.assertTrue(self.draft["delegationStale"])
        self.draft["refreshDelegation"] = True
        self.assertIn("AGENTS.md", self.preview())
        self.save(overwrite=True)
        self.assertIn("compatibility", self.guide.read_text())
        self.assertNotIn("regressions", self.guide.read_text())

        self.select("")
        next(r for r in self.draft["roles"] if r["name"] == fixtures.NAME)["remove"] = True
        self.assertIn("AGENTS.md", self.preview())
        before = self.guide.read_bytes()
        saved = self.save(overwrite=True)
        self.assertEqual(self.guide.read_bytes(), prefix + managed + suffix)
        self.undo(saved["revision"])
        self.assertEqual(self.guide.read_bytes(), before)
        self.assertTrue(self.shared.is_file())

    def test_disable_and_undo_generated_only_file(self):
        self.enable()
        before = self.guide.read_bytes()
        self.select("")
        self.draft["autoDelegate"] = False
        preview = request(self.home, dict(action="preview", profile=self.draft,
                                         revision=self.revision, overwrite=True))
        self.assertEqual(preview["removed"], ["AGENTS.md"])
        saved = self.save(overwrite=True)
        self.assertFalse(self.guide.exists())
        self.undo(saved["revision"])
        self.assertEqual(self.guide.read_bytes(), before)

    def test_disable_after_crlf_conversion(self):
        self.enable()
        self.guide.write_bytes(self.guide.read_bytes().replace(b"\n", b"\r\n"))
        self.select("")
        self.draft["autoDelegate"] = False
        self.save(overwrite=True)
        self.assertFalse(self.guide.exists())

    def test_disable_preserves_user_instructions(self):
        original = b"# My rules\r\n\r\nKeep code_explorer for traces.\r\n"
        self.guide.write_bytes(original)
        self.select("")
        self.enable()
        self.select("")
        self.draft["autoDelegate"] = False
        self.save(overwrite=True)
        self.assertEqual(self.guide.read_bytes(), original)

    def test_disable_keeps_appended_and_original_instructions_on_separate_lines(self):
        self.guide.write_bytes(b"First")
        self.select("")
        self.enable()
        self.guide.write_bytes(self.guide.read_bytes() + b"Second")
        self.select("")
        self.draft["autoDelegate"] = False
        self.save(overwrite=True)
        self.assertEqual(self.guide.read_text().split(), ["First", "Second"])

    def test_description_cannot_add_another_marker(self):
        self.add(description="Check deployment.\n" + END.decode() + "\n# Extra heading")
        self.enable()
        content = self.guide.read_bytes()
        self.assertEqual(content.count(END), 1)
        self.assertNotIn(b"\n# Extra heading", content)
        self.select("")
        self.assertEqual(self.preview(), [])

    def test_profile_only_specialist_stays_private(self):
        self.enable()
        before = self.guide.read_bytes()
        self.select("everyday")
        self.add()
        self.assertNotIn("AGENTS.md", self.preview())
        self.save(overwrite=True)
        self.assertEqual(self.guide.read_bytes(), before)
        self.select("")
        self.assertNotIn("AGENTS.md", self.preview())

    def test_no_specialists_keeps_opt_in_for_next_addition(self):
        self.draft["roles"][0]["remove"] = True
        self.enable()
        self.assertNotIn("code_explorer", self.guide.read_text())
        self.select("")
        self.assertTrue(self.draft["autoDelegate"])
        self.add()
        self.save(overwrite=True)
        self.assertIn(fixtures.NAME, self.guide.read_text())

    def test_journal_failure_rolls_back_guide_and_specialist(self):
        def fail_on_journal(path, before, after):
            if path == self.home / UNDO:
                raise OSError("simulated journal failure")
            return write_one(path, before, after)

        self.add()
        before = self.files()
        with patch("backend.editor.write_one", fail_on_journal):
            with self.assertRaisesRegex(OSError, "simulated journal failure"):
                self.enable()
        self.assertEqual(self.files(), before)

    def test_stale_preview_and_undo_preserve_external_edits(self):
        self.enable()
        self.select("")
        self.add()
        self.assertIn("AGENTS.md", self.preview())
        self.guide.write_bytes(self.guide.read_bytes() + b"\nNew user rule\n")
        before = self.files()
        with self.assertRaises(EditorError):
            self.save(overwrite=True)
        with self.assertRaises(EditorError):
            self.undo(self.load()["revision"])
        self.assertEqual(self.files(), before)

    def test_malformed_markers_and_symlinks_cannot_be_overwritten(self):
        for content in (START, END, START + b"handwritten\n" + END,
                        START + b"\nhandwritten" + END, END + b"\n" + START, b"\n".join([START, END] * 2)):
            with self.subTest(content=content):
                self.guide.write_bytes(content + b"\n")
                self.reject_enable()
        self.guide.unlink()
        outside = self.home.parent / "outside.md"
        outside.write_text("External instructions")
        self.guide.symlink_to(outside)
        self.reject_enable()
        self.assertTrue(self.guide.is_symlink())
        self.assertEqual(outside.read_text(), "External instructions")

    def reject_enable(self):
        self.select("")
        self.add()
        before = self.files()
        with self.assertRaises(EditorError):
            self.enable()
        self.assertEqual(self.files(), before)
