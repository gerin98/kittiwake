[Codex Profiles](../README.md) / Setup

# Install and update Codex Profiles

## Before you start

- Use a Mac running macOS 13 or later. Sign in to a desktop session so the installer can check the WebKit interface.
- Install Xcode Command Line Tools (including Swift). You’ll also need Python 3.11 or later. The app uses only the Python standard library.
- Install Codex, sign in and open its model picker to populate `models_cache.json` in your Codex home. The default location is `~/.codex`. An existing `config.toml` is optional.

The app uses your own models, profiles and tools. The project ships without accounts, API keys, model catalogs, profiles or specialist definitions.

## Install

Clone this repository using the URL in GitHub’s **Code** menu. Open Terminal in the cloned folder and run the following commands.

```sh
./build
./install
```

The build generates the icon, compiles for your Mac and signs the app locally. The installer checks the app using temporary sample data, copies it to `~/Applications/Codex Profiles.app` and opens it. Use `./install --no-launch` to skip opening the app. Installation leaves your Codex settings unchanged.

## First launch

Choose [**New profile**](profiles.md#create-a-profile) to experiment with model and agent settings while keeping your global choices intact. To change the defaults for new sessions, edit **Global defaults**. The app shows saved settings, which may differ from a running session or another client.

### Use a different Codex home

The app reads `CODEX_HOME` from its own environment. If you use a separate Codex home, quit the running app and launch the executable from Terminal. Substitute your directory for the example below.

```sh
CODEX_HOME="$HOME/.codex-other" "$HOME/Applications/Codex Profiles.app/Contents/MacOS/CodexProfiles"
```

## Update or uninstall

Quit Codex Profiles, then run these commands from your original checkout.

```sh
git pull --ff-only
./build
./install --replace
```

The installer keeps the previous app in `~/Library/Application Support/Codex Profiles/Backups/`. This backup covers the app bundle. [Undo last save](profiles.md#reload-discard-and-undo) restores the most recent settings change.

To uninstall, quit the app and remove `Codex Profiles.app` from `~/Applications`. Your saved settings remain available to Codex.

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| Model list missing or out of date | Refresh the model picker in Codex, then choose **Try again** or **Reload settings** in Codex Profiles. Models and supported modes depend on your account and Codex version. For a custom Ultra effort, [refresh its saved model list](profiles.md#refresh-an-ultra-model-list). |
| Python unavailable | Check that a compatible `python3` or versioned interpreter is available in `~/.local/bin`, a standard Homebrew or python.org location, or the app’s `PATH`. Finder can have a different environment from Terminal. Reopen the app after making changes. |
| Skills or MCPs unavailable | These pages require a compatible Codex CLI. The app checks standard installation locations, the Codex app bundle and absolute directories on its `PATH`. With a valid model cache, you can still edit profiles. |
| Settings changed outside the app | Check your edits before reloading. **Reload settings** asks before discarding drafts across pages. The editor can also reject external role files, symlinked settings or unsupported TOML layouts to protect existing data. |

## Storage and privacy

The paths below are relative to your Codex home.

| Location | Contents |
| --- | --- |
| `config.toml` | Global settings and switches for skills and MCP servers |
| `<name>.config.toml` | A named profile |
| `agents/` | Shared specialist definitions |
| `profile-editor-roles/<name>/` | Profile-specific copies of specialist definitions and instructions |
| `profile-editor-catalogs/` | Model list snapshots for custom Ultra effort overrides |
| `.profile-editor-undo.json` | Previous contents of files affected by the last save |

**Keep the undo file private.** It can contain credentials from your settings. The app writes it with owner-only permissions. Its contents are Base64-encoded and unencrypted. Deleting the file discards the undo point.

Keep your Codex home outside the checkout. Exclude real configuration, credentials, caches, undo files and built apps from commits. Check screenshots and logs for private instructions or local paths before sharing.

Appearance, specialist icons and confirmed group choices live in macOS preferences. Each Codex home has its own icons and groups. The installer records the checkout path in `~/Library/Application Support/Codex Profiles/Source.txt` for [Show Source in Finder](development.md#find-the-source).
