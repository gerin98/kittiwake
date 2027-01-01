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
        self.git("push", "origin", "main")
        self.git("checkout", "-q", "--detach")
        self.start = self.git("rev-parse", "HEAD")
        self.env["GITHUB_SHA"] = self.start
        self.expected = plistlib.loads(source)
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
        self.assertEqual(self.git("rev-parse", "main^", remote=True), self.start)
        self.assertEqual(self.git("rev-parse", "main^{tree}", remote=True), tree)
        self.assertEqual(self.git("cat-file", "-t", self.tag, remote=True), "tag")
        self.assertEqual(self.git("rev-parse", self.tag + "^{}", remote=True),
                         self.git("rev-parse", "main", remote=True))
        refs = self.git("show-ref", remote=True)
        self.git("checkout", "-q", "--detach", self.start)
        # A fresh workflow retry has no local copy of the tag.
        self.git("tag", "-d", self.tag_name)
        self.assertEqual(self.version("publish", tree)[-1], ready)
        self.assertEqual(self.git("show-ref", remote=True), refs)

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

    def test_existing_remote_tag_prevents_partial_branch_update(self):
        self.git("push", "origin", "HEAD:" + self.tag)
        refs = self.git("show-ref", remote=True)
        self.version("publish", self.prepare(), ok=False)
        self.assertEqual(self.git("show-ref", remote=True), refs)


if __name__ == "__main__":
    unittest.main()
