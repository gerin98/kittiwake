# Codex Profiles

A macOS app for editing local Codex settings. Choose a model and reasoning effort, create named profiles, configure specialist subagents, and manage skills and MCP servers. Review the affected files before saving and undo your most recent save.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/codex-profiles-dark.png">
  <img src="docs/images/codex-profiles.png" alt="The sample Focus profile in Ultra mode, with lead agent settings, subagent defaults and four specialists.">
</picture>

The app reads your own Codex home. The project ships without accounts, API keys, profiles, specialist definitions or model catalogs.

## Install from source

You’ll need a Mac running macOS 13 or later, Xcode Command Line Tools (including Swift), Python 3.11 or later, and a local Codex installation. Use a signed-in macOS desktop session for the WebKit installation check. The app uses only the Python standard library.

1. Start Codex, sign in and open its model picker to populate `models_cache.json`. The default Codex home is `~/.codex`. An existing `config.toml` is optional.
2. Clone the repository using the URL in GitHub’s **Code** menu. Open Terminal in the cloned folder.
3. Build and install the app.

```sh
./build
./install
```

The build generates the icon, compiles for the current Mac and signs the bundle locally. The installer checks it with temporary sample data, copies it to `~/Applications/Codex Profiles.app` and opens it. Use `./install --no-launch` to skip opening it. Installation leaves Codex settings alone.

For updates, quit Codex Profiles and run these commands from the same checkout.

```sh
git pull --ff-only
./build
./install --replace
```

The previous app goes into `~/Library/Application Support/Codex Profiles/Backups/`. To uninstall, quit the app and remove it from `~/Applications`. Your saved Codex settings remain available to Codex.

## First run

Choose **Global defaults** or **New profile**. Try a named profile such as `focus` if you want to leave your global choices alone. Select a model and effort, review the proposed files and confirm. Start a new session with `codex -p focus`. Model availability, modes and specialist support depend on your local Codex version and account.

- **Missing models** — Refresh the model picker in Codex, then choose **Try again** or **Reload settings**. This app reads the local cache and cannot grant access to models.
- **Python not found** — The app checks `~/.local/bin`, common Homebrew and python.org paths and its own `PATH`. Finder can have a different environment than Terminal. Make a compatible `python3` or versioned interpreter available there and reopen the app.
- **Skills or MCPs unavailable** — These pages require a compatible Codex CLI. The app checks standard installation locations, the Codex app bundle and absolute directories on `PATH`. The profile editor can run with a valid model cache even when the CLI is unavailable.
- **Custom Codex home** — To open the app with an alternate set of settings, quit the running instance, then launch the executable with `CODEX_HOME` set in the same command.

```sh
CODEX_HOME="$HOME/.codex-other" "$HOME/Applications/Codex Profiles.app/Contents/MacOS/CodexProfiles"
```

## Editing profiles

1. Choose Global defaults or an installed profile in the sidebar. The controls show saved configuration, which may differ from a running session.
2. Change the lead, reasoning, subagent defaults, maximum number of simultaneous subagents and individual specialist settings. Choose New profile to copy the visible choices into a named draft. New profiles copy the model and agent choices only.
3. **No pending changes** means the current settings match the saved profile. Edit a setting to show **Review changes**, or choose **Review profile** on a new draft. Check the settings and files, then confirm. Existing unrelated settings stay in place. The copy icon copies the CLI launch command.
4. To use a saved profile's model choices without a CLI flag, select it and choose Use as default. Review before applying. This updates the global model, subagent defaults and changed global specialist definitions. Other profiles can inherit these changes. Start a new Codex session after saving.
5. Use **Discard** to drop edits you haven’t saved. Use **Undo last save** to reverse the last saved change.

## Sidebar actions

- **Reload settings** rereads saved profiles, specialist files and the local model cache. It refreshes the Skills and MCPs lists when you open them. Use it after editing settings elsewhere. Reload asks before discarding unsaved edits and preserves the undo point. To find the model count, open **Settings** with **⌘,**.
- **Undo last save** asks for confirmation and restores the previous contents of every file affected by the latest save in this app. It can remove a newly created profile or bring back a deleted specialist. The app stops if an affected file has changed since that save. There’s one undo point across profiles, specialists, skills and MCP servers. It survives a restart, is replaced by the next save and is cleared when you use it.

## Subagents and specialists

Click ⓘ beside **Subagent defaults** or **Specialists** for a short guide with an example you can copy. The first guide reflects the concurrent limit in your draft. The second uses one of the available roles.

Subagents take on parts of a task in separate threads. The lead agent checks the results and combines them. The concurrent limit sets how many helpers can be open in addition to the lead. Ask for delegation in your prompt or set a rule in `AGENTS.md` or a skill. Helpers use additional tokens.

