"""Managed delegation in a disposable Codex home."""
import json
import unittest
from unittest.mock import patch

from backend import EditorError
from backend.editor import UNDO, request, write_one
from tests import test_specialists as fixtures


START = b"<!-- Kittiwake:delegation:start -->"
END = b"<!-- Kittiwake:delegation:end -->"
LEGACY = START + """
## Automatic specialist delegation

When delegation would improve the result, use a matching specialist available
in the active session. Follow explicit delegation rules first. Use the active
profile’s descriptions for private roles and overrides. Subagents should
complete their assignments directly without spawning more agents.

Shared specialists

- `code_explorer` — Trace dependencies.
""".encode() + END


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
        guidance = self.guide.read_text()
        self.assertIn("## Automatic specialist delegation", guidance)
        self.assertNotIn("Shared specialists", guidance)
        self.assertNotIn("code_explorer", guidance)
        self.assertNotIn("Trace dependencies.", guidance)
        self.assertNotIn("Cite the actual callers.", guidance)
        self.select("")
        self.assertTrue(self.draft["autoDelegate"])
        self.assertFalse(self.draft["delegationStale"])
        self.assertEqual(self.preview(), [])
        self.undo(saved["revision"])
        self.assertEqual(self.files(), original)

    def test_legacy_list_requires_review_and_undo_restores_surrounding_text(self):
        prefix = "# Private instructions\r\nKeep this line — local only.\r\n\r\n".encode()
        suffix = b"\n\n# Next section\nNo trailing newline"
        original = prefix + LEGACY + suffix
        self.guide.write_bytes(original)
        self.select("")
        self.assertTrue(self.draft["autoDelegate"])
        self.assertTrue(self.draft["delegationStale"])
        self.draft["refreshDelegation"] = True
        preview = request(self.home, dict(action="preview", profile=self.draft,
                                         revision=self.revision, overwrite=True))
        self.assertEqual(preview["files"], ["AGENTS.md"])
        self.assertEqual(self.guide.read_bytes(), original)
        self.assertIn("## Automatic specialist delegation", preview["delegation"])
        self.assertNotIn("code_explorer", preview["delegation"])
        self.assertNotIn("Trace dependencies.", preview["delegation"])
        self.assertNotIn("Keep this line", json.dumps(preview))
        self.assertNotIn("No trailing newline", json.dumps(preview))
        saved = self.save(overwrite=True)
        self.assertNotIn("Keep this line", json.dumps(saved))
        self.assertEqual(self.guide.read_bytes(), prefix + preview["delegation"].encode() + suffix)
        self.assertFalse(self.profile(saved, "")["delegationStale"])
        restored = self.undo(saved["revision"])
        self.assertEqual(self.guide.read_bytes(), original)
        self.assertTrue(self.profile(restored, "")["delegationStale"])

    def test_legacy_list_untouched_by_settings_and_specialist_saves(self):
        original = LEGACY + b"\n"
        self.guide.write_bytes(original)
        self.select("")
        self.draft["limit"] += 1
        self.assertNotIn("AGENTS.md", self.preview())
        self.save(overwrite=True)
        self.assertEqual(self.guide.read_bytes(), original)
        self.select("")
        self.add()
        self.assertNotIn("AGENTS.md", self.preview())
        self.save(overwrite=True)
        self.assertTrue(self.shared.is_file())
        self.assertEqual(self.guide.read_bytes(), original)
        self.select("")
        next(r for r in self.draft["roles"] if r["name"] == fixtures.NAME)["remove"] = True
        self.assertNotIn("AGENTS.md", self.preview())
        saved = self.save(overwrite=True)
        self.assertFalse(self.shared.exists())
        self.assertEqual(self.guide.read_bytes(), original)
        self.assertTrue(self.profile(saved, "")["delegationStale"])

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
        self.assertFalse(self.draft["delegationStale"])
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

    def test_disable_legacy_list_without_refreshing_it(self):
        rules = b"# My rules\nUse code_explorer for tracing.\n"
        original = rules + b"\n\n" + LEGACY + b"\n"
        self.guide.write_bytes(original)
        self.select("")
        self.draft["autoDelegate"] = False
        saved = self.save(overwrite=True)
        self.assertFalse(self.profile(saved, "")["autoDelegate"])
        self.assertEqual(self.guide.read_bytes(), rules)
        self.undo(saved["revision"])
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
        before = self.guide.read_bytes()
        self.assertNotIn("code_explorer", self.guide.read_text())
        self.select("")
        self.assertTrue(self.draft["autoDelegate"])
        self.add()
        self.assertNotIn("AGENTS.md", self.preview())
        self.save(overwrite=True)
        self.assertEqual(self.guide.read_bytes(), before)
        self.shared.write_text(self.shared.read_text().replace("regressions", "compatibility"))
        self.select("")
        self.assertFalse(self.draft["delegationStale"])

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
        self.draft["autoDelegate"] = False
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
        if self.draft["autoDelegate"]:
            self.draft["refreshDelegation"] = True
        before = self.files()
        with self.assertRaises(EditorError):
            self.enable()
        self.assertEqual(self.files(), before)
