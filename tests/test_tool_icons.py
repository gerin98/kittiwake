"""Catalog icons from an isolated installed-plugin cache. No CLI or network."""
import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree.ElementTree import canonicalize

from backend.editor import process_request
from backend.tool_icons import add_plugin_icons


PLUGIN = dict(name="demo", marketplace="store", version="1.0")
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgVfT4"
                       "DwACCwFuI2pYUQAAAABJRU5ErkJggg==")
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><path d="M0 0H8V8Z"/></svg>'


class ToolIconTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.root = self.home/"plugins/cache/store/demo/abcd1234"
        self.manifest = self.root/".codex-plugin/plugin.json"
        self.manifest.parent.mkdir(parents=True)
        (self.root/"assets").mkdir()
        (self.root/"assets/light.png").write_bytes(PNG)
        (self.root/"assets/dark.svg").write_bytes(SVG)

    def install(self, interface):
        self.manifest.write_text(json.dumps(dict(name="demo", version="1.0", interface=interface)))

    def row(self, **fields):
        row = dict(PLUGIN, **fields)
        add_plugin_icons(self.home, [row])
        return row

    def test_catalog_uses_light_and_dark_logos_without_exposing_paths_or_affecting_editor(self):
        self.install(dict(logo="./assets/light.png", logoDark="./assets/dark.svg",
                          composerIcon="assets/dark.svg", composerIconDark="assets/light.png"))
        record = dict(PLUGIN, enabled=False, editable=True, _marketplacePath="/private/market.json")
        with patch("backend.editor.library_records", return_value=([record], 0)):
            catalog = process_request(self.home, {"action":"catalog", "kind":"plugins"})
            editor = process_request(self.home, {"action":"plugins"})
        self.assertEqual(editor["plugins"], [dict(PLUGIN, enabled=False, editable=True)])
        item, = catalog["plugins"]
        mime, encoded = item.pop("iconDark").split(",", 1)
        self.assertEqual(mime, "data:image/svg+xml;base64")
        self.assertEqual(canonicalize(base64.b64decode(encoded, validate=True)), canonicalize(SVG))
        self.assertEqual(item, dict(PLUGIN, icon="data:image/png;base64," + base64.b64encode(PNG).decode()))

    def test_independent_composer_fallbacks(self):
        self.install(dict(logo="missing.png", composerIcon="assets/light.png", composerIconDark="assets/dark.svg"))
        row = self.row()
        self.assertTrue(row["icon"].startswith("data:image/png;base64,"))
        self.assertTrue(row["iconDark"].startswith("data:image/svg+xml;base64,"))

    def test_svg_keeps_geometry_and_discards_styles_and_processing_instructions(self):
        self.install(dict(logo="assets/dark.svg"))
        style = b'<style>@import "https://example.invalid/style";</style>'
        (self.root/"assets/dark.svg").write_bytes(
            b'<?xml-stylesheet href="https://example.invalid"?>' + SVG.replace(b"<path", style+b"<path"))
        data = base64.b64decode(self.row()["icon"].split(",")[1])
        self.assertIn(b"M0 0H8V8Z", data)
        self.assertNotIn(b"style", data)
        self.assertNotIn(b"example.invalid", data)

    def test_icons_require_a_unique_matching_installation(self):
        self.assertEqual(self.row(), PLUGIN)
        self.install(dict(logo="assets/light.png"))
        for fields in (dict(version="2.0"), dict(marketplace="other"), dict(name="different")):
            self.assertEqual(self.row(**fields), dict(PLUGIN, **fields))
        duplicate = self.root.parent/"duplicate/.codex-plugin/plugin.json"
        duplicate.parent.mkdir(parents=True)
        duplicate.write_bytes(self.manifest.read_bytes())
        self.assertEqual(self.row(), PLUGIN)

    def test_non_rendering_svg_falls_back_to_another_icon(self):
        self.install(dict(logo="assets/dark.svg", composerIcon="assets/light.png"))
        for content in (b'<defs><circle r="10"/></defs>',
                        b'<style>path { fill:red }</style><g fill="none"><path d="M0 0H8V8Z"/></g>'):
            (self.root/"assets/dark.svg").write_bytes(
                b'<svg xmlns="http://www.w3.org/2000/svg">' + content + b'</svg>')
            self.assertTrue(self.row()["icon"].startswith("data:image/png;base64,"))

    def test_only_regular_files_inside_the_installation_are_eligible(self):
        outside = self.root.parent/"outside.png"
        outside.write_bytes(PNG)
        (self.root/"linked.png").symlink_to(outside)
        (self.root/"linked-folder").symlink_to(self.root/"assets")
        for value in ("https://example.invalid/logo.png", outside.as_uri(), str(outside), "../outside.png",
                      "linked.png", "linked-folder/light.png", "missing.png", "assets", "bad\x00.png"):
            with self.subTest(value=value):
                self.install(dict(logo=value, logoDark=value))
                self.assertEqual(self.row(), PLUGIN)

    def test_malformed_manifest_fields_and_unsafe_image_contents_are_omitted(self):
        for interface in (None, [], "assets/light.png", dict(logo=["assets/light.png"], logoDark={"path":1})):
            with self.subTest(interface=interface):
                self.install(interface)
                self.assertEqual(self.row(), PLUGIN)
        for filename, content in (("oversize.png", PNG + bytes(1024*1024)), ("invalid.png", b"BAD!" + PNG[4:]),
                                  ("wide.png", PNG[:16] + b"\xff"*4 + PNG[20:]), ("bad.svg", b"<svg>"),
                                  ("doctype.svg", b'<!DOCTYPE svg [<!ENTITY test "hi">]>' + SVG),
                                  ("script.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>'),
                                  ("fill.svg", SVG.replace(b"<path ", b'<path fill="url(https://example.invalid)" ')),
                                  ("external.svg", b'<svg xmlns="http://www.w3.org/2000/svg">'
                                                   b'<image href="https://example.invalid/image.png"/></svg>')):
            with self.subTest(filename=filename):
                (self.root/filename).write_bytes(content)
                self.install(dict(logo=filename))
                self.assertEqual(self.row(), PLUGIN)


if __name__ == "__main__":
    unittest.main()
