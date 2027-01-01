#!/bin/zsh
# Package the already-tested bundle, then exercise the copy on the mounted image.
set -euo pipefail
out=${1:?Expected an output directory}
cmp macos/Info.plist Kittiwake.app/Contents/Info.plist
version=$(plutil -extract CFBundleShortVersionString raw macos/Info.plist)
[[ "$version" =~ '^[0-9]+\.[0-9]+\.[0-9]+$' ]]
name="Kittiwake-$version-arm64.dmg"
mkdir "$out"
stage=$(mktemp -d "${TMPDIR:-/tmp}/kittiwake-dmg.XXXXXXXX")
mounted=0
cleanup() {
  if (( mounted )); then
    hdiutil detach -quiet "$stage/mount" || return 1
  fi
  rm -rf -- "$stage"
}
trap cleanup EXIT

mkdir "$stage/disk" "$stage/mount"
ditto --norsrc --noextattr --noacl Kittiwake.app "$stage/disk/Kittiwake.app"
ln -s /Applications "$stage/disk/Applications"
cp LICENSE "$stage/disk/LICENSE"
hdiutil create -quiet -volname Kittiwake -srcfolder "$stage/disk" -format UDZO \
  -fs HFS+ -nospotlight "$out/$name"
hdiutil verify -quiet "$out/$name"
hdiutil attach -quiet "$out/$name" -nobrowse -readonly -mountpoint "$stage/mount"
mounted=1
app="$stage/mount/Kittiwake.app"
cmp LICENSE "$stage/mount/LICENSE"
cmp LICENSE "$app/Contents/Resources/LICENSE"
[[ "$(readlink "$stage/mount/Applications")" == /Applications ]]
[[ "$(lipo -archs "$app/Contents/MacOS/Kittiwake")" == arm64 ]]
codesign --verify --deep --strict "$app"
diff --no-dereference -qr Kittiwake.app "$app"
mkdir "$stage/sample"
printf '%s\n' '{"models":[{"slug":"example","visibility":"list","supported_reasoning_levels":[{"effort":"medium"}]}]}' > "$stage/sample/models_cache.json"
CODEX_HOME="$stage/sample" "$app/Contents/MacOS/Kittiwake" --check-ui

cd "$out"
shasum -a 256 "$name" > "$name.sha256"
shasum -a 256 -c "$name.sha256"
