"""Synthetic settings only. No real Codex files, inventory, or processes."""
import tomllib
import unittest

from backend.library_config import update_settings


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


if __name__ == "__main__":
    unittest.main()
