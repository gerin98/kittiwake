"""Synthetic settings only. No real Codex files, inventory, or processes."""
import json
from pathlib import Path
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from backend import EditorError
from backend.editor import UNDO, request, write_one
from backend.library_config import profile_skills, update_settings


PLUGIN = "notion@openai-api-curated"
PERSONAL = "/example/Test User/.codex/skills/审查/SKILL.md"
CACHED = "/example/Test User/.codex/plugins/cache/openai-api-curated/notion/v1/skills/draft/SKILL.md"


def record(key, name, path="", plugin="", enabled=True, editable=True):
    return dict(key=key, name=name, category="plugins" if plugin else "personal",
                enabled=enabled, editable=editable, _path=path, _pluginId=plugin)


def change(key, enabled):
    return {"key": key, "enabled": enabled}


def parse(data):
    return tomllib.loads(data.decode())


def effective(rules, skill):
    matches = [rule["enabled"] for rule in rules
               if rule.get("name") == skill["name"] or rule.get("path") == skill["_path"]]
    return matches[-1] if matches else True


SERVERS = b'''# Never rewrite the command or environment
[mcp_servers.test]
command = "/opt/example tool"
args = ["serve", "--debug"]

[mcp_servers.test.env]
TOKEN = "secret-example"
enabled = "literal environment variable"

[mcp_servers.notion]
url = "https://example.invalid/mcp"
enabled = false

[plugins."notion@openai-api-curated"]
enabled = true

[plugins."notion@openai-api-curated".mcp_servers.notion]
enabled = false # plugin server only

[plugins."notion@openai-api-curated".mcp_servers.sibling]
enabled = false

# Preserve this table
[tui]
animations = false
'''


