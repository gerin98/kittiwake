[Kittiwake](../README.md) / Skills, MCP servers and plugins

# Skills, MCP servers and plugins

Use **Plugins** to switch an entire integration on or off. Use **Skills** and **MCPs** to control individual tools. All three pages let you [choose tools for a profile or change global defaults](#turn-tools-on-or-off).

## Compare saved profiles

Open **Context overview** in the sidebar. Choose a **Profile**, then use **Compare with** to select another saved profile or **Global defaults**. Click **MCP servers**, **Skills**, **Plugins** or **Specialists** to see the details side by side.

Choose **Differences only** to narrow the list. For tools, **Off** means the switch is disabled. **Unavailable** means the tool is missing from that profile’s list. If both switches match, clear the filter and check **Setting source** to see whether the selected profile overrides the global setting.

The overview is read-only. It shows saved settings and leaves pending edits intact. The counts don’t measure token usage.

## Move a tool to another group

1. Click the name or ⓘ beside a skill or MCP server.
2. Under **Group**, choose a different destination.
3. Check the item name and both groups, then choose **Move to** followed by the destination. To keep the current group, choose **Cancel** or press **Escape**.

Selecting the current group or using the list filters leaves the item in place. If a moved item disappears from your current filter, choose **All** or its destination group to find it.

Kittiwake remembers confirmed moves in macOS preferences for the current Codex home. The source stays the same, so personal paths and plugin badges follow the item. Moving a tool leaves its files, switches, drafts and undo history untouched. Move a skill back to its original group to restore automatic grouping.

## Find a skill

Search by name, plugin, description or personal file path. Click a skill for its full description. The initial group comes from the source Codex reports.

| Group | What starts here |
| --- | --- |
| Personal | Skills you installed yourself. Copy the full `SKILL.md` path or click the folder icon to reveal the file in Finder. |
| Plugins | Skills supplied by a plugin. **Included with Codex** marks plugins from `openai-bundled` and `openai-primary-runtime`. |
| Built-in | Codex system skills. |
| Other | Skills from other sources. The list shows this group when it contains items. |

The app asks the local Codex CLI for `skills/list` from your home directory. Skills available only inside a project fall outside this list. Browsing uses standard input and output and leaves skill files alone. It never runs a skill or submits a prompt.

## Find an MCP server

The app lists servers reported by `codex mcp list --json`. New servers start in **Installed**. Move servers you built or customized to **Custom**. The app remembers the group by server name and source across refreshes and updates.

Use **All sources** to filter either group by **Direct setup**, **Plugins** or **Other**. A server configured directly in your Codex settings can still belong in **Installed**. Search matches descriptions, paths and HTTP origins.

Click a server for its description, connection type, saved status and available locations. Known server names have short guides. Other servers get an explanation based on the plugin or connection type.

| Connection or source | Details available |
| --- | --- |
| Local process | A verified executable, launch script or Python module when identifiable. Symlinks resolve to the target file. |
| HTTP | Protocol, host and optional port. **Local HTTP** indicates a loopback address. Copying the origin omits user information, routes, query parameters, fragments and headers. |
| Plugin | The server definition if the app finds a unique match in the plugin cache. The plugin manifest and your Codex settings file may also appear. |

Use the folder icon to reveal a file in Finder or the copy icon to copy its path. Opening details does not launch any servers. The app hides raw command lines, environment values and authentication settings.

## Manage installed plugins

Open **Plugins** and choose a **Profile** or **Global defaults**. Browse installed plugins by marketplace or see those included with Codex. Choose **Enabled** or **Disabled** to filter by the saved state.

The storefront icon identifies the marketplace a plugin comes from. On **Skills** and **MCPs**, the plug icon identifies the plugin that provides a tool.

Search by plugin name, marketplace, developer, version, description, skill or MCP server. Click a plugin to see its source and the tools it provides when Codex has a local manifest. Two marketplaces can supply plugins with the same name. Check the marketplace in the review before saving.

Turning off a plugin in a named profile makes its skills and MCP servers unavailable there. When Codex provides a local manifest, the tools stay visible with locked switches labeled **Disabled by plugin**. Turning the plugin back on restores each tool’s saved setting. A skill you turned off individually stays off.

After a plugin save or undo, Kittiwake refreshes the affected lists when you open them. If a pending tool is unavailable, restore its plugin or discard that page’s draft before saving it. **Managed** plugins have no matching editable switch in your settings or are restricted by Codex.

Use Codex to install or uninstall plugins, then reload settings in Kittiwake. Kittiwake changes only activation settings.

## Turn tools on or off

1. Open **Skills**, **MCPs** or **Plugins**. **Profile** starts with the profile you selected in the sidebar. Choose a named profile or **Global defaults**. All three pages share this selection.
2. Flip the switches you want to change. **Inherited** means the switch follows global defaults. Where available, choose **Use global** to remove a profile override.
3. For a saved profile or global defaults, choose **Review changes** on each page. Check the profile and file before choosing **Save changes**. Global changes go to `config.toml` and profile changes go to `<name>.config.toml`. For a new draft, **Review profile** → **Install profile** saves all three lists with the rest of the profile.
4. Start a new Codex session to use your changes. Project settings may override them.

A dot marks pending edits in the sidebar and the **Profile** menu. Switching profiles keeps each list’s edits separate. **Discard** clears pending switches on the current list for the selected profile. [Undo last save](profiles.md#reload-discard-and-undo) reverses the most recent save across all pages and profiles.

### Use only the flight server in a travel profile

1. Choose **New profile**, enter `travel` and choose **Create draft**.
2. Open **MCPs** and check that **Profile** shows your travel draft. Find your flight server and choose **Only this server**.
3. Choose **Review profile** → **Install profile**, then run `codex -p travel`.

**Only this server** turns the selected server on and every other editable server off, including servers hidden by filters. It saves those choices even if they already match global defaults. Servers you add later inherit global defaults, so check the list again after installing one. The shortcut is unavailable while a managed server is enabled or a pending plugin change affects the server list.

### How switches work

[Skill switches](https://learn.chatgpt.com/docs/build-skills#enable-or-disable-local-codex-skills) leave skills installed. Personal and system skills use a file path. A unique plugin skill uses its qualified name so the setting can survive updates. Duplicate names use individual paths.

[MCP switches](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) change only the selected server’s `enabled` setting. Turning off a plugin server leaves the plugin and its other features in place. Actual connectivity and authentication depend on the session.

Before removing a directly configured server from Codex, choose **Use global** and save in each profile that overrides it. If you already removed the server and Codex can’t load a profile, restore its global definition or remove the corresponding switch-only table from the profile file. Then choose **Reload settings**.

Plugin switches change the plugin’s `enabled` setting. For example, you can leave a plugin off in **Global defaults** and turn it on in your work profile. Choosing **Use global** for that plugin removes only the plugin override. Your individual skill and server settings stay intact.

## Refresh the list

Choose **Refresh** after adding, removing or relocating a tool. If the selected profile has pending switches on this page, the app asks before discarding them. Other drafts stay intact.

Some switches are read-only when Codex manages the item elsewhere or its source is ambiguous. If discovery is incomplete, refresh before making changes. See [troubleshooting](setup.md#troubleshooting) if the CLI is unavailable.
