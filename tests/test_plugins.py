"""Plugin inventory and activation use synthetic marketplace metadata and settings."""
import json
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from backend import EditorError
from backend.codex_client import public_items
from backend.editor import UNDO, request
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

        with patch("backend.plugin_inventory.with_server",
                   side_effect=lambda exe, cwd, query, home, profile=None: query(call)):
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
            with patch.dict(detail, {"skills":None}):
                rows, _ = read_plugins("codex", "/", "/", self.config, details=True)
                self.assertTrue(rows[0]["editable"])

    def test_unavailable_manifest_preserves_installation_and_switch(self):
        def call(method, params):
            if method == "plugin/installed":
                return {"marketplaces":[marketplace()]}
            raise TimeoutError("private")

        with patch("backend.plugin_inventory.with_server",
                   side_effect=lambda exe, cwd, query, home, profile=None: query(call)):
            rows, issues = read_plugins("codex", "/", "/", self.config, details=True)
        self.assertEqual(issues, 0)
        self.assertTrue(rows[0]["editable"])
        self.assertNotIn("skills", rows[0])
        self.assertNotIn("servers", rows[0])

    def test_catalog_supplements_live_skills_by_qualified_parent_only(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        markets = [marketplace(), marketplace("other", enabled=False)]
        markets[1]["path"] = "/private/other.json"
        live = dict(name="orchard:pick", pluginId="orchard@garden", enabled=True,
                    description="Live skill", path="/private/cache/SKILL.md")

        def call(method, params):
            if method == "skills/list":
                return {"data":[{"skills":[live]}]}
            if method == "plugin/installed":
                return {"marketplaces":markets}
            market, = [m for m in markets if m["path"] == params["marketplacePath"]]
            skills = [dict(name="orchard:"+name, description="From manifest", path=f"/private/{name}/SKILL.md")
                      for name in ("pick", "plant")]
            return {"plugin":{"summary":market["plugins"][0], "skills":skills, "mcpServers":[]}}

        with patch("backend.library_config.codex_executable"), patch(
                "backend.skill_inventory.with_server", lambda exe, cwd, query, *a, **kw: query(call)):
            catalog = request(home, dict(action="catalog", kind="skills"))["skills"]
            editor = request(home, dict(action="skills"))["skills"]
        self.assertEqual(len(catalog), 4)
        groups = {s["key"]:s["groupKey"] for s in catalog}
        self.assertEqual(len(set(groups.values())), 4)
        for item in editor:
            self.assertEqual(groups[item["key"]], item["groupKey"])
        self.assertNotIn("private", json.dumps(catalog))
        self.assertTrue(all("editable" not in item and "enabled" not in item for item in catalog))
        seen = {(s["pluginMarketplace"], s["name"]):s["description"] for s in catalog}
        self.assertEqual(seen[("garden", "orchard:pick")], "Live skill")
        self.assertEqual(seen[("other", "orchard:pick")], "From manifest")
        self.assertEqual(seen[("garden", "orchard:plant")], "From manifest")
        self.assertEqual([s["name"] for s in editor if s["editable"]], ["orchard:pick"])
        self.assertEqual(sum(bool(s.get("disabledByPlugin")) for s in editor), 2)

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

    def test_global_batch_preserves_child_choice_and_requires_rediscovery_to_unlock(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        config = home/"config.toml"
        config.write_bytes(SETTINGS)
        (home/"models_cache.json").write_text(json.dumps({"models":[{"slug":"demo", "visibility":"list",
            "supported_reasoning_levels":[{"effort":"medium"}]}]}))
        catalogs = [marketplace(), marketplace("other", enabled=False)]
        catalogs[1]["path"] = "/private/other.json"

        def call(method, params):
            if method == "plugin/installed":
                return {"marketplaces":catalogs}
            catalog, = [c for c in catalogs if c["path"] == params["marketplacePath"]]
            server = "harvest" if catalog["name"] == "garden" else "plant"
            return {"plugin":{"summary":catalog["plugins"][0], "skills":[], "mcpServers":[server]}}

        def session(executable, cwd, query, *args, **kwargs):
            return query(call)

        self.enterContext(patch("backend.library_config.codex_executable"))
        self.enterContext(patch("backend.plugin_inventory.with_server", session))
        self.enterContext(patch("backend.mcp_inventory.with_server", session))
        live = self.enterContext(patch("backend.mcp_inventory.list_servers", return_value=[
            dict(name="harvest", enabled=False, transport={"type":"stdio"})]))
        state = request(home, {"action":"load"})
        plugins = request(home, {"action":"plugins"})["plugins"]
        servers = {row["name"]:row for row in request(home, {"action":"mcps"})["mcps"]}
        self.assertEqual(servers["plant"]["pluginMarketplace"], "other")
        self.assertTrue(servers["plant"]["disabledByPlugin"])
        self.assertFalse(servers["plant"]["editable"])
        self.assertEqual(servers["harvest"]["pluginMarketplace"], "garden")
        # Parent changes come first on the wire. Neither can affect the inventory
        # used to validate child changes in this transaction.
        parents = [dict(key=row["key"], enabled=not row["enabled"]) for row in plugins]
        plan = dict(scope="", revision=state["revision"], tools={
            "plugins":parents, "mcps":[dict(key=servers["plant"]["key"], enabled=True)]})
        with self.assertRaises(EditorError):
            request(home, dict(plan, action="save"))
        self.assertEqual(config.read_bytes(), SETTINGS)
        self.assertFalse((home/UNDO).exists())
        plan["tools"]["mcps"] = [dict(key=servers["harvest"]["key"], enabled=True)]
        self.assertEqual(request(home, dict(plan, action="preview")), {"files":["config.toml"], "removed":[]})
        self.assertEqual(config.read_bytes(), SETTINGS)
        saved = request(home, dict(plan, action="save"))
        garden = self.config["plugins"]["orchard@garden"]
        garden["enabled"] = False
        garden["mcp_servers"]["harvest"]["enabled"] = True
        self.config["plugins"]["orchard@other"]["enabled"] = True
        self.assertEqual(tomllib.loads(config.read_text()), self.config)
        self.assertIn(b"false # keep this comment", config.read_bytes())

        catalogs[0]["plugins"][0]["enabled"] = False
        catalogs[1]["plugins"][0]["enabled"] = True
        live.return_value = [dict(name="plant", enabled=True, transport={"type":"stdio"})]
        refreshed = {row["name"]:row for row in request(home, {"action":"mcps"})["mcps"]}
        self.assertTrue(refreshed["plant"]["editable"])
        self.assertTrue(refreshed["harvest"]["disabledByPlugin"])
        self.assertEqual(request(home, dict(action="undo", revision=saved["revision"])), state)
        self.assertEqual(config.read_bytes(), SETTINGS)

    def test_profile_switches_and_reset_preserve_nested_tool_settings(self):
        original = b'''# Keep the local server preference
[plugins."orchard@garden".mcp_servers.harvest]
enabled = false # local server

[plugins."orchard@garden".mcp_servers.harvest.tools.pick]
approval_mode = "prompt"
'''
        rows = plugin_records([marketplace(), marketplace("other", enabled=False)], self.config,
                              profile=tomllib.loads(original.decode()))
        self.assertTrue(all(row["editable"] and not row["overridden"] for row in rows))
        changes = [dict(key=row["key"], enabled=not row["enabled"]) for row in rows]
        saved = update_settings(original, "plugins", changes, rows, scoped=True)
        expected = tomllib.loads(original.decode())
        expected["plugins"]["orchard@garden"]["enabled"] = False
        expected["plugins"]["orchard@other"] = {"enabled":True}
        self.assertEqual(tomllib.loads(saved.decode()), expected)

        rows = plugin_records([marketplace(enabled=False), marketplace("other")], self.config, profile=expected)
        self.assertTrue(all(row["editable"] and row["overridden"] for row in rows))
        self.assertEqual({row["marketplace"]:row["globalEnabled"] for row in rows}, {"garden":True, "other":False})
        reset = [dict(key=row["key"], enabled=None) for row in rows]
        restored = update_settings(saved, "plugins", reset, rows, scoped=True)
        self.assertEqual(tomllib.loads(restored.decode()), tomllib.loads(original.decode()))
        self.assertIn(original, restored)

    def test_profile_plugin_rejects_managed_changes_and_invalid_resets(self):
        item, = plugin_records([marketplace()], self.config)
        reset = [{"key":item["key"], "enabled":None}]
        for overridden, default in ((False, True), (True, None)):
            row = dict(item, overridden=overridden, globalEnabled=default)
            with self.subTest(row=row), self.assertRaises(ValueError):
                update_settings(SETTINGS, "plugins", reset, [row], scoped=True)
        local = {"plugins":{"orchard@garden":{"enabled":False}}}
        invalid = {"plugins":{"orchard@garden":{"enabled":"private"}}}
        row, = plugin_records([marketplace(enabled=False)], invalid, profile=local)
        self.assertFalse(row["editable"])
        self.assertNotIn("private", json.dumps(public_items([row])))
        for catalog in (marketplace(enabled=False, disabledReason="policy"), marketplace(enabled=True)):
            row, = plugin_records([catalog], self.config, profile=local)
            self.assertFalse(row["editable"])
            with self.assertRaises(ValueError):
                update_settings(b"", "plugins", [dict(key=row["key"], enabled=not row["enabled"])],
                                [row], scoped=True)

    def test_profile_reset_drops_last_plugin_override_even_when_it_matches_global(self):
        local = b'model = "demo"\n\n[plugins."orchard@garden"]\nenabled = true\n'
        rows = plugin_records([marketplace()], self.config, profile=tomllib.loads(local.decode()))
        self.assertTrue(rows[0]["overridden"])
        reset = [dict(key=rows[0]["key"], enabled=None)]
        self.assertEqual(update_settings(local, "plugins", reset, rows, scoped=True), b'model = "demo"\n')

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
