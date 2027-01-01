"""Plugin inventory and activation use synthetic marketplace metadata and settings."""
import json
import tomllib
import unittest
from unittest.mock import patch

from backend.codex_client import public_items
from backend.library_config import update_settings
from backend.plugin_inventory import plugin_records, read_plugins


SETTINGS = b'''[plugins."orchard@garden"]
enabled = true # keep this comment

[plugins."orchard@garden".mcp_servers.harvest]
enabled = false

[plugins."orchard@garden".mcp_servers.harvest.tools.pick]
approval_mode = "prompt"

[plugins."orchard@other"]
enabled = false

[mcp_servers.local.env]
TOKEN = "private credential"
'''


def marketplace(name="garden", **overrides):
    plugin = dict(id="orchard@"+name, name="orchard", installed=True, enabled=True,
                  localVersion="1.0.0", installPolicy="AVAILABLE", availability="AVAILABLE",
                  disabledReason=None, source={"path":"/private/source"},
                  interface={"displayName":"Orchard", "shortDescription":"Plan a harvest",
                             "developerName":"Gardeners", "defaultPrompt":"private prompt",
                             "websiteURL":"https://example.invalid/?token=private"})
    plugin.update(overrides)
    return dict(name=name, path="/private/marketplace.json", plugins=[plugin])


class PluginTests(unittest.TestCase):
    def setUp(self):
        self.config = tomllib.loads(SETTINGS.decode())

    def test_installed_plugins_expose_only_display_and_switch_fields(self):
        records = plugin_records([marketplace(), marketplace("unused", installed=False)], self.config)
        item, = public_items(records)
        self.assertEqual(records[0]["_pluginId"], "orchard@garden")
        self.assertRegex(item["key"], r"^[a-f0-9]{64}$")
        self.assertEqual((item["name"], item["marketplace"], item["version"]), ("orchard", "garden", "1.0.0"))
        self.assertEqual((item["title"], item["description"]), ("Orchard", "Plan a harvest"))
        self.assertTrue(item["editable"] and item["enabled"])
        self.assertFalse(item["included"])
        self.assertNotIn("private", json.dumps(item))
        self.assertNotIn("orchard@garden", json.dumps(item))

    def test_duplicate_or_mismatched_ids_cannot_select_a_plugin(self):
        for catalogs in ([marketplace(), marketplace()], [marketplace(id="orchard")],
                         [marketplace(id="another@garden")], [marketplace(id="orchard@other")]):
            with self.subTest(catalogs=catalogs), self.assertRaises(ValueError):
                plugin_records(catalogs, self.config)

    def test_details_are_bound_to_the_installed_plugin_and_only_project_names(self):
        detail = {"summary":{"id":"orchard@garden","localVersion":"1.0.0"}, "mcpServers":["harvest"],
                  "skills":[{"name":"orchard:pick","path":"/private/path","description":"private"}],
                  "shareUrl":"private"}

        def call(method, params):
            if method == "plugin/installed":
                return {"marketplaces":[marketplace()],"marketplaceLoadErrors":[{"message":"private"}]}
            self.assertEqual((method, params), ("plugin/read", {"pluginName":"orchard",
                                                               "marketplacePath":"/private/marketplace.json"}))
            return {"plugin":detail}

        with patch("backend.plugin_inventory.with_server", side_effect=lambda exe, cwd, query, home: query(call)):
            rows, issues = read_plugins("codex", "/", "/", self.config, details=True)
            self.assertEqual(issues, 1)
            self.assertEqual(rows[0]["skills"], ["orchard:pick"])
            self.assertEqual(rows[0]["servers"], ["harvest"])
            self.assertNotIn("private", json.dumps(public_items(rows)))
            for field, bad in (("id","orchard@other"), ("localVersion","2.0.0")):
                with patch.dict(detail["summary"], {field:bad}):
                    rows, _ = read_plugins("codex", "/", "/", self.config, details=True)
                    self.assertNotIn("skills", rows[0])
                    self.assertNotIn("servers", rows[0])

    def test_unavailable_manifest_preserves_installation_and_switch(self):
        def call(method, params):
            if method == "plugin/installed":
                return {"marketplaces":[marketplace()]}
            raise TimeoutError("private")

        with patch("backend.plugin_inventory.with_server", side_effect=lambda exe, cwd, query, home: query(call)):
            rows, issues = read_plugins("codex", "/", "/", self.config, details=True)
        self.assertEqual(issues, 0)
        self.assertTrue(rows[0]["editable"])
        self.assertNotIn("skills", rows[0])
        self.assertNotIn("servers", rows[0])

    def test_unmanaged_policy_controlled_and_overridden_rows_are_read_only(self):
        for config, changes in (({}, {}), ({"plugins":{"orchard@garden":{"enabled":1}}}, {}),
                                (self.config, {"enabled":False}),
                                (self.config, {"disabledReason":"private policy"}),
                                (self.config, {"installPolicy":"INSTALLED_BY_DEFAULT"}),
                                (self.config, {"availability":"NOT_AVAILABLE"})):
            with self.subTest(changes=changes):
                item, = plugin_records([marketplace(**changes)], config)
                self.assertFalse(item["editable"])
                self.assertNotIn("private", json.dumps(public_items([item])))
                with self.assertRaises(ValueError):
                    change = {"key":item["key"], "enabled":not item["enabled"]}
                    update_settings(SETTINGS, "plugins", [change], [item])

    def test_same_name_switches_target_only_the_exact_parent_table(self):
        records = plugin_records([marketplace(), marketplace("other", enabled=False)], self.config)
        first, second = sorted(records, key=lambda item: item["marketplace"])
        self.assertNotEqual(first["key"], second["key"])
        self.assertTrue(second["editable"])
        self.assertFalse(second["enabled"])
        changes = [{"key":first["key"], "enabled":False}, {"key":second["key"], "enabled":True}]
        result = update_settings(SETTINGS, "plugins", changes, records)
        expected = SETTINGS.replace(b"true # keep", b"false # keep").replace(
            b'orchard@other"]\nenabled = false', b'orchard@other"]\nenabled = true')
        self.assertEqual(result, expected)

    def test_reject_entire_batch_on_invalid_or_stale_switch(self):
        records = plugin_records([marketplace(), marketplace("other", enabled=False)], self.config)
        first, second = sorted(records, key=lambda item: item["marketplace"])
        valid = {"key":first["key"], "enabled":False}
        other = {"key":second["key"], "enabled":True}
        for bad in (valid, dict(other, key="orchard@other"), dict(other, enabled=1),
                    dict(other, enabled=False), dict(other, pluginId="orchard@garden")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                update_settings(SETTINGS, "plugins", [valid, bad], records)


if __name__ == "__main__":
    unittest.main()
