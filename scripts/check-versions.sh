#!/bin/sh
# Hard version consistency checks for dsh-mu-smb-ext.
#
#   sh scripts/check-versions.sh
#
# One extension version source: manifest.json.  APKBUILD.pkgver must match it.
# The client plugin has its own version in plugin/package.json; the bundle
# filename is built from that plugin version, never from the extension version.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)

command -v python3 >/dev/null 2>&1 || { echo "check-versions: python3 required" >&2; exit 1; }

json_get() { # json_get <file> <dotted.key>
	python3 - "$1" "$2" <<'PY'
import json, sys
path, key = sys.argv[1], sys.argv[2]
with open(path, encoding="utf-8") as handle:
    cur = json.load(handle)
for part in key.split("."):
    if part:
        cur = cur[part] if isinstance(cur, dict) else None
if cur is None:
    cur = ""
if isinstance(cur, bool):
    print("true" if cur else "false")
else:
    print(cur)
PY
}

die() { echo "check-versions: $*" >&2; exit 1; }

[ -f "$ROOT/manifest.json" ] || die "missing manifest.json"
[ -f "$ROOT/APKBUILD" ] || die "missing APKBUILD"
[ -f "$ROOT/CHANGELOG.md" ] || die "missing CHANGELOG.md"
[ -f "$ROOT/README.md" ] || die "missing README.md"
[ -f "$ROOT/.gitignore" ] || die "missing .gitignore"
[ -f "$ROOT/.github/workflows/release.yml" ] || die "missing .github/workflows/release.yml (docs/35 §4.3)"

ver=$(json_get "$ROOT/manifest.json" version)
[ -n "$ver" ] || die "manifest.json has no version"
name=$(json_get "$ROOT/manifest.json" name)
[ "$name" = "smb" ] || die "manifest.name=$name, expected smb"

pkgver=$(sed -n 's/^pkgver=//p' "$ROOT/APKBUILD" | head -1)
[ -n "$pkgver" ] || die "APKBUILD has no pkgver"
[ "$ver" = "$pkgver" ] || die "manifest.version=$ver, APKBUILD.pkgver=$pkgver 不一致；改 manifest 后忘了改 APKBUILD？"

pkgname=$(sed -n 's/^pkgname=//p' "$ROOT/APKBUILD" | head -1)
[ "$pkgname" = "dsh-mu-smb-ext" ] || die "APKBUILD.pkgname=$pkgname, expected dsh-mu-smb-ext"
pkgrel=$(sed -n 's/^pkgrel=//p' "$ROOT/APKBUILD" | head -1)
[ "$pkgrel" = "0" ] || die "APKBUILD.pkgrel=$pkgrel, expected 0"

# system-level extension contract (README documents the same values)
kind=$(json_get "$ROOT/manifest.json" service.kind)
unit=$(json_get "$ROOT/manifest.json" service.unit)
[ "$kind" = "system" ] || die "manifest.service.kind=$kind, expected system"
[ "$unit" = "dsh-mu-smb" ] || die "manifest.service.unit=$unit, expected dsh-mu-smb"
user_api=$(json_get "$ROOT/manifest.json" user_api)
[ "$user_api" = "true" ] || die "manifest.user_api must be true (user-facing /u/ API)"

plugin_dir=$(json_get "$ROOT/manifest.json" plugin.dir)
[ -n "$plugin_dir" ] || die "manifest.plugin.dir is missing"
plugin_pkg="$ROOT/$plugin_dir/package.json"
[ -f "$plugin_pkg" ] || die "manifest.plugin.dir=$plugin_dir has no package.json"

plugin_name=$(json_get "$plugin_pkg" name)
plugin_ver=$(json_get "$plugin_pkg" version)
[ -n "$plugin_name" ] || die "$plugin_dir/package.json has no name"
[ -n "$plugin_ver" ] || die "$plugin_dir/package.json has no version"
# Keep the two version lines visibly independent: extension 0.1.x, plugin 0.4.x.
case "$plugin_ver" in
	0.*) ;;
	*) die "plugin version=$plugin_ver does not look like the client plugin line (0.x)" ;;
esac

# The bundle shipped in the apk must be named from the plugin version.
bundle_base=$(printf '%s' "$plugin_name" | sed 's#^.*/##')
bundle_name="$bundle_base-$plugin_ver.tgz"

# APKBUILD install= hooks must exist; otherwise abuild silently installs an apk
# whose service enable/disable scripts are missing.
install_line=$(sed -n 's/^install="\(.*\)"$/\1/p' "$ROOT/APKBUILD" | head -1)
for script in $install_line; do
	[ -f "$ROOT/$script" ] || die "APKBUILD install=$script not found"
done

awk -v v="$ver" '
	$0 == "## " v { found = 1 }
	END { exit found ? 0 : 1 }
' "$ROOT/CHANGELOG.md" || die "CHANGELOG.md has no '## $ver' section"

echo "check-versions: extension=$ver APKBUILD=$pkgver plugin=$plugin_name@$plugin_ver bundle=$bundle_name"
