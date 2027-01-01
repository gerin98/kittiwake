"""Synthetic MCP display data. No commands are run or remote endpoints contacted."""
import json
from pathlib import Path
import re
import tempfile
import tomllib
import unittest

from backend.codex_client import public_items
from backend.mcp_details import http_origin, local_entry, plugin_definition
from backend.mcp_inventory import server_records


FIELDS = {"key", "name", "transport", "category", "plugin", "included", "enabled",
          "editable", "required", "description", "locations", "endpoint"}


class MCPLocationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / ".codex"
        self.home.mkdir()
        self.config = self.home / "config.toml"

    def executable(self, name):
        path = self.home / name
        path.write_text("# synthetic file, never executed\n")
        path.chmod(0o700)
        return path

    def displayed(self, name, settings, *, write_config=True):
        if write_config:
            self.config.write_text(f"[mcp_servers.{name}]\n" + "".join(
                f"{k} = {json.dumps(v)}\n" for k, v in settings.items()))
            config = tomllib.loads(self.config.read_text())
        else:
            config = {"mcp_servers": {name: settings}}
        kind = "streamable_http" if "url" in settings else "stdio"
        transport = dict(settings, type=kind, env={"TOKEN": "secret_env"},
                         http_headers={"Authorization": "secret_header"},
                         cwd=str(self.home / "secret_cwd"))
        server = dict(name=name, enabled=True, transport=transport, auth_status="secret_auth")
        item, = public_items(server_records([server], config, {}, home=self.home))
        self.assertEqual(set(item), FIELDS)
        self.assertIsInstance(item["description"], str)
        self.assertIsInstance(item["endpoint"], str)
        self.assertIsInstance(item["locations"], list)
        for loc in item["locations"]:
            self.assertEqual(set(loc), {"label", "path"})
            self.assertTrue(loc["label"].strip())
            path = Path(loc["path"])
            self.assertTrue(path.is_absolute() and path.is_file(), path)
        self.assertNotIn("secret_", json.dumps(item))
        return item

    @staticmethod
    def paths(item):
        return [Path(loc["path"]) for loc in item["locations"]]

    def test_local_server_and_config_only(self):
        executable = self.executable("local server")
        unrelated = self.executable("secret_argument")
        item = self.displayed("personal", dict(command=str(executable),
                              args=["--token", "secret_value", str(unrelated)]))
        self.assertCountEqual(self.paths(item), [executable, self.config])
        self.assertEqual(item["endpoint"], "")

    def test_script_entrypoint_preferred_over_interpreter(self):
        for program, filename in [("node", "server entry.mjs"), ("sh", "start.sh")]:
            with self.subTest(program=program):
                interpreter = self.executable(program)
                script = self.executable(filename)
                extra = self.executable("secret_second_script.js")
                item = self.displayed("wrapped", dict(command=str(interpreter),
                                      args=[str(script), str(extra), "--key=secret_argument"]))
                self.assertCountEqual(self.paths(item), [self.config, script])
                self.assertEqual(item["endpoint"], "")

    def test_shell_command_is_not_a_script_path(self):
        shell = self.executable("sh")
        command = self.executable("secret_command.sh")
        item = self.displayed("shell", dict(command=str(shell), args=["-c", str(command)]))
        self.assertNotIn(command, self.paths(item))
        self.assertIn(self.config, self.paths(item))

    def test_python_entry_module_only_in_explicit_directory(self):
        package = self.home / "demo" / "server"
        package.mkdir(parents=True)
        entry = package / "__main__.py"
        entry.touch()
        spec = dict(command="/venv/bin/python3.11", args=["-m", "demo.server", "--ignored"])
        self.assertIsNone(local_entry(spec))
        self.assertEqual(local_entry(dict(spec, cwd=str(self.home))),
                         {"label":"Python module", "path":str(entry)})
        for args in [["-c", str(entry)], ["-m", "../demo.server"], ["-I", str(entry)]]:
            self.assertIsNone(local_entry(dict(spec, args=args, cwd=str(self.home))))

    def test_no_command_lookup_or_package_runner_guess(self):
        runner = self.executable("npx")
        unrelated = self.executable("ignored.js")
        for command in (str(runner), "ignored.js", "node --eval anything"):
            self.assertIsNone(local_entry(dict(command=command, args=[str(unrelated)], cwd=str(self.home))))
        self.assertEqual(local_entry(dict(command="node", args=["ignored.js"], cwd=str(self.home)))["path"],
                         str(unrelated))

    def plugin(self, folder, version="1", declaration="./.mcp.json"):
        root = self.home / "plugins/cache/store/demo" / folder
        manifest = root / ".codex-plugin/plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps(dict(name="demo", version=version, mcpServers=declaration)))
        (root / ".mcp.json").write_text(json.dumps({"mcpServers":{"example":{"command":"secret_command"}}}))
        return root

    def test_hash_named_plugin_path_matches_installed_version(self):
        self.plugin("stale", version="0")
        root = self.plugin("abcd1234")
        owner = "demo@store"
        cfg = {"plugins":{owner:{"enabled":True}}}
        self.config.touch()
        server = dict(name="example", enabled=True, transport=dict(type="streamable_http",
                      url="https://example.test/secret_path"))
        row, = public_items(server_records([server], cfg, {"example":{owner}}, self.home, {owner:"1"}))
        self.assertEqual(self.paths(row), [root / ".mcp.json", self.config])
        self.assertNotIn("secret_", json.dumps(row))
        self.assertEqual(row["endpoint"], "https://example.test")
        self.assertIn("demo", row["description"])
        self.plugin("also-current")
        self.assertIsNone(plugin_definition(self.home, owner, "1", "example"))

    def test_plugin_paths_do_not_escape_cache_or_follow_symlinks(self):
        root = self.plugin("version")
        entry = root / ".mcp.json"
        external = self.home / "elsewhere.json"
        entry.rename(external)
        entry.symlink_to(external)
        lookup = lambda: plugin_definition(self.home, "demo@store", "1", "example")
        self.assertEqual(lookup()["path"], str(root / ".codex-plugin/plugin.json"))
        self.assertIsNone(plugin_definition(self.home, "demo@../store", "1", "example"))
        manifest = root / ".codex-plugin/plugin.json"
        for target in ("../../../../../elsewhere.json", str(external)):
            manifest.write_text(json.dumps(dict(name="demo", version="1", mcpServers=target)))
            self.assertEqual(lookup()["path"], str(manifest))
        manifest.write_text("invalid")
        self.assertIsNone(lookup())

    def test_missing_files_and_directories_do_not_become_locations(self):
        for command in [self.home / "missing", self.home]:
            with self.subTest(command=command):
                item = self.displayed("local", {"command": str(command)}, write_config=False)
                self.assertEqual(item["locations"], [])

    def test_linked_executable_reveals_its_file_and_ignores_broken_links(self):
        target = self.executable("real binary")
        link = self.home / "linked"
        link.symlink_to(target)
        spec = {"command":str(link)}
        self.assertEqual(self.paths(self.displayed("local", spec)), [target, self.config])
        target.unlink()
        self.assertEqual(self.paths(self.displayed("local", spec)), [self.config])
        target.mkdir()
        self.assertEqual(self.paths(self.displayed("local", spec)), [self.config])

    def test_server_name_does_not_establish_permissions(self):
        item = self.displayed("sample_database", {"url":"https://example.invalid"})
        self.assertNotIn("read-only", item["description"].lower())

    def test_http_endpoint_redacts_credentials_path_query_and_fragment(self):
        url = "https://secret_user:secret_password@api.example.invalid:8443/secret_route?access=secret_query#secret_fragment"
        item = self.displayed("remote", {"url": url})
        self.assertEqual(item["endpoint"], "https://api.example.invalid:8443")
        self.assertEqual(self.paths(item), [self.config])

    def test_malformed_urls_fail_closed(self):
        for url in ["secret_url", "https://secret_user@", "https://example.invalid:secret_port/path",
                    "file:///secret_path", "http://[::1", "https://example.com\\secret_path", "https://bad host"]:
            with self.subTest(url=url):
                item = self.displayed("invalid", {"url": url})
                self.assertEqual(item["endpoint"], "")
        self.assertEqual(http_origin("https://user:password@[::1]:3210/private"), "https://[::1]:3210")

    def test_runtime_descriptions_explain_purpose(self):
        examples = {"node_repl": r"javascript|node\.js",
                    "cua_repl": r"browser|computer use|desktop|native app"}
        for name, purpose in examples.items():
            with self.subTest(name=name):
                item = self.displayed(name, {"command": str(self.home / "missing")})
                self.assertRegex(item["description"], re.compile(purpose, re.I))


if __name__ == "__main__":
    unittest.main()
