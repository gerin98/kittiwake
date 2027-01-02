# Security and privacy

## Report a security issue privately

If a problem could expose private data or change files without confirmation, **keep the details out of public issues, pull requests, and discussions**.

Open the repository’s **Security** tab and choose **Report a vulnerability** if available. If the button is missing, open an issue titled “Request for a private security contact” with no details about the problem. Wait for a private channel before sharing a report.

In the private report, include the app and macOS versions, what you expected, what happened, and steps to reproduce it with made-up settings. Describe the affected data without including anyone’s actual data.

## Share a bug report safely

For ordinary bugs, start with the steps and the app version. Use a sample profile and fictional server names. Keep the following out of attachments, screenshots, and pasted text.

- Codex settings, `auth.json`, `.profile-editor-undo.json`, and model caches
- API keys, tokens, authorization headers, environment variables, and private server addresses
- Specialist instructions, personal paths, account details, and raw CLI or diagnostic output

If you accidentally publish a credential, revoke or rotate it with its provider promptly. Remove the exposed material from the report. Deleting the post alone does not invalidate a credential.

## What the app can access

**Check for Updates…** contacts GitHub for release information. Background checks are opt-in. [Sparkle](https://sparkle-project.org/) verifies signatures for the update feed and DMG using Kittiwake’s embedded public key. A private repository requires a manual download in your browser. The updater doesn’t read GitHub credentials or send Codex settings. Keep update signing keys and any exports out of bug reports.

Kittiwake runs with your macOS account’s file permissions. It reads local profiles, specialists, global `AGENTS.md` instructions and model catalogs, and uses the installed Codex CLI to discover skills, MCP servers and installed plugins. The editor can display specialist instructions, skill and plugin descriptions, paths, and server origins. Review these before sharing your screen.

On the first successful launch for each Codex home, Kittiwake can create or append to the global `AGENTS.md` without a confirmation prompt. It skips this step if it detects existing delegation instructions or a marked Kittiwake section. The [delegation rule](docs/profiles.md#automatic-delegation) applies to all profiles and can increase token use. Setup leaves the current undo copy intact.

Saving keeps one unencrypted undo copy in your Codex home. It can contain credentials from a previous version of a settings file. Choose **Kittiwake → Settings → Delete undo copy** to remove it without restoring the old settings. See [storage and privacy](docs/setup.md#storage-and-privacy) for file locations and what remains after uninstalling.
