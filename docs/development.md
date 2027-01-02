[Kittiwake](../README.md) / Development

# Development

## Project layout

| Directory | What you’ll find |
| --- | --- |
| [`macos/`](../macos/) | The native window, WebKit bridge, macOS preferences, app metadata and icon generator |
| [`web/`](../web/) | The profile editor, specialist icons, [tool switches](../web/skills.js), [tool catalog and local groups](../web/catalog.js) and styles |
| [`backend/`](../backend/) | Profile validation, saves, Undo, [model catalogs](../backend/profile_catalog.py), [Codex CLI access](../backend/codex_client.py) and [tool switches](../backend/library_config.py) including [installed plugins](../backend/plugin_inventory.py) |
| [`tests/`](../tests/) | Offline Python and JavaScript tests, plus [integration checks](../tests/integration/) for the CLI and installer |
| [`docs/`](./) | Setup, feature guides and screenshots |

## Trace a profile save

1. [`web/app.js`](../web/app.js) keeps one editing target for all four profile tabs. For a first install, the profile request includes `profile.tools`. Subsequent agent and tool saves have separate reviews. [`web/skills.js`](../web/skills.js) tracks tool changes by kind and stable key, including rows hidden by filters.
2. [`macos/Main.swift`](../macos/Main.swift) receives WebKit messages and runs the Python backend. Keep inventory replies associated with the requesting view, kind and scope. A delayed catalog or profile response must never replace another profile’s switches.
3. For an existing profile, [`backend/editor.py`](../backend/editor.py) accepts a tool request with a revision, an explicit `scope` and a `tools` map. An empty scope selects `config.toml`. A profile name selects `<name>.config.toml`.
4. [`backend/library_config.py`](../backend/library_config.py) validates all edited kinds against saved settings before applying child switches and then plugin changes to one in-memory file. Each entry pairs a key with an `enabled` value. Use `true` or `false` for an explicit setting and `null` to remove an override. Preview and save share the planner. Save rechecks the revision and inventory, then records one undo point for the whole batch.

## Find the source

Choose **Kittiwake → Show Source in Finder** to open the checkout recorded by the [installer](../install). Reinstall from the new directory if you move the checkout. The app’s Resources folder contains a fallback copy of the source.

