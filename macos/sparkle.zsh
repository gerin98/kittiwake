#!/bin/zsh
# Use the same verified distribution for the embedded framework and signing tools.
set -euo pipefail
cd "${0:A:h:h}"
version=2.11.2
digest=5bf1bedbee125ed4de7fa2499969976ba5bd8e2a5bd0c2e3a6ad8757178ac528
archive=".build/Sparkle-$version.tar.xz"
mkdir -p .build
work=$(mktemp -d "$PWD/.build/sparkle.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
if [[ ! -f "$archive" ]]; then
  curl -fsSL --proto '=https' --proto-redir '=https' --retry 3 \
    "https://github.com/sparkle-project/Sparkle/releases/download/$version/Sparkle-$version.tar.xz" \
    -o "$work/archive"
  echo "$digest  $work/archive" | shasum -a 256 -c - >/dev/null
  mv "$work/archive" "$archive"
fi
echo "$digest  $archive" | shasum -a 256 -c - >/dev/null
tar -xf "$archive" -C "$work" Sparkle.framework LICENSE bin/sign_update bin/generate_keys
case "${1:-}" in
  embed)
    mkdir -p "$2/Contents/Frameworks"
    ditto "$work/Sparkle.framework" "$2/Contents/Frameworks/Sparkle.framework"
    cp "$work/LICENSE" "$2/Contents/Resources/Sparkle-LICENSE.txt"
    ;;
  sign_update|generate_keys)
    tool="$1"
    shift
    "$work/bin/$tool" "$@"
    ;;
  *) echo "Usage: zsh macos/sparkle.zsh embed APP | sign_update ... | generate_keys ..." >&2; exit 2 ;;
esac