A specialist is a saved role with a name, a description of when to use it and instructions for doing the work. A fixed model or reasoning effort on the role overrides the corresponding default. For the full selection rules, see [OpenAI’s subagent guide](https://learn.chatgpt.com/docs/agent-configuration/subagents?surface=cli).

Click a specialist’s name or the ⓘ beside it to see its purpose and a sample request. **Copy prompt** puts the example on your clipboard. Paste it into a Codex chat and adapt it to your task. **Done** or **Escape** returns to your draft. Opening help and copying an example leave the profile unchanged.

To request a specialist directly, name it in your prompt. If you have a role called `code_reviewer`, try “Use code_reviewer to review my current diff for regressions and missing tests.”

## Choose an icon and color

- For a new specialist or a draft, choose **Icon & color** beside the name. Search the 48 icons by name or purpose, select one of 12 colors, then choose **Use icon**. The selection appears in the draft and review. It is saved only after the specialist is successfully installed.
- For a saved specialist, click its name or ⓘ, then **Change icon** and **Save icon**. Choose **Reset** in the picker to return to the default appearance. Cancel or Escape leaves the previous choice in place.
- Colors adapt to the current theme. Icons are local preferences keyed by the specialist definition file. Profiles that inherit the same file share its icon. A private copy can have its own icon. Customizing an installed role’s appearance leaves the Codex settings, prompts and Undo point unchanged.

## Create a specialist

1. Select **Global defaults** to make the role available across profiles, or choose a named profile to keep it there.
2. Choose **New specialist** in the Specialists section. To start from an existing specialist, click its ⓘ, expand **Configuration** to see its file and instructions, then choose **Use as template**.
3. Give it a unique name such as `release_auditor`. The description tells Codex when to use the role. Instructions tell the specialist what to do and what results to return. Choose a model or reasoning effort only if the specialist needs a fixed choice.
4. Select **Add to draft**. Click a row marked **New** to edit or remove the pending role. Choose **Review changes** (or **Review profile** for a new profile), check the destination and files, then confirm. Undo last save can reverse this installation.
5. In a new Codex session, ask for the role by name. For example, “Use release_auditor to check the release notes against this diff.” Adding a role leaves your `AGENTS.md` delegation rules unchanged.

Global definitions live in `~/.codex/agents/<name>.toml`. Profile-only specialists live under `profile-editor-roles/<profile>/` and are registered in `<profile>.config.toml`. **Use as default** keeps profile-only roles private to their profile. Creating a new profile from an existing one copies its private roles. Templates retain supported feature and skill restrictions. The app stops if it cannot copy extra settings safely.

## Remove a specialist

Choose the trash icon on a specialist row to mark it for removal. **Restore** cancels that change in your draft. Choose **Review changes** to see the affected profiles and files, then **Confirm removal**. **Undo last save** restores the previous files until your next save. A new, unsaved specialist can be discarded directly.

- In **Global defaults**, removal affects all profiles that inherit the specialist. Profiles with their own saved copies keep them.
- In a named profile, the trash icon removes a profile-only specialist. A curved arrow removes a local override so the profile uses the global definition again.
- A link icon means the profile inherits that specialist. Codex cannot hide a single inherited specialist in just one profile. Click the link for a shortcut to **Global defaults**.

Your `AGENTS.md` delegation rules stay unchanged. Review any rules that still mention a removed specialist.

## Browse installed skills

Choose **Skills** in the sidebar. The app asks the local Codex CLI for its skill list from your home directory, so it excludes skills available only inside individual projects. Use **Refresh** after adding or removing skills. This leaves any unsaved profile changes intact.

- **Personal** shows the full `SKILL.md` path Codex reported. Select the path, click the copy icon to copy it, or click the folder icon to reveal the file in Finder.
- **Plugins** identifies the plugin that provides each skill. **Included with Codex** marks plugins from the `openai-bundled` and `openai-primary-runtime` sources. **Built-in** lists Codex’s system skills. **Other** appears only when Codex reports an additional source.
- Search by name, plugin, description or personal file path. Click the skill name or ⓘ for the full description. Disabled skills are labeled.

Browsing the inventory uses the local `skills/list` request over standard input and output. It does not run a skill, submit a prompt or modify skill files. The editor still works if the CLI is unavailable.

## Browse MCP servers

Choose **MCPs** for the servers listed by `codex mcp list --json`. **Custom** groups servers you built or customized. **Installed** groups servers you use from apps, services and plugins. Use **All sources** to narrow either group to **Direct setup** for servers configured in your Codex settings, **Plugins** for those supplied by plugins, or **Other** when the source is unclear.

To move a server, click its name or ⓘ and select **Custom** or **Installed** under **Group**. The choice saves immediately in Codex Profiles preferences on this Mac. It follows the server’s name and source across refreshes and updates. New servers start in **Installed** until you mark them **Custom**. Moving a server leaves files, on/off switches, unsaved edits and Undo history alone.

The switch reports the configured setting. Connectivity and authentication may vary by session. A server with an unknown or ambiguous source has a read-only switch. You can still choose its group.

Click a name or its ⓘ for the description, connection type, saved status and available locations. Search matches descriptions, paths and HTTP origins. The descriptions are short guides keyed to known server names. New or unrecognized servers get a general explanation based on their plugin or connection type.

- **Local process** shows a verified executable, launch script or Python module when the app can identify one. Symlinks point to the resolved file.
- **HTTP** shows the protocol, host and optional port. **Local HTTP** identifies a loopback address. The copy button copies only this origin. User information, routes, queries, fragments and headers stay hidden.
- **Plugin definition** points to the installed plugin’s server file when the cache has a unique match. The app can also show the plugin manifest and your Codex settings file. The folder icon selects a local file in Finder. The copy icon copies its full path.

Reading details does not launch the listed servers. The interface omits raw command lines, environment values and authentication settings. Choose **Refresh** to check for updates after installing or moving a server.

## Turn a skill or MCP server on or off

1. Open **Skills** or **MCPs** and flip one or more switches. A dot in the sidebar identifies each page with unsaved edits. You can search, filter or switch pages without losing these changes.
2. Choose **Review changes** on that page. Check the list and choose **Save changes**, or choose **Discard** to clear this page’s edits. Saving writes `config.toml` in your Codex home. It leaves your other drafts untouched. **Undo last save** restores the previous file until the next save.
3. Restart Codex to pick up your new defaults. Named profiles and projects can override these choices.

Skill switches use [Codex skill rules](https://learn.chatgpt.com/docs/build-skills#enable-or-disable-local-codex-skills). Personal and system skills use a file path. A unique plugin skill uses its qualified name so it continues to match after an update. Duplicate names use individual paths. The app keeps the skills installed.

MCP switches use [Codex server settings](https://learn.chatgpt.com/docs/extend/mcp?surface=cli). They change only the selected server’s `enabled` setting. Turning off a plugin server leaves the plugin and its other features in place.

## Modes and appearance

- Choose **Codex Profiles → Settings…** in the app menu or press **⌘,**. **Match macOS** follows your system. **Light** and **Dark** apply immediately. Your choice is saved in this app’s macOS preferences, separately from your profiles. Use Back or Escape to return to your draft.
- Settings lists the models available via Codex, their default Ultra effort and Persistent support. The count reflects the Codex model picker.
- **Standard** lets you choose a reasoning effort supported by the lead model. **Ultra** encourages parallel delegation. **Auto** uses the selected model’s default Ultra effort. **Inherit** uses a matching global override. **Persistent** keeps working toward the goal and lets Codex manage reasoning. Unavailable modes are dimmed.
- A specific Ultra effort saves a model list under `profile-editor-catalogs/` and references it from that profile. Global overrides can affect inheriting profiles. Your original Codex cache stays untouched. To remove the copy, select Auto or Inherit, or switch modes, then review and save.
- When your Codex model list changes, choose **Reload settings** and **Review refresh** on the affected profile. If a global copy keeps Codex from refreshing the account list, switch the global Ultra effort to Auto first.

## Storage and privacy

Keep your Codex home outside the checkout. Never commit real configuration, model caches, undo history, credentials, or a built app. Check screenshots and logs for local paths and private instructions before sharing them.

| Location | What it contains |
| --- | --- |
| `config.toml` | Global settings and skill or MCP switches |
| `<name>.config.toml` | A named profile |
| `agents/` | Shared specialist definitions |
| `profile-editor-roles/<name>/` | Profile-specific copies of specialist definitions and instructions |
| `profile-editor-catalogs/` | Model list snapshots for custom Ultra effort overrides |
| `.profile-editor-undo.json` | The previous contents of files affected by the last save |

Paths in the table are relative to your Codex home. The undo file can contain credentials from your settings. Its contents are Base64-encoded and **unencrypted**. The app writes it with owner-only permissions. Deleting it discards the undo point.

The app saves appearance, specialist icons and MCP group choices in local macOS preferences. The installer records the checkout path in `~/Library/Application Support/Codex Profiles/Source.txt` so **Show Source in Finder** can locate the project. If the checkout moves, reinstall from the new location. The bundled Resources folder contains a fallback copy of the source.

Editing a profile applies to future sessions. Other clients can override the settings they use. The editor can reject external role files, symlinked settings or unsupported TOML layouts to protect existing data.

## Development

`Main.swift` hosts the WebKit interface. `app.js`, `icons.js`, `skills.js`, `index.html` and `styles.css` implement the controls. `editor.py` handles file validation, review, saves and Undo. `profile_catalog.py` manages Ultra overrides. `codex_client.py`, the inventory modules, `mcp_details.py` and `library_config.py` handle Codex discovery and switches.

Run the offline tests from the checkout. The interface tests also require Node.js (tested on Node 22).

```sh
python3 -B -m unittest discover
node test_ui.cjs
```

After `./build`, test first install, missing settings, upgrades and backups in a disposable home. The last two checks require the local Codex CLI and use synthetic profiles and plugins.

```sh
python3 -B verify_install.py
python3 -B smoke.py
python3 -B smoke_inventory.py
```

To exercise the app against your own local settings without saving, run the native WebKit check. Omit `--check-skills --check-mcps` to skip the CLI inventory checks.

```sh
"Codex Profiles.app/Contents/MacOS/CodexProfiles" --check-ui --check-skills --check-mcps
```
