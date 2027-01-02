[Kittiwake](../README.md) / Setup

# Install and update Kittiwake

## Before you start

- Use a Mac running macOS 13 or later. The release DMG requires Apple silicon.
- Install [Python 3.11 or later](https://www.python.org/downloads/macos/). The app uses only the Python standard library.
- Install Codex, sign in and open its model picker to populate `models_cache.json` in your Codex home. The default location is `~/.codex`. An existing `config.toml` is optional.

The app uses your own models, profiles and tools. The project ships without accounts, API keys, model catalogs, profiles or specialist definitions.

## Install

1. Download the `.dmg` under **Assets** on the [latest release](https://github.com/gerin98/kittiwake/releases/latest).
2. Open the disk image and drag **Kittiwake** onto **Applications**. If you already have a copy, follow [Update or uninstall](#update-or-uninstall).
3. Eject the disk image and open Kittiwake from Applications.

To check the download, save the matching `.dmg.sha256` file in the same folder. In Terminal, run `shasum -a 256 -c Kittiwake-1.9.2-arm64.dmg.sha256` there, substituting your version. The result should say `OK`.

### Build from source

Install Xcode Command Line Tools (including Swift) and sign in to a desktop session so the installer can check the WebKit interface. Clone this repository using GitHub’s **Code** menu. For a versioned build, check out the tag shown on the [latest release](https://github.com/gerin98/kittiwake/releases/latest). Builds from `main` show the baseline version and may offer an update even when your source is newer. Open Terminal in the cloned folder and run the following commands.

```sh
./build
./install
```

The build generates the icon, compiles for your Mac and signs the app locally. The installer checks the app using temporary sample data, copies it to `~/Applications/Kittiwake.app` and opens it. Use `./install --no-launch` to skip opening the app. The installer and automated checks leave your Codex home unchanged.

## First launch

The downloaded app is ad hoc signed and hasn’t been notarized by Apple. If macOS blocks it, only proceed if you trust the download. After trying to open it, review [Apple’s guidance](https://support.apple.com/en-us/102445) on **System Settings → Privacy & Security → Open Anyway**.

On the first successful launch for each Codex home, the app checks the global `AGENTS.md` for delegation instructions. If it finds none, it adds a short [specialist delegation rule](profiles.md#automatic-delegation) for all profiles. This setup leaves your undo copy intact. Subagents use additional tokens.

Choose [**New profile**](profiles.md#create-a-profile) to experiment with model and agent settings while keeping your global choices intact. To change the defaults for new sessions, edit **Global defaults**. The app shows saved settings, which may differ from a running session or another client.

### Use a different Codex home

The app reads `CODEX_HOME` from its own environment. If you use a separate Codex home, quit the running app and launch the executable from Terminal. Substitute your directory for the example below.

```sh
CODEX_HOME="$HOME/.codex-other" "/Applications/Kittiwake.app/Contents/MacOS/Kittiwake"
```

## Update or uninstall

**In the app**, choose **Kittiwake → Check for Updates…**. To check periodically while the app is open, turn on **Automatically Check for Updates** in the same menu. This is off by default. You choose when to install. Finish any edits before restarting. Saved profiles live outside the app bundle.

Kittiwake uses [Sparkle](https://sparkle-project.org/) to verify the update feed and the downloaded DMG with Kittiwake’s public key. The app contacts GitHub for these checks. It doesn’t send your Codex settings or use your GitHub sign-in.

**For private releases or older versions**, use [the latest DMG](https://github.com/gerin98/kittiwake/releases/latest). A private feed requires a browser sign-in, so the app offers to open GitHub. Quit Kittiwake and replace your existing copy in the same folder. If you installed from source, drag the app into `~/Applications` to avoid a second copy in `/Applications`. Eject the image and reopen the app.

**To update from source**, quit Kittiwake. In your original checkout, replace `vX.Y.Z` with the published release tag.

```sh
git fetch origin --tags
git switch --detach vX.Y.Z
./build
./install --replace
```

The installer keeps the previous app in the `~/Library/Application Support/Kittiwake/Backups/` folder. This backup covers the app bundle. [Undo last save](profiles.md#reload-discard-and-undo) restores the most recent settings change.

To uninstall, quit the app and remove `Kittiwake.app` from `/Applications` or `~/Applications`. Your Codex home, including saved settings and any undo copy, stays on disk. To remove the copy, use **Settings → Delete undo copy** before uninstalling.

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| Model list missing or out of date | Refresh the model picker in Codex, then choose **Try again** or **Reload settings** in Kittiwake. Models and supported modes depend on your account and Codex version. For a custom Ultra effort, [refresh its saved model list](profiles.md#refresh-an-ultra-model-list). |
| Python unavailable | Check that a compatible `python3` or versioned interpreter is available in `~/.local/bin`, a standard Homebrew or python.org location, or the app’s `PATH`. Finder can have a different environment from Terminal. Reopen the app after making changes. |
| Skills, MCPs or plugins unavailable | These pages require a compatible Codex CLI. The app checks standard installation locations, the Codex app bundle and absolute directories on its `PATH`. With a valid model cache, you can still edit profiles. |
| Settings changed outside the app | Check your edits before reloading. **Reload settings** asks before discarding drafts across pages. The editor can also reject external role files, symlinked settings or unsupported TOML layouts to protect existing data. |

## Storage and privacy

The app reads the files below in your Codex home. It also reads `models_cache.json` for available models. The profile editor runs locally and uses a bundled WebKit page. It shows selected settings, including specialist instructions. Save previews list the affected files without displaying the full configuration.

| Location | Contents |
| --- | --- |
| `config.toml` | Global settings and switches for skills, MCP servers and plugins |
| `<name>.config.toml` | A named profile and its overrides for skills, MCP servers and plugins |
| `AGENTS.md` | Global instructions, including any [automatic delegation rule](profiles.md#automatic-delegation). A confirmed update to an older specialist list saves the entire previous file in Undo. |
| `agents/` | Shared specialist definitions |
| `profile-editor-roles/<name>/` | Profile-specific copies of specialist definitions and instructions |
| `profile-editor-catalogs/` | Model list snapshots for custom Ultra effort overrides |
| `.profile-editor-undo.json` | Previous contents of files affected by the last save |

**Keep the undo file private.** The app saves previous file contents with owner-only permissions. The contents are Base64-encoded and unencrypted, so they can include credentials and private instructions. Other programs running as you can read them.

Choose **Kittiwake → Settings → Delete undo copy** and confirm to discard the last undo point. Current settings and open drafts stay intact. The next save that changes files creates another copy. If the app cannot start, you can remove `.profile-editor-undo.json` from the relevant Codex home while the app is closed. Deleting the file does not remove copies in system backups.

The app runs a local Python interpreter and queries the installed Codex CLI for [skills, MCP servers and plugins](skills-and-mcps.md). It checks local plugin definitions and shows selected paths and HTTP origins. The editor does not send a prompt to a model. The CLI has its own account and network behavior. Use trusted installations of both tools.

When the Tool catalog loads or refreshes, Kittiwake compares author emails locally for [Custom group suggestions](skills-and-mcps.md#git-author-and-suggestions). Inside a Git repository, it uses the effective `author.email` or falls back to `user.email`. For skills outside a repository, it checks both settings in your global Git configuration and its included files, even for inactive `includeIf` profiles.

The lookup never fetches from remotes. It passes only the author’s name and any suggestion to the interface. Email addresses stay in the local lookup.

Keep your Codex home outside the checkout. Exclude real configuration, credentials, caches, undo files and built apps from commits. Follow the [reporting guide](../SECURITY.md) before sharing a bug report.

Kittiwake saves appearance, profile and specialist icons, launch flags and group choices in macOS preferences. Each Codex home has its own icons, flags and groups. The app appends [launch flags](profiles.md#edit-profile-details) to `codex -p <name>` and copies the full command without running it. Keep credentials and other secrets out of the flags.

The installer records the checkout path in `~/Library/Application Support/Kittiwake/Source.txt` for [Show Source in Finder](development.md#find-the-source).
