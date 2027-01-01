[Kittiwake](../README.md) / Development

# Development

## Project layout

| Directory | What you’ll find |
| --- | --- |
| [`macos/`](../macos/) | The native window, WebKit bridge, macOS preferences, app metadata and icon generator |
| [`web/`](../web/) | The profile editor, specialist icons, [skill, MCP and plugin views](../web/skills.js) and styles |
| [`backend/`](../backend/) | Profile validation, saves, Undo, [model catalogs](../backend/profile_catalog.py), [Codex CLI access](../backend/codex_client.py) and [tool switches](../backend/library_config.py) including [installed plugins](../backend/plugin_inventory.py) |
| [`tests/`](../tests/) | Offline Python and JavaScript tests, plus [integration checks](../tests/integration/) for the CLI and installer |
| [`docs/`](./) | Setup, feature guides and screenshots |

## Trace a profile save

1. In [`web/app.js`](../web/app.js), `preview()` sends the draft to the native app. Once the user reviews the file list, `confirmReview()` sends the save request on confirmation.
2. In [`macos/Main.swift`](../macos/Main.swift), `userContentController` receives each WebKit message. For profile requests, `backend()` runs Python and returns the JSON response to the editor.
3. In [`backend/editor.py`](../backend/editor.py), `request()` calls `plan()` for both actions. Preview returns the affected paths. Save checks for external edits, writes the files and records what Undo needs.

## Find the source

Choose **Kittiwake → Show Source in Finder** to open the checkout recorded by the [installer](../install). Reinstall from the new directory if you move the checkout. The app’s Resources folder contains a fallback copy of the source.

Run [`./build`](../build) from the checkout. When you add a source file, include it in the build script’s explicit file list so the bundled copy stays complete. See [setup](setup.md#before-you-start) for requirements and [storage and privacy](setup.md#storage-and-privacy) before sharing logs, screenshots or changes.

The sidebar and app icon share [one SVG](../web/kittiwake.svg). The [icon generator](../macos/icon.swift) renders the macOS sizes at build time.

## Run the tests

Run these commands from the repository root. The offline interface tests use Node.js and have been tested with Node 22.

```sh
python3 -B -m unittest discover
node tests/test_ui.cjs
```

After building, test the first installation, missing settings, upgrades and backups in a disposable home.

```sh
./build
python3 -B -m tests.integration.verify_install
```

The next two checks use the local Codex CLI with synthetic profiles and plugins in temporary directories.

```sh
python3 -B -m tests.integration.smoke_profiles
python3 -B -m tests.integration.smoke_inventory
```

Use the native WebKit check to exercise the built app with your own settings without saving. Omit `--check-skills --check-mcps --check-plugins` to skip the CLI inventory checks.

```sh
"Kittiwake.app/Contents/MacOS/Kittiwake" --check-ui --check-skills --check-mcps --check-plugins
```