class LibraryConfigTests(unittest.TestCase):
    def test_profile_skill_last_match_and_reset_preserve_unrelated_rules(self):
        item = record("a", "review", PERSONAL, enabled=False)
        original = f'''# Keep me
[[skills.config]]
name = " review "
enabled = false

[[skills.config]]
name = "unrelated"
enabled = true # keep this too

[[skills.config]]
path = "{PERSONAL}"
enabled = true
'''.encode()
        profile_skills([item], parse(original), Path("/example"))
        self.assertTrue(item["overridden"] and item["enabled"])
        self.assertFalse(item["globalEnabled"])
        data = update_settings(original, "skills", [change("a", None)], [item], scoped=True)
        self.assertEqual(parse(data)["skills"]["config"], [{"name":"unrelated", "enabled":True}])
        self.assertIn(b"# Keep me", data)
        self.assertIn(b"# keep this too", data)

    def test_cannot_reset_a_shared_skill_rule_or_a_global_flag(self):
        items = [record("a", "review", PERSONAL), record("b", "review", CACHED, PLUGIN)]
        original = b'[[skills.config]]\nname = "review"\nenabled = false\n'
        profile_skills(items, parse(original), Path("/example"))
        self.assertTrue(all(item["overridden"] and not item["enabled"] for item in items))
        for scoped in (True, False):
            with self.assertRaises(ValueError):
                update_settings(original, "skills", [change("a", None)], items, scoped=scoped)
        changed = update_settings(original, "skills", [change("a", True)], items, scoped=True)
        self.assertTrue(changed.startswith(original))
        self.assertEqual(parse(changed)["skills"]["config"][-1], {"path":PERSONAL, "enabled":True})

    def test_reset_mcp_removes_only_flag_with_nested_settings(self):
        original = b'''[mcp_servers."a.b"]
enabled = false
required = true

[mcp_servers."a.b".env]
enabled = "untouched"

[plugins."notion@openai-api-curated".mcp_servers.notion]
enabled = true
'''
        direct = dict(record("a", "a.b", enabled=False), overridden=True, globalEnabled=True)
        plugin = dict(record("b", "notion", plugin=PLUGIN), overridden=True, globalEnabled=False)
        data = update_settings(original, "mcps", [change("a", None), change("b", None)],
                               [direct, plugin], scoped=True)
        self.assertEqual(parse(data), {"mcp_servers":{"a.b":{"required":True, "env":{"enabled":"untouched"}}}})

    def test_disable_personal_path_and_unique_plugin_name(self):
        personal = record("a", "review", PERSONAL)
        plugin = record("b", "notion:draft", CACHED, PLUGIN)
        original = SERVERS + b'''
[skills.bundled]
enabled = true

[[skills.config]]
name = "unrelated"
enabled = false # manual rule
'''
        changed = update_settings(original, "skills", [change("a", False), change("b", False)],
                                  [personal, plugin])
        actual = parse(changed)
        rules = actual["skills"].pop("config")
        expected = parse(original)
        untouched = expected["skills"].pop("config")
        self.assertEqual(actual, expected)
        self.assertEqual([r for r in rules if r.get("name") == "unrelated"], untouched)
        self.assertIn({"path": PERSONAL, "enabled": False}, rules)
        self.assertIn({"name": plugin["name"], "enabled": False}, rules)
        self.assertNotIn(CACHED.encode(), changed)
        self.assertIn(b"# manual rule", changed)
        self.assertIn(b"# Preserve this table", changed)

    def test_latest_matching_rule_controls_both_name_and_path(self):
        for first, last in [("name", "path"), ("path", "name")]:
            for previous in (True, False):
                with self.subTest(last=last, previous=previous):
                    item = record("s", "review", PERSONAL, enabled=previous)
                    selector = {"name": "review", "path": PERSONAL}
                    original = f'''[[skills.config]]
{first} = "{selector[first]}"
enabled = {str(not previous).lower()}

[[skills.config]]
name = "unrelated"
enabled = false

[[skills.config]]
{last} = "{selector[last]}"
enabled = {str(previous).lower()}
'''.encode()
                    changed = update_settings(original, "skills", [change("s", not previous)], [item])
                    rules = parse(changed)["skills"]["config"]
                    self.assertIs(effective(rules, item), not previous)
                    self.assertIn({"name": "unrelated", "enabled": False}, rules)

    def test_duplicate_plugin_names_are_targeted_by_path(self):
        one = record("a", "draft", CACHED, PLUGIN)
        two = record("b", "draft", CACHED.replace("/notion/", "/other/"), "other@openai-api-curated")
        changed = update_settings(b"", "skills", [change("a", False)], [one, two])
        rules = parse(changed)["skills"]["config"]
        self.assertEqual(rules, [{"path": CACHED, "enabled": False}])
        self.assertIs(effective(rules, two), True)

    def test_external_override_cannot_replace_undo_point_with_a_noop(self):
        item = record("a", "review", PERSONAL, enabled=True)
        data = f'[[skills.config]]\npath = "{PERSONAL}"\nenabled = false\n'.encode()
        with self.assertRaisesRegex(ValueError, "override"):
            update_settings(data, "skills", [change("a", False)], [item])

    def test_enabling_one_duplicate_keeps_others_disabled(self):
        one = record("a", "draft", CACHED, PLUGIN, enabled=False)
        two = record("b", "draft", PERSONAL, enabled=False)
        original = b'[[skills.config]]\nname = "draft"\nenabled = false\n'
        changed = update_settings(original, "skills", [change("a", True)], [one, two])
        rules = parse(changed)["skills"]["config"]
        self.assertIs(effective(rules, one), True)
        self.assertIs(effective(rules, two), False)

    def test_mcp_changes_target_exact_tables_and_preserve_nested_values(self):
        servers = [record("local", "test"), record("remote", "notion", enabled=False),
                   record("plugin", "notion", plugin=PLUGIN, enabled=False)]
        changed = update_settings(SERVERS, "mcps",
                                  [change("local", False), change("plugin", True)], servers)
        expected = parse(SERVERS)
        expected["mcp_servers"]["test"]["enabled"] = False
        expected["plugins"][PLUGIN]["mcp_servers"]["notion"]["enabled"] = True
        self.assertEqual(parse(changed), expected)
        for line in (b"# Never rewrite the command or environment", b"# plugin server only",
                     b"# Preserve this table", b'TOKEN = "secret-example"'):
            self.assertIn(line, changed)

    def test_invalid_requests_fail_as_a_batch(self):
        for kind, path in (("skills", PERSONAL), ("mcps", "")):
            records = [record("a", "test", path), record("b", "notion", CACHED if path else "",
                                                           enabled=False, editable=False)]
            for changes in ([change("a", True)], [change("a", False), change("missing", False)],
                            [change("b", True)], [change("a", 0)], [change("a", "false")],
                            [change("a", False), change("a", False)],
                            [change("a", False), change("a", True)]):
                with self.subTest(kind=kind, changes=changes), self.assertRaises(ValueError):
                    update_settings(SERVERS, kind, changes, records)


class ProfileSwitchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home/"models_cache.json").write_text(json.dumps({"models":[{"slug":"demo", "visibility":"list",
            "supported_reasoning_levels":[{"effort":"medium"}]}]}))
        (self.home/"config.toml").write_bytes(SERVERS)
        (self.home/"work.config.toml").write_text('# retain\nmodel = "demo"\n')
        self.state = request(self.home, {"action":"load"})
        self.draft = dict(self.state["profiles"][0], name="travel", tools={
            "skills":[change("s", False)], "mcps":[change("a", True), change("b", False)]})
        self.enterContext(patch("backend.library_config.codex_executable"))
        self.skills = self.enterContext(patch("backend.library_config.read_skills",
            return_value=([record("s", "notion:review", CACHED, PLUGIN)], 0)))
        self.servers = self.enterContext(patch("backend.library_config.read_servers",
            return_value=([record("a", "test"), record("b", "notion", plugin=PLUGIN, enabled=False)], 0)))
        self.plugins = self.enterContext(patch("backend.library_config.read_plugins",
            return_value=([record("p", "notion", plugin=PLUGIN)], 0)))

    def files(self):
        return {path.name:path.read_bytes() for path in self.home.iterdir() if path.is_file()}

    def test_combined_profile_preview_and_save_use_saved_inputs_and_one_undo(self):
        profile = self.home/"work.config.toml"
        profile.write_bytes(profile.read_bytes() + b'''
[[skills.config]]
name = "notion:review"
enabled = false
''')
        original = self.files()
        state = request(self.home, {"action":"load"})
        # Pin both inherited server values, reset one skill and disable its parent.
        plan = dict(revision=state["revision"], scope="work", tools={
            "plugins":[change("p", False)], "skills":[change("s", None)],
            "mcps":[change("a", True), change("b", False)]})
        self.skills.side_effect = lambda *args, **kwargs: ([record("s", "notion:review", CACHED, PLUGIN)], 0)
        preview = request(self.home, dict(plan, action="preview"))
        self.assertEqual(preview, {"files":[profile.name], "removed":[]})
        self.assertEqual(self.files(), original)
        saved = request(self.home, dict(plan, action="save"))
        for discover in (self.plugins, self.servers, self.skills):
            self.assertEqual(discover.call_count, 2)
            for call in discover.call_args_list:
                self.assertEqual(call.kwargs["profile"], parse(original[profile.name]))
        self.assertEqual((self.home/"config.toml").read_bytes(), SERVERS)
        self.assertTrue(profile.read_bytes().startswith(b'# retain\nmodel = "demo"\n'))
        self.assertEqual(parse(profile.read_bytes()), {
            "model":"demo", "mcp_servers":{"test":{"enabled":True}},
            "plugins":{PLUGIN:{"enabled":False, "mcp_servers":{"notion":{"enabled":False}}}}})
        self.assertEqual(set(json.loads((self.home/UNDO).read_bytes())), {profile.name})
        with self.assertRaisesRegex(EditorError, "Reload"):
            request(self.home, dict(plan, action="save"))
        self.assertEqual(request(self.home, dict(action="undo", revision=saved["revision"])), state)
        self.assertEqual(self.files(), original)

    def test_combined_tools_require_explicit_target_and_only_valid_switches(self):
        original = self.files()
        switches = [change("s", False)]
        tools = {"skills":switches}
        invalid = [dict(tools=tools)]
        invalid.extend(dict(tools=tools, scope=scope) for scope in ("../work", "Work", "missing", None, False))
        invalid.extend(dict(tools=tools, scope="work", **extra) for extra in (
            dict(profile=self.draft), dict(library="skills", changes=switches), dict(changes=switches),
            dict(deleteProfile="work"), dict(renameProfile={"from":"work", "to":"travel"})))
        invalid.extend(dict(scope="", tools=value) for value in (
            None, [], {}, {"skills":[]}, {"skills":switches*2}, {"skills":[change("s", None)]},
            {"skills":switches, "unknown":switches}, {"skills":switches, "mcps":[change("a", 0)]}))
        for action in ("preview", "save"):
            for args in invalid:
                with self.subTest(action=action, args=args), self.assertRaises(EditorError):
                    request(self.home, dict(args, action=action, revision=self.state["revision"]))
                self.assertEqual(self.files(), original)

    def test_failed_batch_after_preview_keeps_files_and_previous_undo(self):
        first = request(self.home, dict(action="save", revision=self.state["revision"], profile=self.draft))
        before = self.files()
        plan = dict(scope="work", revision=first["revision"], tools={
            "skills":[change("s", False)], "mcps":[change("a", False)], "plugins":[change("p", False)]})
        request(self.home, dict(plan, action="preview"))
        for discovery in (([], 0), ([record("p", "notion", plugin=PLUGIN, editable=False)], 0),
                          ([record("p", "notion", plugin=PLUGIN)], 1)):
            with self.subTest(discovery=discovery), patch("backend.library_config.read_plugins", return_value=discovery):
                with self.assertRaises(EditorError):
                    request(self.home, dict(plan, action="save"))
                self.assertEqual(self.files(), before)

        def fail_journal(path, old, new):
            if path == self.home/UNDO:
                self.assertNotEqual((self.home/"work.config.toml").read_bytes(), before["work.config.toml"])
                raise OSError("simulated undo write failure")
            return write_one(path, old, new)

        with patch("backend.editor.write_one", fail_journal), self.assertRaisesRegex(OSError, "undo write"):
            request(self.home, dict(plan, action="save"))
        self.assertEqual(self.files(), before)
        self.assertEqual(request(self.home, dict(action="undo", revision=first["revision"])), self.state)

    def test_new_profile_installs_all_lists_and_pins_inherited_values_in_one_save(self):
        self.draft["tools"]["plugins"] = [change("p", False)]
        plan = dict(profile=self.draft, revision=self.state["revision"], overwrite=False)
        profile = self.home/"travel.config.toml"
        preview = request(self.home, dict(plan, action="preview"))
        self.assertEqual(preview, {"files":[profile.name], "removed":[]})
        self.assertFalse(profile.exists())
        result = request(self.home, dict(plan, action="save"))
        saved = parse(profile.read_bytes())
        self.assertEqual(saved["model"], "demo")
        self.assertEqual(saved["skills"], {"config":[{"name":"notion:review","enabled":False}]})
        self.assertEqual(saved["mcp_servers"], {"test":{"enabled":True}})
        self.assertEqual(saved["plugins"], {PLUGIN:{"enabled":False, "mcp_servers":{"notion":{"enabled":False}}}})
        self.assertEqual((self.home/"config.toml").read_bytes(), SERVERS)
        self.assertEqual((self.home/"work.config.toml").read_text(), '# retain\nmodel = "demo"\n')
        restored = request(self.home, dict(action="undo", revision=result["revision"]))
        self.assertEqual(restored["revision"], self.state["revision"])
        self.assertFalse(profile.exists())

    def test_untrusted_scopes_or_incomplete_discovery_cannot_write_any_files(self):
        args = dict(action="save", revision=self.state["revision"], library="skills", changes=[change("s", False)])
        for scope in ("../other", "missing", "Work", None, False):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                request(self.home, dict(args, scope=scope))
        with self.assertRaises(ValueError):
            request(self.home, dict(args, scope="../work", library="plugins"))
        self.plugins.assert_not_called()
        self.skills.assert_not_called()
        self.servers.return_value = ([], 1)
        with self.assertRaises(ValueError):
            request(self.home, dict(action="save", revision=self.state["revision"], profile=self.draft))
        self.assertEqual(request(self.home, {"action":"load"}), self.state)
        self.assertFalse((self.home/UNDO).exists())

    def test_named_skill_save_checks_revision_and_hides_private_selectors(self):
        result = request(self.home, dict(action="skills", scope="work"))
        self.assertNotIn(CACHED, json.dumps(result))
        plan = dict(action="save", revision=self.state["revision"], library="skills", scope="work",
                    changes=[change("s", False)])
        saved = request(self.home, plan)
        self.assertTrue((self.home/"work.config.toml").read_text().startswith('# retain\nmodel = "demo"\n'))
        self.assertEqual((self.home/"config.toml").read_bytes(), SERVERS)
        with self.assertRaisesRegex(ValueError, "Reload"):
            request(self.home, plan)
        self.assertEqual(request(self.home, dict(action="undo", revision=saved["revision"])), self.state)

    def test_removed_global_server_gives_recovery_steps_without_cli_error_details(self):
        profile = self.home/"work.config.toml"
        profile.write_text('[mcp_servers."removed.server"]\nenabled = false\n')
        self.servers.side_effect = subprocess.CalledProcessError(1, "private command")
        with self.assertRaisesRegex(ValueError, "Restore the missing MCP server") as raised:
            request(self.home, dict(action="mcps", scope="work"))
        self.assertIn('[mcp_servers."removed.server"]', str(raised.exception))
        self.assertIn('work.config.toml', str(raised.exception))
        self.assertNotIn('private', str(raised.exception))


if __name__ == "__main__":
    unittest.main()
