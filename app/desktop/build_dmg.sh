#!/bin/bash
set -euo pipefail

DESKTOP_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DESKTOP_DIR/build_compat_env.sh"
DMG_PATH="$SWEETY_BUILD_ROOT/dist/Sweety-macos12.7-$SWEETY_TARGET_ARCH-latest.dmg"
cd "$DESKTOP_DIR"

SWEETY_LOG_ENABLED=0 "$DESKTOP_DIR/build_app.sh"

codesign --verify --deep --strict "$SWEETY_BUILD_ROOT/dist/Sweety.app"

rm -rf "$SWEETY_BUILD_ROOT/dist/dmg-staging" "$DMG_PATH"
mkdir -p "$SWEETY_BUILD_ROOT/dist/dmg-staging"
cp -R "$SWEETY_BUILD_ROOT/dist/Sweety.app" "$SWEETY_BUILD_ROOT/dist/dmg-staging"/
ln -s /Applications "$SWEETY_BUILD_ROOT/dist/dmg-staging"/Applications

hdiutil create \
  -volname Sweety \
  -srcfolder "$SWEETY_BUILD_ROOT/dist/dmg-staging" \
  -ov \
  -format UDZO \
  "$DMG_PATH"
hdiutil verify "$DMG_PATH"

# macOS can reject explicit mountpoints on external build volumes.
# Read the actual mountpoint from hdiutil, including any name suffix.
MOUNT_DIR="$(hdiutil attach "$DMG_PATH" -nobrowse -readonly -plist | "$SWEETY_PYTHON" -c '
import plistlib, sys
entities = plistlib.loads(sys.stdin.buffer.read())["system-entities"]
print(next(item["mount-point"] for item in entities if "mount-point" in item))
')"
cleanup() {
  hdiutil detach "$MOUNT_DIR" -quiet >/dev/null 2>&1 || true
}
trap cleanup EXIT

[[ -d "$MOUNT_DIR/Sweety.app" ]]
[[ -L "$MOUNT_DIR/Applications" ]]
[[ "$(readlink "$MOUNT_DIR/Applications")" == "/Applications" ]]

hdiutil detach "$MOUNT_DIR" -quiet
trap - EXIT

shasum -a 256 "$DMG_PATH"
stat -f %z "$DMG_PATH"
