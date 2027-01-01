[Codex Profiles](../README.md) / Skills and MCP servers

# Skills and MCP servers

Use **Skills** or **MCPs** in the sidebar to find a tool and open its details. Groups organize your list on this Mac. Switches control which tools Codex enables by default.

## Move a tool to another group

1. Click the name or ⓘ beside a skill or MCP server.
2. Under **Group**, choose a different destination.
3. Check the item name and both groups, then choose **Move to** followed by the destination. To keep the current group, choose **Cancel** or press **Escape**.

Selecting the current group or using the list filters leaves the item in place. If a moved item disappears from your current filter, choose **All** or its destination group to find it.

Codex Profiles remembers confirmed moves in macOS preferences for the current Codex home. The source stays the same, so personal paths and plugin badges follow the item. Moving a tool leaves its files, switches, drafts and undo history untouched. Move a skill back to its original group to restore automatic grouping.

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

## Turn tools on or off

1. Flip one or more switches. A sidebar dot marks pages with unsaved switches. Search, filter or change pages without losing your edits.
2. Choose **Review changes** on that page and check the list. **Save changes** writes global defaults to `config.toml`. **Discard** clears this page’s edits. Other drafts stay open.
3. Restart Codex to use the new defaults. Named profiles and projects may override them. [Undo last save](profiles.md#reload-discard-and-undo) restores the previous file until your next save.

[Skill switches](https://learn.chatgpt.com/docs/build-skills#enable-or-disable-local-codex-skills) leave skills installed. Personal and system skills use a file path. A unique plugin skill uses its qualified name so the setting can survive updates. Duplicate names use individual paths.

[MCP switches](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) change only the selected server’s `enabled` setting. Turning off a plugin server leaves the plugin and its other features in place. A switch reflects the saved setting. Actual connectivity and authentication depend on the session.

## Refresh the list

Choose **Refresh** after adding, removing or relocating a tool. If this page has pending switches, the app asks before discarding them. Profile drafts remain intact.

Some switches are read-only when Codex manages the item elsewhere or its source is ambiguous. If discovery is incomplete, refresh before making changes. See [troubleshooting](setup.md#troubleshooting) if the CLI is unavailable.
