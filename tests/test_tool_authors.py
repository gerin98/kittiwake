"""Offline author attribution from disposable repositories and isolated Git settings."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from backend.editor import request
from backend.tool_authors import add_git_authors, git_executable


def skill(path, category="personal"):
    return dict(category=category, path=str(path))


def mcp(path, label="Launch script", category="personal", transport="stdio"):
    return dict(category=category, transport=transport, locations=[dict(label=label, path=str(path))])


class MissingGitTests(unittest.TestCase):
    def test_frontmatter_names_are_available_without_git_and_never_expose_email(self):
        with tempfile.TemporaryDirectory() as tmp, patch("backend.tool_authors.git_executable", return_value=None):
            path = Path(tmp)/"SKILL.md"
            for field, name in (('author: "Ada Smith <ada@example.invalid>"', "Ada Smith"),
                                ("metadata: # publisher\n  author: 'Ada O''Brien'", "Ada O'Brien"),
                                ('author: Ada Smith # private note', "Ada Smith"),
                                ('author: "Ada Smith" # private note', "Ada Smith")):
                with self.subTest(field=field):
                    path.write_text(f"---\nname: demo\n{field}\n---\n# Instructions\n")
                    rows = [skill(path), skill(path, "plugins"), skill(path, "builtin")]
                    add_git_authors("skills", rows)
                    self.assertEqual(rows, [dict(skill(path), skillAuthor=name),
                                            skill(path, "plugins"), skill(path, "builtin")])

    def test_only_simple_frontmatter_author_fields_count(self):
        with tempfile.TemporaryDirectory() as tmp, patch("backend.tool_authors.git_executable", return_value=None):
            path = Path(tmp)/"SKILL.md"
            for text in ("author: Example", "# Instructions\n```yaml\n---\nauthor: Example\n---\n```",
                         "---\nname: demo\n---\nauthor: Example", "---\nauthor: Example\n",
                         "---\ndescription: |\n  author: Example\n---",
                         "---\nmetadata:\n  description: |\n    author: Example\n---",
                         "---\nauthor: null\n---", "---\nauthor: ~\n---",
                         "---\nother:\n  author: Example\n---", "---\nauthor: [Example]\n---",
                         "---\nmetadata:\n  author:\n    name: Example\n---"):
                with self.subTest(text=text):
                    path.write_text(text)
                    rows = [skill(path)]
                    add_git_authors("skills", rows)
                    self.assertEqual(rows, [skill(path)])

    def test_mac_without_developer_tools_skips_git_launcher_and_keeps_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/".git").mkdir()
            path = root/"SKILL.md"
            path.touch()
            rows = [skill(path)]
            with patch("backend.tool_authors.sys.platform", "darwin"), \
                    patch("backend.tool_authors.shutil.which", return_value=None), \
                    patch("backend.tool_authors.subprocess.run",
                          side_effect=subprocess.CalledProcessError(1, "xcode-select")) as run:
                add_git_authors("skills", rows)
            self.assertEqual(rows, [skill(path)])
            self.assertEqual([call.args[0] for call in run.call_args_list], [["/usr/bin/xcode-select", "-p"]])


class ToolAuthorTests(unittest.TestCase):
    def setUp(self):
        self.executable = git_executable()
        if not self.executable:
            self.skipTest("Git is unavailable")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        self.repo = home/"tool sources"
        self.repo.mkdir()
        env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        env.update(HOME=str(home), XDG_CONFIG_HOME=str(home/"xdg"), GIT_CONFIG_NOSYSTEM="1")
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.git("init", "--quiet")

    def git(self, *args):
        subprocess.run([self.executable, *args], cwd=self.repo, check=True, capture_output=True)

    def commit(self, author):
        self.git("add", "--all")
        self.git("-c", "user.name=Committer", "-c", "user.email=committer@example.invalid",
                 "commit", "--author", author, "-m", "private commit message")

    def test_frontmatter_uses_effective_git_email_inside_and_outside_repositories(self):
        self.git("config", "--global", "user.email", "global@example.invalid")
        self.git("config", "--local", "user.email", "local@example.invalid")
        self.git("config", "--local", "user.name", "Ada Smith")
        local = self.repo/"SKILL.md"
        outside = self.repo.parent/"SKILL.md"
        local.write_text("---\nmetadata:\n  author: Ada Smith <LOCAL@example.invalid>\n---\n")
        outside.write_text("---\nauthor: global@example.invalid\n---\n")
        rows = [skill(local), skill(outside)]
        add_git_authors("skills", rows)
        self.assertEqual(rows, [dict(skill(local), skillAuthor="Ada Smith", suggestCustom=True),
                                dict(skill(outside), suggestCustom=True)])

        for author in ("Ada Smith", "Ada Smith <global@example.invalid>"):
            with self.subTest(author=author):
                local.write_text(f"---\nauthor: {author}\n---\n")
                rows = [skill(local)]
                add_git_authors("skills", rows)
                self.assertEqual(rows, [dict(skill(local), skillAuthor="Ada Smith")])

    def test_nonrepo_skills_match_global_and_inactive_conditional_git_emails_only(self):
        home = self.repo.parent
        included = home/"github.gitconfig"
        included.write_text("[author]\nemail = github@example.invalid\n[user]\nsigningkey = key@example.invalid\n")
        self.git("config", "--global", "user.email", "first@example.invalid")
        self.git("config", "--global", "--add", "user.email", "second@example.invalid")
        self.git("config", "--global", "remote.origin.url", "remote@example.invalid")
        self.git("config", "--global", "includeIf.hasconfig:remote.*.url:https://github.com/**.path", str(included))
        for folder, email, match in ((home, "first", True), (home, "second", True), (home, "github", True),
                                     (home, "key", False), (home, "remote", False), (self.repo, "github", False)):
            with self.subTest(folder=folder, email=email):
                path = folder/"SKILL.md"
                path.write_text(f"---\nauthor: {email}@example.invalid\n---\n")
                rows = [skill(path)]
                add_git_authors("skills", rows)
                self.assertEqual(rows, [dict(skill(path), suggestCustom=True) if match else skill(path)])

    def test_nested_xdg_includes_respect_repository_conditions(self):
        home = self.repo.parent
        config = home/"xdg/git/config"
        config.parent.mkdir(parents=True)
        config.write_text("[include]\npath = profiles/default\n")
        profile = config.parent/"profiles/default"
        profile.parent.mkdir()
        profile.write_text('[includeIf "gitdir:~/tool sources/"]\npath = ~/work.gitconfig\n')
        (home/"work.gitconfig").write_text("[user]\nemail = work@example.invalid\n")
        other = home/"other"
        self.git("init", "--quiet", str(other))
        for folder, match in ((home, True), (self.repo, True), (other, False)):
            with self.subTest(folder=folder):
                path = folder/"SKILL.md"
                path.write_text("---\nmetadata:\n  author: work@example.invalid\n---\n")
                rows = [skill(path)]
                add_git_authors("skills", rows)
                self.assertEqual(rows, [dict(skill(path), suggestCustom=True) if match else skill(path)])

    def test_commit_author_takes_precedence_over_matching_frontmatter(self):
        path = self.repo/"SKILL.md"
        path.write_text("---\nauthor: Self <local@example.invalid>\n---\n")
        self.commit("Contributor <contributor@example.invalid>")
        self.git("config", "user.email", "local@example.invalid")
        rows = [skill(path)]
        add_git_authors("skills", rows)
        self.assertEqual(rows, [dict(skill(path), gitAuthor="Contributor")])

    def test_skill_uses_original_author_and_repository_email_despite_environment(self):
        path = self.repo/"SKILL.md"
        path.write_text("Original")
        self.commit("First Author <owner@example.invalid>")
        path.write_text("Revised")
        self.commit("Latest Editor <editor@example.invalid>")
        self.git("config", "--global", "user.email", "editor@example.invalid")
        self.git("config", "--local", "user.email", "OWNER@EXAMPLE.INVALID")
        self.git("config", "log.showRoot", "false")
        rows = [skill(path)]
        with patch.dict(os.environ, GIT_DIR=str(self.repo/"missing"), GIT_CONFIG_COUNT="1",
                        GIT_CONFIG_KEY_0="user.email", GIT_CONFIG_VALUE_0="editor@example.invalid"):
            self.assertIsNone(add_git_authors("skills", rows))
        self.assertEqual(rows, [dict(skill(path), gitAuthor="First Author", suggestCustom=True)])

        # With no local override the next read must use this installer's global identity.
        self.git("config", "--local", "--unset", "user.email")
        refreshed = [skill(path)]
        add_git_authors("skills", refreshed)
        self.assertEqual(refreshed[0]["gitAuthor"], "First Author")
        self.assertIs(refreshed[0].get("suggestCustom", False), False)

        self.git("config", "author.email", "owner@example.invalid")
        overridden = [skill(path)]
        add_git_authors("skills", overridden)
        self.assertTrue(overridden[0]["suggestCustom"])

    def test_shallow_boundary_does_not_claim_unchanged_file(self):
        (self.repo/"SKILL.md").write_text("Original")
        self.commit("Original Author <original@example.invalid>")
        (self.repo/"README.md").write_text("Unrelated edit")
        self.commit("Later Author <later@example.invalid>")
        shallow = self.repo.parent/"shallow"
        self.git("clone", "--depth=1", self.repo.as_uri(), str(shallow))
        self.git("config", "--global", "user.email", "later@example.invalid")
        rows = [skill(shallow/"SKILL.md")]
        add_git_authors("skills", rows)
        self.assertEqual(rows, [skill(shallow/"SKILL.md")])

    def test_catalog_keeps_email_like_names_private_and_survives_missing_git(self):
        path = self.repo/"SKILL.md"
        path.touch()
        self.commit("owner@example.invalid <owner@example.invalid>")
        self.git("config", "--global", "user.email", "owner@example.invalid")
        row = skill(path)
        with patch("backend.editor.library_records", return_value=([row], 0)):
            catalog = {"action":"catalog", "kind":"skills"}
            self.assertEqual(request(self.repo, catalog)["skills"], [dict(row, suggestCustom=True)])
            self.assertEqual(request(self.repo, {"action":"skills"})["skills"], [row])
            with patch("backend.tool_authors.subprocess.run", side_effect=FileNotFoundError):
                self.assertEqual(request(self.repo, catalog)["skills"], [row])

    def test_latest_add_at_literal_path_and_nonmatching_email(self):
        path = self.repo/"worker[1].py"
        path.touch()
        self.commit("Former Owner <former@example.invalid>")
        path.unlink()
        self.commit("Remover <remove@example.invalid>")
        path.write_text("Replacement")
        path.chmod(0o700)
        self.commit("New Author <new@example.invalid>")
        (self.repo/"worker1.py").touch()
        self.commit("Pattern Match <wrong@example.invalid>")
        self.git("config", "--global", "user.email", "former@example.invalid")
        labels = ("Launch script", "Python module", "Executable")
        rows = [mcp(path, label) for label in labels]
        add_git_authors("mcps", rows)
        for row, label in zip(rows, labels):
            self.assertIs(row.pop("suggestCustom", False), False)
            self.assertEqual(row, dict(mcp(path, label), gitAuthor="New Author"))

    def test_settings_remote_and_bundled_tools_do_not_claim_local_authorship(self):
        path = self.repo/"SKILL.md"
        settings = self.repo/"config.toml"
        path.touch()
        settings.touch()
        self.commit("Local Author <local@example.invalid>")
        for kind, rows in (
            ("skills", [skill(path, "builtin"), skill(path, "plugins"), skill(settings)]),
            ("mcps", [mcp(settings, "Codex settings"), mcp(settings, "Profile settings"),
                      mcp(path, category="plugins"), mcp(path, transport="streamable_http")]),
        ):
            with self.subTest(kind=kind):
                add_git_authors(kind, rows)
                self.assertTrue(all("gitAuthor" not in row and not row.get("suggestCustom") for row in rows))

    def test_missing_or_untracked_sources_do_not_hide_a_tracked_author_without_config(self):
        path = self.repo/"SKILL.md"
        path.touch()
        missing = self.repo/"missing"/"SKILL.md"
        missing.parent.mkdir()
        missing.touch()
        untracked = self.repo/"untracked"/"SKILL.md"
        untracked.parent.mkdir()
        untracked.touch()
        self.commit("Local Author <local@example.invalid>")
        # A previously deleted file can have history but no current HEAD entry.
        untracked.unlink()
        self.commit("Remover <remove@example.invalid>")
        untracked.write_text("Unrelated file")
        missing.unlink()
        rows = [skill(missing), skill(untracked), skill(path)]
        add_git_authors("skills", rows)
        self.assertEqual([row.get("gitAuthor") for row in rows], [None, None, "Local Author"])
        self.assertFalse(any(row.get("suggestCustom") for row in rows))


if __name__ == "__main__":
    unittest.main()
