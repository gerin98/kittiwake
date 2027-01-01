"""Exercise versioning with a disposable checkout and a local-only Git remote."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().with_name("version.py")
PLIST = Path("macos/Info.plist")


class VersionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        self.repo = home / "checkout"
        self.remote = home / "origin.git"
        self.repo.mkdir()
        self.env = dict(PATH=os.environ["PATH"], HOME=str(home), GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("init", "-q", "--bare", "-b", "main", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        source = (SCRIPT.parents[2] / PLIST).read_bytes()
        (self.repo / PLIST).parent.mkdir()
        (self.repo / PLIST).write_bytes(source)
        self.git("add", str(PLIST))
        self.git("commit", "-qm", "Initial version")
        self.env["RELEASE_BASE_SHA"] = self.git("rev-parse", "HEAD")
        self.git("commit", "--allow-empty", "-qm", "First merged change")
        self.git("push", "origin", "main")
        self.git("checkout", "-q", "--detach")
        self.start = self.git("rev-parse", "HEAD")
        self.env["GITHUB_SHA"] = self.start
        self.expected = plistlib.loads(source)
        self.bump_expected()

    def bump_expected(self):
        prefix, patch = self.expected["CFBundleShortVersionString"].rsplit(".", 1)
        self.expected["CFBundleShortVersionString"] = f"{prefix}.{int(patch) + 1}"
        self.expected["CFBundleVersion"] = str(int(self.expected["CFBundleVersion"]) + 1)
        self.tag_name = "v" + self.expected["CFBundleShortVersionString"]
        self.tag = "refs/tags/" + self.tag_name

    def git(self, *args, remote=False):
        return subprocess.run(["git", *args], cwd=self.remote if remote else self.repo,
                              env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def version(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-B", SCRIPT, *args], cwd=self.repo,
                                env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        if not ok:
            self.assertNotIn("Ready to release", result.stdout)
        return result.stdout.splitlines()

    def prepare(self):
        self.version("prepare")
        self.assertEqual(plistlib.loads((self.repo / PLIST).read_bytes()), self.expected)
        self.git("add", str(PLIST))
        tree = self.git("write-tree")
        self.git("restore", "--staged", "--worktree", str(PLIST))
        return tree

    def test_publish_and_verified_retry_identify_the_same_release(self):
        tree = self.prepare()
        ready = "Ready to release " + self.tag_name
        self.assertEqual(self.version("publish", tree)[-1], ready)
        self.assertEqual(self.git("rev-parse", "main", remote=True), self.start)
        self.assertEqual(self.git("show", "-s", "--format=%P", self.tag + "^{}", remote=True), self.start)
        self.assertEqual(self.git("rev-parse", self.tag + "^{tree}", remote=True), tree)
        self.assertEqual(self.git("cat-file", "-t", self.tag, remote=True), "tag")
        refs = self.git("show-ref", remote=True)
        self.git("checkout", "-q", "--detach", self.start)
        self.assertEqual(self.prepare(), tree)
        self.assertEqual(self.version("publish", tree)[-1], ready)
        self.assertEqual(self.git("show-ref", remote=True), refs)
        # A fresh workflow retry has no local copy of the tag.
        self.git("tag", "-d", self.tag_name)
        self.assertEqual(self.version("publish", tree)[-1], ready)
        self.assertEqual(self.git("show-ref", remote=True), refs)

    def test_multi_commit_pr_increments_version_once_and_preserves_main_settings(self):
        self.version("publish", self.prepare())
        self.assertEqual(self.git("rev-parse", "main", remote=True), self.start)
        previous = self.tag
        tag_object = self.git("rev-parse", previous, remote=True)
        self.git("checkout", "-q", "--detach", self.start)
        self.git("tag", "-d", self.tag_name)
        # The version bump lives only on the tag. A subsequent merge can edit other plist keys.
        self.git("switch", "-qc", "topic")
        self.git("commit", "--allow-empty", "-qm", "Start topic")
        info = plistlib.loads((self.repo / PLIST).read_bytes())
        info["CFBundleDisplayName"] = self.expected["CFBundleDisplayName"] = "New display name"
        (self.repo / PLIST).write_bytes(plistlib.dumps(info, sort_keys=False))
        self.git("commit", "-qam", "Change display name")
        self.git("checkout", "-q", "--detach", self.start)
        self.git("merge", "--no-ff", "-qm", "Merge topic", "topic")
        self.git("push", "origin", "HEAD:refs/heads/main")
        head = self.git("rev-parse", "HEAD")
        self.env["GITHUB_SHA"] = head
        self.bump_expected()
        tree = self.prepare()
        self.assertEqual(self.version("publish", tree)[-1], "Ready to release " + self.tag_name)
        self.assertEqual(self.git("rev-parse", "main", remote=True), head)
        self.assertEqual(self.git("rev-parse", previous, remote=True), tag_object)
        self.assertEqual(self.git("rev-parse", self.tag + "^", remote=True), head)
        self.assertEqual(self.git("rev-parse", self.tag + "^{tree}", remote=True), tree)

    def test_superseded_run_cannot_release_a_different_tree(self):
        tree = self.prepare()
        self.git("commit", "--allow-empty", "-qm", "Different push")
        self.git("tag", "-a", self.tag_name, "-m", "Different build")
        self.git("push", "origin", "HEAD:refs/heads/main", self.tag)
        self.git("checkout", "-q", "--detach", self.start)
        refs = self.git("show-ref", remote=True)
        output = self.version("publish", tree)
        self.assertFalse(any(line.startswith("Ready to release") for line in output))
        self.assertEqual(self.git("show-ref", remote=True), refs)

    def test_wrong_tree_cannot_publish(self):
        refs = self.git("show-ref", remote=True)
        self.version("publish", self.git("rev-parse", "HEAD^{tree}"), ok=False)
        self.assertEqual(self.git("show-ref", remote=True), refs)

    def test_invalid_release_baseline_leaves_plist_untouched(self):
        original = (self.repo / PLIST).read_bytes()
        for base in (self.start, "0" * 40):
            with self.subTest(base=base):
                self.env["RELEASE_BASE_SHA"] = base
                self.version("prepare", ok=False)
                self.assertEqual((self.repo / PLIST).read_bytes(), original)

    def test_version_fields_cannot_drift_from_baseline(self):
        original = plistlib.loads((self.repo / PLIST).read_bytes())
        for field in ("CFBundleVersion", "CFBundleShortVersionString"):
            with self.subTest(field=field):
                changed = plistlib.dumps({**original, field:self.expected[field]}, sort_keys=False)
                (self.repo / PLIST).write_bytes(changed)
                self.version("prepare", ok=False)
                self.assertEqual((self.repo / PLIST).read_bytes(), changed)

    def test_conflicting_lightweight_tag_cannot_be_replaced(self):
        tree = self.prepare()
        self.git("push", "origin", "HEAD:" + self.tag)
        refs = self.git("show-ref", remote=True)
        self.version("publish", tree, ok=False)
        self.assertEqual(self.git("show-ref", remote=True), refs)

    def reject_conflicting_tag(self, tree, parent, content):
        commit = self.git("commit-tree", content, "-p", parent, "-m", "Conflicting build")
        self.git("tag", "-a", self.tag_name, commit, "-m", "Existing tag")
        self.git("push", "origin", self.tag)
        self.git("tag", "-d", self.tag_name)
        refs = self.git("show-ref", remote=True)
        self.version("publish", tree, ok=False)
        self.assertEqual(self.git("show-ref", remote=True), refs)

    def test_retry_requires_the_tested_tree(self):
        self.reject_conflicting_tag(self.prepare(), self.start, self.git("rev-parse", "HEAD^{tree}"))

    def test_retry_requires_the_triggering_parent(self):
        tree = self.prepare()
        self.git("commit", "--allow-empty", "-qm", "Another parent")
        other = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "--detach", self.start)
        self.reject_conflicting_tag(tree, other, tree)


if __name__ == "__main__":
    unittest.main()
