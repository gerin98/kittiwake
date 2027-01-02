"""Only safe display and switch fields should reach WebKit. All test records are synthetic."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from backend.codex_client import public_items
from backend.editor import request
from backend.mcp_inventory import plugin_owners, read_servers, server_records


OWNER = "calendar@openai-bundled"


def server(name, enabled=True):
    return dict(name=name, enabled=enabled, auth_status="private_auth",
                transport={"type":"stdio","env":{"PRIVATE":"secret_token"},
                           "args":["secret argument"],"command":"secret command",
                           "url":"https://example.invalid/?secret=token","cwd":"/private/path"})


class MCPTests(unittest.TestCase):
    def test_cli_can_resolve_its_sibling_runtime_from_finder(self):
        with tempfile.TemporaryDirectory(prefix="example bin ") as tmp:
            folder = Path(tmp)
            launcher, runtime = folder/"codex", folder/"sample-node"
            launcher.write_text("#!/usr/bin/env sample-node\n")
            runtime.write_text('#!/bin/sh\nprintf "[]"\n')
            for path in (launcher, runtime):
                path.chmod(0o700)
            with patch.dict(os.environ, PATH="/usr/bin:/bin"):
                self.assertEqual(read_servers(launcher, folder, folder, {}), ([], 0))
                self.assertEqual(os.environ["PATH"], "/usr/bin:/bin")

    def test_safe_fields_only_and_individual_disabled_switches(self):
        config = {"plugins":{OWNER:{"enabled":True}},
                  "mcp_servers":{"mine":{"url":"secret_url","required":True}}}
        entries = [server("mine"),server("remote",False)]
        entries[0]["transport"]["type"] = "streamable_http"
        internal = server_records(entries, config, {"remote":{OWNER}})
        self.assertEqual(internal[1]["_pluginId"], OWNER)
        items = public_items(internal)
        self.assertEqual({k for row in items for k in row},
                         {"key","name","transport","category","plugin","included","enabled","editable","required",
                          "pluginMarketplace","description","locations","endpoint"})
        self.assertEqual(items[1]["pluginMarketplace"], "openai-bundled")
        self.assertEqual(items[0]["category"],"personal")
        self.assertTrue(items[0]["required"])
        self.assertFalse(items[0]["included"])
        self.assertEqual(items[0]["transport"],"streamable_http")
        self.assertFalse(items[1]["enabled"])
        self.assertTrue(items[1]["editable"] and items[1]["included"])
        self.assertEqual(items[1]["plugin"],"calendar")
        self.assertNotIn("private",json.dumps(items))
        self.assertNotIn("secret",json.dumps(items))
        self.assertNotIn(OWNER,json.dumps(items))

    def test_read_only_for_ambiguous_missing_disabled_or_managed_sources(self):
        for owners, settings in [(set(),{}),({OWNER,"calendar@elsewhere"},{"enabled":True}),
                                 ({OWNER},{"enabled":False}),({OWNER},{})]:
            with self.subTest(owners=owners,settings=settings):
                config = {"plugins":{OWNER:settings}}
                item, = server_records([server("one")],config,{"one":owners})
                self.assertFalse(item["editable"])
        config = {"mcp_servers":{"one":{"command":"secret"}}}
        item, = server_records([dict(server("one",False),disabled_reason="secret policy")],config,{})
        self.assertFalse(item["editable"])
        self.assertNotIn("secret",json.dumps(public_items([item])))

    def test_explicit_config_wins_over_same_name_plugin(self):
        cfg = {"mcp_servers":{"mine":{"command":"secret"}},"plugins":{OWNER:{"enabled":True}}}
        item, = server_records([server("mine")],cfg,{"mine":{OWNER}})
        self.assertEqual((item["category"],item["_pluginId"],item["editable"]),("personal","",True))

    def test_ambiguous_disabled_plugins_do_not_hide_active_owners(self):
        active = dict(id=OWNER, name="calendar", installed=True, enabled=True)
        disabled = dict(id="other@openai-bundled", name="other", installed=True, enabled=False)

        def call(method, params):
            if method == "plugin/installed":
                return {"marketplaces":[dict(name="openai-bundled", path="/tmp/market.json",
                                             plugins=[active, disabled, disabled])]}
            self.assertEqual(params["pluginName"], "calendar")
            return {"plugin":{"summary":active, "mcpServers":["events"]}}

        owners, _, blocked = plugin_owners(call, "/tmp")
        self.assertEqual(owners, {"events":{OWNER}})
        self.assertFalse(blocked)

    def test_duplicate_servers_and_stale_manifests_are_rejected(self):
        with self.assertRaises(ValueError):
            server_records([server("one"),server("one")],{},{})
        def call(method, params):
            if method == "plugin/installed":
                return {"marketplaces":[{"path":"/tmp/market.json","plugins":[
                    {"id":OWNER,"name":"calendar","enabled":True,"installed":True}]}]}
            return {"plugin":{"summary":{"id":"different@another"},"mcpServers":["one"]}}
        with self.assertRaises(ValueError):
            plugin_owners(call, "/tmp")


class CatalogServerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.config = self.home/"config.toml"
        self.config.write_text('[mcp_servers.shared]\ncommand = "secret global command"\n')
        self.enterContext(patch("backend.library_config.codex_executable"))
        self.listing = self.enterContext(patch("backend.mcp_inventory.list_servers"))
        self.manifests = self.enterContext(patch("backend.mcp_inventory.with_server", return_value=0))

    def catalog(self):
        result = request(self.home, {"action":"catalog", "kind":"mcps"})
        self.assertNotIn("secret", json.dumps(result))
        self.assertNotIn("private_auth", json.dumps(result))
        rows = result["mcps"]
        self.assertEqual(len({row["key"] for row in rows}), len(rows))
        for row in rows:
            self.assertFalse({"enabled", "editable", "disabledByPlugin", "overridden", "globalEnabled",
                              "_pluginId", "command", "args", "env", "http_headers"} & row.keys())
        return rows, result["issues"]

    def test_profile_definitions_keep_distinct_sources_and_skip_sparse_overrides(self):
        script = self.home/"server entry.py"
        script.touch()
        work = self.home/"work.config.toml"
        travel = self.home/"travel.config.toml"
        url = "https://secret_user:secret_pwd@host.invalid:8443/secret_path?key=secret_token#secret_fragment"
        work.write_text(f'[mcp_servers.shared]\nurl = "{url}"\nenabled = false\n')
        travel.write_text('[mcp_servers.shared]\nenabled = false\n[mcp_servers.local]\ncommand = "python3"\n')
        (self.home/"sparse.config.toml").write_text('[mcp_servers.shared]\nenabled = false\n')
        remote = server("shared", False)
        remote["transport"].update(type="streamable_http", url=url, http_headers={"Authorization":"secret"})
        local = server("local")
        local["transport"].update(command="python3", args=[str(script), "secret argument"])
        inventories = {"":[server("shared")], "work":[remote], "travel":[server("shared", False), local]}
        self.listing.side_effect = lambda exe, cwd, home, scope="": inventories[scope]
        rows, issues = self.catalog()
        self.assertEqual(issues, 0)
        self.assertEqual(self.listing.call_count, 3)
        by_profile = {row.get("profile", ""):row for row in rows}
        self.assertCountEqual([row["name"] for row in rows], ["shared", "shared", "local"])
        editor, = request(self.home, {"action":"mcps", "scope":"work"})["mcps"]
        self.assertEqual(editor["key"], by_profile[""]["key"])
        self.assertEqual(editor["catalogKey"], by_profile["work"]["key"])
        self.assertEqual(editor["key"], by_profile["work"]["groupKey"])
        travel_rows = request(self.home, {"action":"mcps", "scope":"travel"})["mcps"]
        by_name = {row["name"]:row for row in travel_rows}
        self.assertNotIn("catalogKey", by_name["shared"])
        self.assertEqual(by_name["local"]["catalogKey"], by_profile["travel"]["key"])
        self.assertEqual(by_name["local"]["key"], by_profile["travel"]["groupKey"])
        self.assertEqual(by_profile["work"]["endpoint"], "https://host.invalid:8443")
        self.assertEqual(by_profile["work"]["locations"], [{"label":"Profile settings", "path":str(work)}])
        self.assertEqual(by_profile[""]["locations"], [{"label":"Codex settings", "path":str(self.config)}])
        self.assertCountEqual(by_profile["travel"]["locations"], [
            {"label":"Launch script", "path":str(script)}, {"label":"Profile settings", "path":str(travel)}])

    def test_failed_plugin_read_marks_unknown_server_identity_incomplete(self):
        plugin = dict(id=OWNER, name="calendar", installed=True, enabled=True)
        market = dict(name="openai-bundled", path="/example/market.json", plugins=[plugin])
        def call(method, params):
            if method == "plugin/installed":
                return {"marketplaces":[market]}
            raise TimeoutError("secret details")

        self.listing.return_value = [server("events"), server("shared")]
        self.manifests.side_effect = lambda exe, cwd, query, home: query(call)
        rows, issues = self.catalog()
        self.assertEqual(issues, 1)
        self.assertEqual({s["name"]:s["category"] for s in rows}, {"events":"other", "shared":"personal"})

    def test_failed_profile_and_manifest_discovery_leave_other_sources_visible(self):
        (self.home/"invalid.config.toml").write_text('mcp_servers = "secret"\n')
        for name in ("broken", "work"):
            (self.home/f"{name}.config.toml").write_text('[mcp_servers.local]\ncommand = "secret"\n')

        def listing(exe, cwd, home, scope=""):
            if scope == "broken":
                raise subprocess.CalledProcessError(1, "secret command")
            return [server("local" if scope else "shared")]

        self.listing.side_effect = listing
        self.manifests.side_effect = TimeoutError("secret details")
        rows, issues = self.catalog()
        self.assertEqual(issues, 3)
        self.assertCountEqual([(r["name"], r.get("profile")) for r in rows], [("shared", None), ("local", "work")])

    def test_shadowed_and_disabled_manifests_keep_marketplace_identity_and_locations(self):
        markets = {}
        definitions = {}
        for market in ("active", "disabled", "stale"):
            plugin = dict(id="calendar@"+market, name="calendar", installed=True,
                          enabled=market == "active", localVersion="1")
            path = f"/secret/{market}/marketplace.json"
            markets[path] = dict(name=market, path=path, plugins=[plugin])
            root = self.home/"plugins/cache"/market/"calendar/abcd"
            (root/".codex-plugin").mkdir(parents=True)
            (root/".codex-plugin/plugin.json").write_text('{"name":"calendar","version":"1"}')
            definitions[market] = root/".mcp.json"
            definitions[market].write_text('{"events":{"command":"secret"},"shared":{"command":"secret"}}')

        def call(method, params):
            if method == "plugin/installed":
                return {"marketplaces":list(markets.values()), "marketplaceLoadErrors":[{"message":"secret"}]}
            market = markets[params["marketplacePath"]]
            summary = market["plugins"][0]
            if market["name"] == "stale":
                summary = dict(summary, localVersion="2")
            return {"plugin":{"summary":summary, "skills":[], "mcpServers":["shared", "events"]}}

        self.listing.return_value = [server("shared"), server("events")]
        self.manifests.side_effect = lambda exe, cwd, query, home: query(call)
        rows, issues = self.catalog()
        self.assertEqual(issues, 1)
        self.assertCountEqual([(row["name"], row.get("pluginMarketplace")) for row in rows], [
            ("shared", None), ("shared", "active"), ("shared", "disabled"),
            ("events", "active"), ("events", "disabled")])
        for row in rows:
            if row["plugin"]:
                market = row["pluginMarketplace"]
                self.assertEqual(row["plugin"], "calendar")
                self.assertIn({"label":"Plugin definition", "path":str(definitions[market])}, row["locations"])
                live = market == "active" and row["name"] == "events"
                self.assertEqual(row["transport"], "stdio" if live else "")


if __name__ == "__main__":
    unittest.main()
