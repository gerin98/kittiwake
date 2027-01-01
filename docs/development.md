[Codex Profiles](../README.md) / Development

# Development

## Find the source

Choose **Codex Profiles → Show Source in Finder** to open the checkout recorded by the installer. Reinstall from the new directory if you move the checkout. The app’s Resources folder contains a fallback copy of the source.

Build from the checkout with `./build`. See [setup](setup.md#before-you-start) for requirements and [storage and privacy](setup.md#storage-and-privacy) before sharing logs, screenshots or changes.

## Project layout

| Area | Files |
| --- | --- |
| Native window, WebKit bridge and macOS preferences | `Main.swift`, `Info.plist` |
| Profile editor, specialist icons and tool lists | `index.html`, `app.js`, `icons.js`, `skills.js`, `styles.css` |
| Configuration validation, review, saves and Undo | `editor.py` |
| Ultra model catalog overrides | `profile_catalog.py` |
| Codex CLI discovery and tool details | `codex_client.py`, `skill_inventory.py`, `mcp_inventory.py`, `mcp_details.py` |
| Skill and MCP switches | `library_config.py` |
| App icon, packaging and installation | `icon.py`, `build`, `install` |

## Run the tests

Run the offline checks from the checkout. The interface tests require Node.js and have been tested with Node 22.

```sh
python3 -B -m unittest discover
node test_ui.cjs
```

After building, test the first installation, missing settings, upgrades and backups in a disposable home.

```sh
./build
python3 -B verify_install.py
```

The next two checks use the local Codex CLI with synthetic profiles and plugins in temporary directories.

```sh
python3 -B smoke.py
python3 -B smoke_inventory.py
```

Use the native WebKit check to exercise the built app with your own settings without saving. Omit `--check-skills --check-mcps` to skip the CLI inventory checks.

```sh
"Codex Profiles.app/Contents/MacOS/CodexProfiles" --check-ui --check-skills --check-mcps
```