Run [`./build`](../build) from the checkout. When you add a source file, include it in the build script’s explicit file list so the bundled copy stays complete. See [setup](setup.md#before-you-start) for requirements and [storage and privacy](setup.md#storage-and-privacy) before sharing logs, screenshots or changes.

The sidebar and app icon share [one SVG](../web/kittiwake.svg). The [icon generator](../macos/icon.swift) renders the macOS sizes at build time.

## Pull request approval

Open a PR against `main`. The repository owner, @gerin98, reviews changes across the entire repository, including workflow and ownership files. Get fresh approval after pushing more changes. For an owner-authored PR, the owner can use GitHub’s PR-only bypass. Direct pushes to `main` are blocked under the owner approval ruleset.

## Continuous integration and version tags

[CI](https://github.com/gerin98/kittiwake/actions/workflows/ci.yml) runs when you open or reopen a pull request, push new commits to an open pull request, or push to `main`. To test a feature branch before opening a pull request, choose **Run workflow** and select the branch.

Tests run on an Apple silicon Mac with Python 3.12, Node 22 and a checksum-verified Codex CLI. They use temporary settings and a temporary Sparkle signing key. No Codex account or API key is needed.

Only pushes to `main` in `gerin98/kittiwake` start a release. All other runs, including those in forks, use read-only repository permissions and skip packaging and release signing.

CI adds the number of first-parent commits since the `v1.9.5` baseline (build 21) to both the patch and build numbers. Each merge commit or squash adds one. Rebasing several commits or skipping a superseded run can leave gaps. Retrying the same commit produces the same version. The app and its Codex client both use [Info.plist](../macos/Info.plist).

After the tests pass, the Mac packages the tested app in a DMG, mounts it read-only, checks the signature and contents, and runs the WebKit check from the disk image. The app is ad hoc signed and has no Apple notarization.

A separate Mac job verifies the DMG against the first job’s SHA-256 and signs the DMG and Sparkle feed. It checks that `main` still points to the original push and compares the proposed files with the tested Git tree. It publishes the version commit through an annotated tag, leaving `main` at the reviewed commit. It then uploads the DMG, checksum and signed `appcast.xml` to a draft [GitHub Release](https://github.com/gerin98/kittiwake/releases). It verifies all three uploaded digests before publishing. A newer push supersedes an older run and can leave an unpublished tag or draft. Existing tags and published assets are never replaced.

If the upload fails, choose **Re-run failed jobs** within seven days to reuse the original artifact. The job can resume its own matching draft while the tested commit is still at the tip of `main`. It stops if the draft has conflicting assets. If GitHub left an [empty upload placeholder](https://docs.github.com/en/rest/releases/assets#upload-a-release-asset) in the `starter` state, remove only that zero-byte placeholder from the matching draft before retrying.

Review changes to the workflow, build and signing scripts before merging. GitHub Actions needs permission to create release tags. No branch protection exception or personal access token is needed. The version fields on `main` stay at the baseline. Use the release tag to build a specific published version from source.

After a successful run, use `git fetch --tags` to retrieve the versioned source.

## Update signing

The [build](../build) and release job use the same [pinned Sparkle distribution](../macos/sparkle.zsh). The archive is cached in `.build` and checked against its SHA-256 on each use. The app bundles Sparkle’s license. Only the public update key goes in `macos/Info.plist`. The [signed feed](https://sparkle-project.org/documentation/publishing/) is bound to Kittiwake’s bundle identifier and uses the integer build number to order releases. The feed links to the versioned DMG. The latest feed URL works when the release assets are publicly readable.

The release job needs the repository Actions secret `SPARKLE_PRIVATE_KEY`. Only the signing step receives it. A missing key or a signature that doesn’t match the app’s public key stops the job before tagging. No signing secret is needed to build or run the tests. Fork maintainers should change the feed and release URLs, bundle identifier and signing key before distributing a separate app.

**Changing Macs** leaves the GitHub secret in place. Keep a separate encrypted backup of the Keychain signing key. Use [Sparkle’s export and import tools](https://sparkle-project.org/documentation/#3-seal-your-update-with-an-ed25519-signature) with `--account local.kittiwake.editor` and a secure location outside the checkout. You can run the tool with `/bin/zsh macos/sparkle.zsh generate_keys --help`. Never commit or log an export. Losing all copies of the key requires a manual reinstall to trust a replacement key for this ad hoc signed app.

## Run the tests

Run these commands from the repository root with Python 3.11+ and Node 22. Use a disposable Codex home for any manual write tests.

```sh
python3 -B -m unittest discover
node tests/test_ui.cjs
```

From a Git checkout, run `python3 -B .github/scripts/test_version.py` to test version bumps and tags against a temporary local repository. Run `python3 -B .github/scripts/test_release.py` to test publication offline. On Apple silicon, run `/bin/zsh .github/scripts/package-dmg.zsh .build/release` after building to create and check a DMG. Choose a new output directory each time. The CI scripts are excluded from the bundled source copy.

After building, test the first installation, missing settings, upgrades and backups in a disposable home.

```sh
./build
python3 -B .github/scripts/test_appcast.py
python3 -B -m tests.integration.verify_install
```

The next two checks use the local Codex CLI with synthetic profiles and plugins in temporary directories. The second also exercises the profile tool tabs and catalog in the built app. WebKit confirms group moves and refreshes the catalog using in-memory preferences. Omit `--check-ui` to run just the CLI checks.

```sh
python3 -B -m tests.integration.smoke_profiles
python3 -B -m tests.integration.smoke_inventory --check-ui
```

Use the native WebKit check to exercise the built app with your own settings without saving. Omit `--check-skills --check-mcps --check-plugins` to skip the CLI inventory checks.

```sh
"Kittiwake.app/Contents/MacOS/Kittiwake" --check-ui --check-skills --check-mcps --check-plugins
```
