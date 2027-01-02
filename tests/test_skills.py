"""Offline tests of Codex skill metadata and the stdio protocol using a disposable stub."""
import json
from pathlib import Path
import plistlib
import shlex
import sys
import tempfile
import unittest

from backend.skill_inventory import normalize_skills, inventory


HOME = "/example/test/.codex"
PERSONAL = HOME + "/skills/review/SKILL.md"
CACHED = HOME + "/plugins/cache/openai-api-curated/notion/abcd1234/skills/review/SKILL.md"


def skill(**changes):
    entry = dict(name="review", description="Review the selected diff.", scope="user",
                 path=PERSONAL, enabled=True, pluginId=None, interface=None)
    entry.update(changes)
    return entry


class SkillInventoryTests(unittest.TestCase):
    def test_interface_and_plugin_id_take_precedence_over_scope(self):
        entry = skill(pluginId="notion@openai-api-curated",
                      interface=dict(displayName="Notion Review", shortDescription="Check a draft"))
        result = normalize_skills([entry])
        self.assertRegex(result[0].pop("key"), r"^[a-f0-9]{64}$")
        self.assertRegex(result[0].pop("groupKey"), r"^[a-f0-9]{64}$")
        self.assertEqual(result, [
            dict(name="review", title="Notion Review", description=entry["description"],
                 short="Check a draft", category="plugins", plugin="notion", pluginMarketplace="openai-api-curated",
                 path="", enabled=True, editable=True, included=False)
        ])

    def test_classify_scopes_without_interface_or_plugin(self):
        for scope, category in (("user", "personal"), ("system", "builtin"),
                                ("admin", "other"), ("repo", "other")):
            with self.subTest(scope=scope):
                entry = skill(scope=scope, path=f"/example/{scope}/review/SKILL.md")
                item, = normalize_skills([entry])
                self.assertEqual(item["category"], category)
                self.assertEqual(item["plugin"], "")
                self.assertEqual(item["path"], entry["path"] if category == "personal" else "")
                self.assertTrue(item["title"])
                self.assertEqual(item["description"], entry["description"])

    def test_cache_fallback_extracts_plugin_when_metadata_is_absent(self):
        entry = skill(path=CACHED)
        del entry["pluginId"]
        item, = normalize_skills([entry])
        self.assertEqual((item["category"], item["plugin"]), ("plugins", "notion"))
        self.assertEqual(item["path"], "")

    def test_plugin_metadata_beats_cache_path(self):
        entry = skill(path=CACHED, pluginId="other-plugin@my-marketplace")
        item, = normalize_skills([entry])
        self.assertEqual((item["category"], item["plugin"]), ("plugins", "other-plugin"))

    def test_included_badge_requires_exact_bundled_or_runtime_marketplace(self):
        for source, included in (("openai-bundled", True), ("openai-primary-runtime", True),
                                 ("openai-api-curated", False), ("openai-bundled-extra", False)):
            item, = normalize_skills([skill(name="sheets:build", path=CACHED,
                                            enabled=False, pluginId="sheets@"+source)])
            self.assertEqual(item["included"], included)
            self.assertTrue(item["editable"])
        self.assertFalse(normalize_skills([skill()])[0]["included"])

    def test_same_skill_from_distinct_sources_and_disabled_entries_are_preserved(self):
        local = skill()
        plugin = skill(path=CACHED, enabled=False)
        items = normalize_skills([local, plugin, local.copy(), plugin.copy()])
        self.assertEqual(len(items), 2)
        sources = {item["category"]: (item["path"], item["enabled"]) for item in items}
        self.assertEqual(sources, {"personal": (PERSONAL, True), "plugins": ("", False)})

    def test_identity_includes_name_as_well_as_path(self):
        items = normalize_skills([skill(), skill(name="second-review"), skill()])
        self.assertCountEqual([item["name"] for item in items], ["review", "second-review"])

    def test_group_preference_survives_plugin_update_but_switch_stays_file_specific(self):
        original, = normalize_skills([skill(path=CACHED)])
        updated, = normalize_skills([skill(path=CACHED.replace('abcd1234', 'v2'), enabled=False)])
        other_source, = normalize_skills([skill(path=CACHED, pluginId="notion@other-store")])
        self.assertEqual(original["groupKey"], updated["groupKey"])
        self.assertNotEqual(original["key"], updated["key"])
        self.assertNotEqual(original["groupKey"], other_source["groupKey"])

    def test_same_named_items_keep_independent_group_preferences(self):
        alternate = CACHED.replace('/review/', '/alternate/')
        items = normalize_skills([skill(), skill(path=PERSONAL.replace('/review/', '/alternate/')),
                                  skill(path=CACHED), skill(path=alternate)])
        self.assertEqual(len({s["groupKey"] for s in items}), 4)
        pair = normalize_skills([skill(path=CACHED), skill(path=alternate)])
        for path in (CACHED, alternate):
            single, = normalize_skills([skill(path=path)])
            self.assertIn(single["groupKey"], {s["groupKey"] for s in pair})
        updated = normalize_skills([skill(path=p.replace("abcd1234", "v2")) for p in (CACHED, alternate)])
        self.assertEqual([s["groupKey"] for s in pair], [s["groupKey"] for s in updated])

    def test_multiple_cache_versions_cannot_share_one_preference(self):
        items = normalize_skills([skill(path=CACHED), skill(path=CACHED.replace("abcd1234", "v2"))])
        self.assertEqual(len(items), 2)
        self.assertTrue(all(item["groupKey"] == "" for item in items))
        self.assertTrue(all(item["editable"] for item in items))

    def test_only_display_metadata_is_exposed_to_the_webview(self):
        entry = skill(instructions="private body", credentials={"token": "private key"},
                      interface={"displayName": "Review", "shortDescription": "Check a diff",
                                 "defaultPrompt": "private prompt", "other": "private detail"})
        result = normalize_skills([entry])
        item, = result
        self.assertEqual(set(item), {"name", "title", "description", "short", "category",
                                 "plugin", "path", "enabled", "key", "groupKey", "editable", "included"})
        self.assertNotIn("private", json.dumps(result))


