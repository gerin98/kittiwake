<p align="center">
  <img src="web/kittiwake.svg" width="96" height="96" alt="">
</p>

<h1 align="center">Kittiwake</h1>

<p align="center">
  <a href="https://github.com/gerin98/kittiwake/actions/workflows/ci.yml?query=branch%3Amain">
    <img src="https://github.com/gerin98/kittiwake/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status for main">
  </a>
</p>

<p align="center">
  <strong>The right agents, tools and settings for every task.</strong><br>
  An independent macOS profile manager for Codex.
</p>

Save one profile for quick fixes and another for code reviews. Choose a profile in the sidebar, set up its agents and tools, then copy its launch command.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/kittiwake-dark.png">
  <img src="docs/images/kittiwake.png" alt="The Focus profile’s Agents tab in Ultra mode, with tabs for Skills, MCPs and Plugins and the Tool catalog in the sidebar.">
</picture>

- [**Profiles**](docs/profiles.md) — Choose models and reasoning effort, preview file changes and undo your last save.
- [**Specialists**](docs/profiles.md#subagents-and-specialists) — Use existing roles or create shared and private specialists with their own instructions, models and icons.
- [**Context overview**](docs/skills-and-mcps.md#compare-saved-profiles) — Review one profile’s MCP servers, skills, plugins and specialists. Turn on comparison to see what differs from another profile or global defaults.
- [**Skills and MCP servers**](docs/skills-and-mcps.md) — Review skill, server and plugin switches together for a profile or for global defaults. Try a [travel profile with just your flight server](docs/skills-and-mcps.md#use-only-the-flight-server-in-a-travel-profile).
- [**Plugins**](docs/skills-and-mcps.md#manage-installed-plugins) — Turn a plugin on or off for one profile or set the global default. Its individual skill and MCP settings stay intact.
- [**Tool catalog**](docs/skills-and-mcps.md#browse-the-tool-catalog) — Look up sources and files or organize skills and MCP servers into groups while keeping your draft open.

## Privacy

**Kittiwake has no telemetry and collects no usage data.** Profile editing and Git author matching run locally without network requests. Kittiwake never uploads your settings, undo copy or Git email addresses.

Optional update checks contact GitHub. Automatic checks are off by default. Kittiwake uses the installed Codex CLI to list tools, and that CLI can access the network independently. See [storage and privacy](docs/setup.md#storage-and-privacy) for details.

## Install on macOS

[**Download the latest DMG for Apple silicon**](https://github.com/gerin98/kittiwake/releases/latest). You’ll need macOS 13+, Python 3.11+ and Codex. Sign in to Codex and open its model picker once.

Open the DMG, drag **Kittiwake** into **Applications** and eject the disk image. The app is ad hoc signed and hasn’t been notarized by Apple. See [first launch and updates](docs/setup.md#first-launch) if macOS blocks it or you already have a copy.

On the first successful launch for each Codex home, Kittiwake adds a short [automatic delegation rule](docs/profiles.md#automatic-delegation) to the global `AGENTS.md` unless it finds existing delegation instructions. Subagents use additional tokens.

Choose **Kittiwake → Check for Updates…** to get the next release. [Automatic checks](docs/setup.md#update-or-uninstall) are optional. For private releases, use the GitHub link in the app and sign in with your browser.

### Install from source

To build it yourself, install Xcode Command Line Tools, clone this repository, check out the [published release tag](https://github.com/gerin98/kittiwake/releases/latest) and run these commands from the project folder. Development builds from `main` use the baseline version. The first build downloads and verifies [Sparkle](https://sparkle-project.org/), the macOS update framework.

```sh
./build
./install
```

Choose **New profile**, name it `focus` and select **Create draft**. Choose **Review profile** → **Install profile**, then run `codex -p focus`.

[Setup and updates](docs/setup.md) · [Troubleshooting](docs/setup.md#troubleshooting)

**Before sharing a bug report**, remove private instructions, paths and credentials. Never attach your settings or undo file. [Report a security issue privately](SECURITY.md).

## Explore the code

Follow a profile save from the [web editor](web/app.js) through the [macOS WebKit bridge](macos/Main.swift) to the [Python code that updates your settings](backend/editor.py). The [development guide](docs/development.md) maps the rest of the project and explains how to run the [tests](tests/).

## License

Kittiwake is source-available under the [MIT + No Capture License (MITNC-1.1)](LICENSE). Section 2 restricts use by certain AI providers and related parties based on their research and access policies.

Kittiwake is an independent project and is not affiliated with or endorsed by OpenAI.
