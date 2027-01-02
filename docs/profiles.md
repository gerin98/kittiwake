[Kittiwake](../README.md) / Profiles

# Profiles and specialists

A named profile lets you choose models, reasoning modes, specialists, skills, MCP servers and plugins while keeping your global defaults intact. Select the profile in the sidebar to see its settings and copy its launch command.

[Create a profile](#create-a-profile) · [Save changes and switch profiles](#change-an-existing-profile) · [Edit profile details](#edit-profile-details) · [Delete a profile](#delete-a-profile) · [Modes](#modes-and-appearance) · [Specialists](#subagents-and-specialists) · [Undo](#reload-discard-and-undo)

## Create a profile

1. Start with **Global defaults** or an existing profile. Choose **New profile**, enter a unique name such as `focus` and choose **Create draft**.
2. On **Agents**, choose the lead model, mode and reasoning effort. Set the defaults for subagents and the maximum number that can run at once. Adjust individual specialists as needed.
3. Use the **Skills**, **MCPs** and **Plugins** tabs under the draft’s name to adjust its switches.
4. Choose **Review profile**. Check the settings, tool choices and affected files, then choose **Install profile** to save agents and tools together.
5. Use the copy button beside the launch command or start the example profile in Terminal.

```sh
codex -p focus
```

New profiles copy the model and agent choices shown in the editor, including private specialist definitions. [Tool switches](skills-and-mcps.md#turn-tools-on-or-off) start from saved global defaults, even when you copy another profile. See [how to set up a travel profile with just the flight server](skills-and-mcps.md#use-only-the-flight-server-in-a-travel-profile).

If the CLI warns that `--profile` requires embedded mode, the profile still loads. To explicitly run without the shared background server, use `codex --no-daemon -p focus`. See the [Codex CLI reference](https://learn.chatgpt.com/docs/developer-commands?surface=cli).

## Change an existing profile

Select a saved profile or **Global defaults** in the sidebar. The name above the tabs tells you which settings you’re editing. A dot beside the name in the sidebar marks unsaved changes. Each tab shows its own pending count.

- On **Agents**, choose **Review agents** to check changes to the lead, subagent defaults and specialists. **Discard agent edits** resets just these settings.
- On **Skills**, **MCPs** or **Plugins**, choose [**Review tools**](skills-and-mcps.md#turn-tools-on-or-off) to check all three tabs together. **Discard tool edits** resets switches across all three tabs.

Save either group first. The other stays open. Each save replaces the previous [undo point](#reload-discard-and-undo). Start a new Codex session to use the saved changes.

You can browse **Context overview** and the **Tool catalog** at any time. Select the same profile again to resume editing. To switch to another profile or **Global defaults**, choose **Stay**, **Discard and switch** or **Review and save** when prompted. If both groups have edits, resolve each separately. Canceling a review or encountering a save error leaves you on the original profile with any unresolved edits. When you switch, the same tab stays open.

Choose **Use as default** on a saved profile to apply its model choices without a CLI flag. Review the changes to the global model, subagent defaults and shared specialists. Other profiles can inherit these changes. Private specialists and tool overrides stay with their profile.

## Edit profile details

Select a named profile and click the pencil in its header to open **Edit profile**.

- **Profile name** keeps its saved capitalization. Kittiwake displays and copies the name in lowercase in the launch command, so `Engineering` becomes `codex -p engineering`. Flags and paths keep their original capitalization. On a case-sensitive volume, use the exact saved name in Terminal.
- In **Launch flags**, enter any extra options. For a profile named `travel`, type `--cd ~/trips` and the **Launch command** preview updates to `codex -p travel --cd ~/trips`. Choose **Clear flags** to return to `codex -p travel`. Kittiwake copies the full command without running it. Keep secrets out of the flags.
- **Sidebar icon** lets you pick an icon and color. Choose **Reset** to follow the profile name and mode automatically, then **Use icon**.

Choose **Save changes** to store the flags and icon on this Mac. For a new profile, choose **Update draft**. Kittiwake saves the details when you choose **Install profile**.

If you changed a saved profile’s name, choose **Review rename**, check the file list and choose **Rename profile**. Kittiwake moves the profile configuration, registered private specialists and any managed model catalog. Pending edits stay open. [Undo last save](#reload-discard-and-undo) restores the old name and files before your next save.

## Delete a profile

Select a saved profile in the sidebar and click the trash button in its header. Review the file list, then choose **Delete profile**. **Cancel** keeps your draft. Confirming discards unsaved edits to that profile and returns you to **Global defaults**.

Kittiwake removes the profile configuration, its registered private specialists and its managed model catalog. Shared specialists and external files stay in place. If another profile uses a file marked for deletion, Kittiwake stops before changing anything.

Choose **Undo last save** before your next save to restore the saved profile and its files. For a new, unsaved profile, choose **Discard draft** instead. Global defaults cannot be deleted.

## Modes and appearance

| Mode | How reasoning works |
| --- | --- |
| Standard | Choose an effort supported by the lead model. |
| Ultra | Encourages parallel delegation. **Auto** uses the model’s default Ultra effort. **Inherit** uses a matching global override. You can also choose a specific effort. |
| Persistent | Codex manages effort while working toward the goal and checking progress. |

Unavailable modes are dimmed. Open **Kittiwake → Settings…** or press **⌘,** to see your model count, default Ultra efforts and Persistent support.

**Match macOS**, **Light** and **Dark** apply immediately. The app remembers your appearance separately from Codex settings. Select the same profile or press **Escape** to return to your draft.

### Refresh an Ultra model list

Choosing a specific Ultra effort saves a copy of the model list in `profile-editor-catalogs/` and references it from the profile. A global override can affect profiles that inherit it. The original Codex cache stays intact.

When models change, refresh the model picker in Codex, then choose **Reload settings** and **Review refresh** on the affected profile. If a global copy prevents the model list from refreshing, switch its Ultra effort to **Auto** first. To remove a custom copy, select **Auto** or **Inherit**, or switch modes, then review and save.

## Subagents and specialists

A **subagent** works on a focused part of a task in its own thread. The lead checks the results and combines them. The concurrent limit counts helpers in addition to the lead. Each helper uses extra tokens. Request delegation in your prompt or set a rule in `AGENTS.md` or a skill.

A **specialist** is a reusable role for a subagent. Its description tells Codex when to choose it. Its instructions describe the work and expected result. An explicit model or effort overrides the corresponding subagent default. Choose **Use default** to inherit it. See [OpenAI’s subagent guide](https://learn.chatgpt.com/docs/agent-configuration/subagents?surface=cli).

Kittiwake loads existing specialists automatically. **Global defaults** shares roles across profiles. A private role or override applies only to its named profile. If you edit role files outside Kittiwake, choose **Reload settings** to see the changes. Start a new Codex session to use saved edits.

Click ⓘ beside **Subagent defaults** or **Specialists** for examples based on your current limit and roles. Click an individual role to see its purpose and configuration. **Copy prompt** gives you a request to adapt in Codex. **Done** or **Escape** returns to your draft unchanged.

### Automatic delegation

On the first successful launch for each Codex home, Kittiwake adds a short rule to the global `AGENTS.md`. It preserves existing text and skips the addition if it finds a marked Kittiwake section or signs of your own rules, such as references to delegation, specialists or subagents.

Setup also skips linked or unwritable files, a nonempty `AGENTS.override.md` and homes where changing `AGENTS.md` would invalidate the last undo copy.

The rule asks Codex to follow explicit delegation rules first, use a matching specialist from the current session when helpful and keep subagents from delegating further. Adding, editing or removing a specialist leaves `AGENTS.md` unchanged.

If an earlier version generated a list of shared specialists, choose **Review AGENTS.md update** in **Global defaults → Agents** to review and replace that list with the short rule.

To opt out, remove the generated block from `AGENTS.md`, including the `<!-- Kittiwake:delegation:start -->` and `<!-- Kittiwake:delegation:end -->` markers. Kittiwake remembers setup for that Codex home in macOS preferences, so it won’t add the block again on this Mac. Your own rules and Ultra’s proactive delegation still apply.

### Create a specialist

1. Choose **Global defaults** for a shared role or a named profile for a private one. Open **Agents**.
2. Choose **New specialist**. To start from an existing role, click its ⓘ, expand **Configuration** to inspect its file and instructions, then choose **Use as template**.
3. Enter a unique name, description and instructions. Set a model or reasoning effort if the role needs a fixed choice.
4. Choose **Add to draft**. Click a row marked **New** to edit or discard it. Choose **Review agents** or **Review profile**, check the destination and confirm.
5. Ask for the role by name in a new session. If you named it `release_auditor`, try the following request.

> Use release_auditor to check the release notes against this diff. List anything missing before we ship.

Shared roles live in `agents/<name>.toml` in your Codex home. Private copies live in `profile-editor-roles/<profile>/` and are registered in `<profile>.config.toml`. Templates retain supported feature and skill restrictions. The app stops if it cannot safely copy extra settings.

### Choose an icon and color

For a new role, choose **Icon & color** beside its name. Search 48 icons by name or purpose, pick one of 12 colors, then choose **Use icon**. The selection appears in the draft and review. It saves when the role is installed.

For a saved role, open its details and choose **Change icon** → **Save icon**. Use **Reset** to select the default appearance. **Cancel** or **Escape** keeps your previous choice.

Colors adapt to the theme. Profiles that share a definition file share its icon. Private copies can have their own icons. Changing a saved icon leaves Codex settings, prompts and the undo point unchanged.

### Remove a specialist

| Control | Effect after confirmation |
| --- | --- |
| Trash in Global defaults | Removes the shared role from every profile that inherits it. Private copies stay intact. |
| Trash in a named profile | Removes a role private to that profile. |
| Curved arrow | Removes a local override and restores the global definition. |
| Link | Opens a shortcut to the global settings for an inherited role. Codex cannot hide a single inherited role in one profile. |

**Restore** cancels a pending removal. To proceed, choose **Review agents**, check the affected profiles and files, then choose **Confirm removal**. You can discard a new, unsaved role directly. Check your own rules for references to the removed role.

## Reload, discard and undo

- For a new profile, **Discard draft** drops the whole draft. For saved settings, discard agent and tool edits separately.
- **Reload settings** rereads profiles, specialist files and the model cache. It asks before discarding pending edits and refreshes each tool list when you open it. The undo point stays intact.
- **Undo last save** asks before restoring every file affected by the latest save. It can restore a batch of tool switches even from another profile, remove a new profile or bring back a deleted specialist. Undo stops if an affected file changed after the save.

There’s one [undo point](setup.md#storage-and-privacy) across profiles, specialists, skills, MCP servers and plugins. It survives a restart. The next save replaces it, and using Undo clears it. To discard the copy without restoring old settings, choose **Kittiwake → Settings → Delete undo copy** and confirm.