class SkillRequestTests(unittest.TestCase):
    def query(self, reply, timeout=3):
        with tempfile.TemporaryDirectory(prefix="skill library ") as tmp:
            app = Path(tmp) / "stub"
            # A shebang cannot quote an interpreter path that contains spaces.
            app.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I -B "$0.py" "$@"\n')
            app.with_suffix(".py").write_text('''
import sys,json,os,time
assert sys.argv[1:] == ["app-server", "--stdio"]
first = json.loads(input())
assert first["method"] == "initialize"
print(json.dumps({"id":first["id"],"result":{}}),flush=True)
assert json.loads(input())["method"] == "initialized"
request = json.loads(input())
assert request["method"] == "skills/list"
assert request["params"]["forceReload"] is True
assert os.path.samefile(request["params"]["cwds"][0],".")
''' + reply)
            app.chmod(0o700)
            return inventory(app, Path(tmp), timeout)

    def test_client_advertises_the_app_version(self):
        with (Path(__file__).resolve().parents[1]/"macos/Info.plist").open("rb") as source:
            expected = plistlib.load(source)["CFBundleShortVersionString"]
        result = self.query('''
version = first["params"]["clientInfo"]["version"]
row = {"skills":[{"name":"example", "description":version}]}
print(json.dumps({"id":request["id"], "result":{"data":[row]}}),flush=True)
''')
        self.assertEqual(result["skills"][0]["description"], expected)

    def test_interleaved_messages_multi_chunk_reply_and_issues(self):
        result = self.query('''
print(json.dumps({"method":"notice","params":{}}))
print(json.dumps({"id":2,"method":"unrelated"}))
skill = dict(name="hello", scope="user", path="/tmp/Hello World/SKILL.md", description="a"*80000)
row = {"skills":[skill,skill],"errors":[{"message":"sensitive failure"}]}
print(json.dumps({"id":request["id"],"result":{"data":[row]}}),flush=True)
assert sys.stdin.read() == ""
''')
        self.assertEqual(len(result["skills"]), 1)
        self.assertEqual(result["skills"][0]["path"], "/tmp/Hello World/SKILL.md")
        self.assertEqual(result["issues"], 1)
        self.assertNotIn("sensitive failure", json.dumps(result))

    def test_rpc_error_incomplete_and_corrupt_results(self):
        for reply in ('print(json.dumps({"id":2,"error":{"message":"sensitive failure"}}))',
                      'print(json.dumps({"id":2,"result":{"data":[]}}))', 'print("bad data")', ''):
            with self.subTest(reply=reply), self.assertRaises(ValueError) as error:
                self.query(reply)
            self.assertNotIn("sensitive failure", str(error.exception))

    def test_unresponsive_server_times_out(self):
        with self.assertRaises(TimeoutError):
            self.query("time.sleep(30)", timeout=0.25)


if __name__ == "__main__":
    unittest.main()
