[Kittiwake](../README.md) / Skills, MCP servers and plugins

# Skills, MCP servers and plugins

Choose a profile in the sidebar to [change its tools](#turn-tools-on-or-off). To look up a tool’s source or files, use the [Tool catalog](#browse-the-tool-catalog). To review one profile’s settings or compare two profiles, open [Context overview](#compare-saved-profiles).

## Turn tools on or off

1. Select a saved profile or **Global defaults** in the sidebar. Check the name above the tabs.
2. Use **Skills**, **MCPs** and **Plugins** to change switches. A plugin badge identifies the provider of a bundled tool. Choose **Use global** where available to remove a profile override and follow the global setting again.
3. Choose **Review tools** from any tool tab. Check the target file and each tool’s source, previous value and new value. **Revert** drops one edit. **Discard tool edits** in the editor clears all three tabs, including changes hidden by filters.
4. Choose **Save tools** to write the changes together. Global changes go to `config.toml` and profile changes go to `<name>.config.toml`. Start a new Codex session to use your changes. Project settings may override them.

For example, in **Focus**, turn on GitHub in **MCPs**, turn off Test analysis in **Skills** and turn off Spreadsheets in **Plugins**. Each tab shows one pending edit, separate from its enabled count. **Review tools (3)** includes all three even if you narrow the search. Saving leaves unfinished agent edits open. [Undo last save](profiles.md#reload-discard-and-undo) restores all three switches together until your next save.

For a [new profile](profiles.md#create-a-profile), the switches start from saved global defaults. **Review profile** → **Install profile** saves agents and tools together in the new profile. Global switches stay unchanged.

### Use only the flight server in a travel profile

1. Choose **New profile**, enter `travel` and choose **Create draft**.
2. On the travel draft’s **MCPs** tab, choose **Only this server** above the list. Select the flight server and choose **Use only this server**.
3. Choose **Review profile** → **Install profile**, then run `codex -p travel`.

**Only this server** turns the selected server on and every other editable server off, including servers hidden by filters. It saves those choices even if they already match global defaults. Servers you add later inherit global defaults, so check the list again after installing one. The shortcut is unavailable while a managed server is enabled or a pending plugin change affects the server list.

### How switches work

[Skill switches](https://learn.chatgpt.com/docs/build-skills#enable-or-disable-local-codex-skills) leave skills installed. Personal and system skills use a file path. A unique plugin skill uses its qualified name so the setting can survive updates. Duplicate names use individual paths.

[MCP switches](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) change only the selected server’s `enabled` setting. Turning off a plugin server leaves the plugin and its other features in place. Actual connectivity and authentication depend on the session.

Before removing a directly configured server from Codex, choose **Use global** and save in each profile that overrides it. If you already removed the server and Codex can’t load a profile, restore its global definition or remove the corresponding switch-only table from the profile file. Then choose **Reload settings**.

Plugin switches change the plugin’s `enabled` setting. For example, you can leave a plugin off in **Global defaults** and turn it on in your work profile. Choosing **Use global** for that plugin removes only the plugin override. Your individual skill and server settings stay intact.

## Browse the Tool catalog

In the sidebar under **Tool catalog**, choose **Skills**, **MCPs** or **Plugins**. Search the list and select an item to see its details. The catalog is independent of the profile you’re editing. You can [organize skills and servers](#move-a-tool-to-another-group) here. Switches stay in the profile editor. It includes disabled tools when Codex or a local plugin manifest supplies their details. Follow links between a plugin and its tools to check which installation supplies them.

The catalog shows a plugin’s local icon beside the plugin, its skills and its MCP servers. Direct connections and tools without a usable icon keep their gray badges. Kittiwake never downloads icons or starts servers to find them.

Select the same profile in the sidebar to return to your tab, search and filters. Your pending edits stay open.

## Compare saved profiles

Open **Context overview** in the sidebar to see the current profile’s saved settings. If you’re creating a new profile, the overview opens on **Global defaults**. Use **Profile** to switch profiles. Select **MCP servers**, **Skills**, **Plugins** or **Specialists** to browse or search the list.

Turn on **Compare** and choose another saved profile or **Global defaults** to see the settings side by side. Select **Differences only** to narrow the list. Turn off **Compare** to return to one profile.

For tools, **Off** means the switch is disabled. **Unavailable** means the tool is missing from that profile’s list. If both switches match, clear the filter and check **Setting source** to see whether the selected profile overrides the global setting.

The overview is read-only. Choosing a profile here leaves your editing target and pending edits intact. The counts don’t measure token usage.

## Move a tool to another group

1. In the sidebar under **Tool catalog**, choose **Skills** or **MCPs**. You can also click a tool’s name in the profile editor to open its catalog entry.
2. Choose **Edit groups**. Select a skill or server, then choose a destination under **Group** in the details pane. Use **Custom** for tools you built or customized. Git is optional.
3. Check the item name and both groups, then choose **Move to** followed by the destination. To keep the current group, choose **Cancel** or press **Escape**.
4. Move any other tools, then choose **Done**. Each confirmed move takes effect immediately.

As soon as you confirm a move, the catalog list and details pane show the same group label. The details also keep the original source or plugin visible. If a tool disappears from the profile editor’s current filter, choose **All** or its destination group.

Kittiwake remembers moves on this Mac for the current Codex home. Directly configured servers with the same name share a group across profiles. Moves leave files, switches, drafts and undo history untouched. Use **Edit groups** to move a tool back.

### Git author and suggestions

When local history is available, **Git author** shows the author of the most recent commit that added the file at its current path. Kittiwake checks a personal skill’s `SKILL.md` or a directly configured MCP server’s verified local launch script, Python module or executable. It skips settings files and remote servers.

Git history takes precedence. If Kittiwake can’t find a commit, **Skill author** can still show a name from a personal skill’s `SKILL.md`, even without Git. Use one `author` field at the top level or under `metadata` in the opening YAML block.

```yaml
metadata:
  author: "Sam Rivera <sam@example.invalid>"
```

Use a plain name such as `author: Sam Rivera` for attribution alone. If you publish the skill, anyone with the file can read any email you include.

With Git installed, a [matching author email](setup.md#storage-and-privacy) can trigger **Suggested group → Move to Custom…** for a tool still in its original group. The tool moves only after you confirm.

## Find a skill

In **Tool catalog → Skills**, search by name, plugin, description or personal file path. Select a skill for its description, identifier and source. The initial group comes from the source Codex reports.

| Group | What starts here |
| --- | --- |
| Personal | Skills you installed yourself. Copy the full `SKILL.md` path or click the folder icon to reveal the file in Finder. |
| Plugins | Skills supplied by a plugin. **Included with Codex** marks plugins from `openai-bundled` and `openai-primary-runtime`. |
| Built-in | Codex system skills. |
| Other | Skills from other sources. The list shows this group when it contains items. |

The app asks the local Codex CLI for `skills/list` from your home directory. Skills available only inside a project fall outside this list. Browsing uses standard input and output and leaves skill files alone. It never runs a skill or submits a prompt.

## Find an MCP server

In **Tool catalog → MCPs**, look for servers reported by `codex mcp list --json`, including servers found only in a saved profile. New servers start in **Installed**. You can [move them to Custom](#move-a-tool-to-another-group).

Use **All sources** to filter either group by **Direct setup**, **Plugins** or **Other**. A server configured directly in your Codex settings can still belong in **Installed**. Search matches descriptions, paths and HTTP origins.

Select a server for its description, source, connection type and available locations. Known server names have short guides. Other servers get an explanation based on the plugin or connection type.

| Connection or source | Details available |
| --- | --- |
| Local process | A verified executable, launch script or Python module when identifiable. Symlinks resolve to the target file. |
| HTTP | Protocol, host and optional port. **Local HTTP** indicates a loopback address. Copying the origin omits user information, routes, query parameters, fragments and headers. |
| Plugin | The server definition if the app finds a unique match in the plugin cache. The plugin manifest and your Codex settings file may also appear. |

Use the folder icon to reveal a file in Finder or the copy icon to copy its path. Opening details does not launch any servers. The app hides raw command lines, environment values and authentication settings.

## Manage installed plugins

Open **Tool catalog → Plugins** to check a plugin’s marketplace, developer, installed version and bundled tools when available. Two marketplaces can supply plugins with the same name. Check the marketplace before saving.

To change a plugin, select a profile or **Global defaults** in the sidebar, then open its **Plugins** tab. The row summarizes how many skills and servers the plugin supplies. Turning off the plugin immediately locks their switches. If you also edited one of those tools, you can revert its change during review or keep the preference for when the plugin is enabled again.

To restore a disabled plugin, turn it on, save and wait for Kittiwake to refresh the list before editing individual switches. A skill you turned off individually stays off. If a plugin manifest is missing, its tools may be unavailable until Codex can report them. **Managed** plugins have no matching editable switch in your settings or are restricted by Codex.

Use Codex to install or uninstall plugins, then reload settings in Kittiwake. Kittiwake changes only activation settings.

## Refresh the list

Choose **Refresh** after adding, removing or relocating a tool. Review pending edits before refreshing a list.

Some switches are read-only when Codex manages the item elsewhere or its source is ambiguous. If discovery is incomplete, refresh before making changes. See [troubleshooting](setup.md#troubleshooting) if the CLI is unavailable.
