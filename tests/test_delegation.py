"""First-launch delegation and reviewed legacy updates in a disposable Codex home."""
import base64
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

    def first_launch(self, expected):
        state = request(self.home, {"action":"firstLaunch"})
        self.assertEqual(state.pop("delegationSetup"), expected)
        self.assertEqual(state, self.load())
        self.assertNotIn("autoDelegate", self.profile(state, ""))
        return state

    def test_setup_appends_once_preserving_private_instructions_and_previous_undo(self):
        original = "# AGENTS.md\r\nKeep this private — no trailing newline".encode()
        self.guide.write_bytes(original)
        self.guide.chmod(0o640)
        self.select("")
        self.draft["limit"] += 1
        saved = self.save(overwrite=True)
        backup = (self.home/UNDO).read_bytes()
        self.assertEqual(self.guide.read_bytes(), original)
        state = self.first_launch("added")
        self.assertNotEqual(state["revision"], saved["revision"])
        self.assertEqual(state["undoVersion"], saved["undoVersion"])
        self.assertEqual((self.home/UNDO).read_bytes(), backup)
        self.assertNotIn("Keep this private", json.dumps(state))
        guide = self.guide.read_bytes()
        self.assertEqual(self.guide.stat().st_mode & 0o777, 0o640)
        self.assertTrue(guide.startswith(original + b"\r\n"))
        self.assertEqual((guide.count(START), guide.count(END)), (1, 1))
        self.assertIn(b"Automatic specialist delegation", guide)
        for text in (b"Shared specialists", b"code_explorer", b"Trace dependencies.", b"Cite the actual callers."):
            self.assertNotIn(text, guide)
        self.assertEqual(self.first_launch("existing"), state)
        self.undo(state["revision"])
        self.assertEqual(self.guide.read_bytes(), guide)

    def test_existing_delegation_rules_are_private_and_unchanged(self):
        for rule in ("## Specialist delegation\nUse the reviewer for pull requests.",
                     "Never delegate any of my requests.", "Do not spawn other agents.",
                     "Never call spawn_agent.", "Never use multiple agents.",
                     "Use the code_reviewer agent only if I ask.", "Do not use sub_agents."):
            with self.subTest(rule=rule):
                self.guide.write_text(rule)
                original = self.files()
                state = self.first_launch("existing")
                self.assertNotIn(rule.splitlines()[0], json.dumps(state))
                self.assertEqual(self.files(), original)

    def test_override_does_not_get_a_hidden_fallback_rule(self):
        override = self.home/"AGENTS.override.md"
        override.write_text("Never delegate.")
        self.first_launch("skipped")
        self.assertFalse(self.guide.exists())
        self.assertEqual(override.read_text(), "Never delegate.")

    def test_unsafe_or_unwritable_guide_does_not_block_startup(self):
        for content in (START, END, END + b"\n" + START, LEGACY + b"\n" + LEGACY, b"\0", b"\xff"):
            with self.subTest(content=content):
                self.guide.write_bytes(content)
                self.first_launch("skipped")
                self.assertEqual(self.guide.read_bytes(), content)
        self.guide.unlink()
        outside = self.home.parent/"outside.md"
        outside.write_text("External instructions")
        self.guide.symlink_to(outside)
        self.first_launch("skipped")
        self.assertTrue(self.guide.is_symlink())
        self.assertEqual(outside.read_text(), "External instructions")
        self.guide.unlink()
        self.guide.hardlink_to(outside)
        self.first_launch("skipped")
        self.assertTrue(self.guide.samefile(outside))
        self.assertEqual(outside.read_text(), "External instructions")
        self.guide.unlink()
        with patch("backend.editor.write_one", side_effect=PermissionError):
            self.first_launch("skipped")
        self.assertFalse(self.guide.exists())
        self.assertFalse((self.home/UNDO).exists())

    def test_legacy_list_requires_review_and_undo_restores_surrounding_text(self):
        prefix = "# Private instructions\r\nKeep this line — local only.\r\n\r\n".encode()
        suffix = b"\n\n# Next section\nNo trailing newline"
        original = prefix + LEGACY + suffix
        self.guide.write_bytes(original)
        self.first_launch("existing")
        self.select("")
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
        self.assertFalse(self.profile(saved, "").get("delegationStale"))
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

    def test_profile_only_specialist_stays_private(self):
        self.first_launch("added")
        before = self.guide.read_bytes()
        self.select("everyday")
        self.add()
        self.assertNotIn("AGENTS.md", self.preview())
        self.save(overwrite=True)
        self.assertEqual(self.guide.read_bytes(), before)

    def test_legacy_undo_can_still_restore_a_removed_guide(self):
        journal = {"AGENTS.md":{"before":base64.b64encode(LEGACY).decode(), "after":None}}
        (self.home/UNDO).write_text(json.dumps(journal))
        self.first_launch("skipped")
        self.assertFalse(self.guide.exists())
        self.undo(self.load()["revision"])
        self.assertEqual(self.guide.read_bytes(), LEGACY)

    def test_journal_failure_rolls_back_reviewed_guide_and_specialist(self):
        def fail_on_journal(path, before, after):
            if path == self.home / UNDO:
                raise OSError("simulated journal failure")
            return write_one(path, before, after)

        self.guide.write_bytes(LEGACY)
        self.select("")
        self.draft["refreshDelegation"] = True
        self.add()
        before = self.files()
        with patch("backend.editor.write_one", fail_on_journal):
            with self.assertRaisesRegex(OSError, "simulated journal failure"):
                self.save(overwrite=True)
        self.assertEqual(self.files(), before)

    def test_stale_review_and_undo_preserve_external_edits(self):
        self.guide.write_bytes(LEGACY)
        self.select("")
        self.draft["refreshDelegation"] = True
        self.assertIn("AGENTS.md", self.preview())
        self.guide.write_bytes(LEGACY + b"\nNew user rule\n")
        with self.assertRaises(EditorError):
            self.save(overwrite=True)
        self.select("")
        self.draft["refreshDelegation"] = True
        self.save(overwrite=True)
        self.guide.write_bytes(self.guide.read_bytes() + b"Another rule\n")
        before = self.files()
        with self.assertRaises(EditorError):
            self.undo(self.load()["revision"])
        self.assertEqual(self.files(), before)
