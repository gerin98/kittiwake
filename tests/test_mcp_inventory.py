"""Only safe display and switch fields should reach WebKit. All test records are synthetic."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.codex_client import public_items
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


if __name__ == "__main__":
    unittest.main()
