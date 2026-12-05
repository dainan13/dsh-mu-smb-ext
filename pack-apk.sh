#!/bin/sh
# Pack dsh-mu-smb-ext as an unsigned Alpine package (apk-tools 3).
#
#   sh pack-apk.sh                    # dist/dsh-mu-smb-ext-0.1.41-r0.apk
#   sh pack-apk.sh -o /tmp/out        # different output directory
#   KEEP=1 sh pack-apk.sh             # keep the staged tree in stage/
#
# The payload is defined once, in APKBUILD's package(): this script sources the
# APKBUILD and calls package(), so `abuild -r` and `sh pack-apk.sh` produce the
# same files.  Version checks run before staging: manifest.json is the only
# extension version source, and APKBUILD.pkgver must match it.
#
# The package installs a system-level extension (service.kind=system):
#
#   /usr/local/sbin/dsh-mu-smb                 management CLI
#   /usr/local/sbin/dsh-mu-smbd                unix-socket UI server
#   /usr/local/lib/dsh-mu/smbd-run.sh          smbd + nss_wrapper launcher
#   /etc/init.d/dsh-mu-smb                     smbd (445)
#   /etc/init.d/dsh-mu-smb-ui                  admin/user UI + API
#   /usr/share/dsh-mu/extensions/smb/
#       manifest.json
#       plugin/                                managed DSH client plugin
#       bundles/dsh-client-smb-<plugver>.tgz   platform import bundle
#
# post-install enables + starts both units; pre/post-deinstall stop them and
# remove the runlevel links.  samba/nss_wrapper remain apk dependencies.
set -eu

SRC=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
OUT="$SRC/dist"
KEEP="${KEEP:-0}"

say() { printf 'pack-apk: %s\n' "$*"; }
die() { printf 'pack-apk: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
	case "$1" in
		-o|--out) OUT="$2"; shift 2 ;;
		-h|--help) sed -n '2,27p' "$0"; exit 0 ;;
		*) die "unknown argument: $1" ;;
	esac
done

[ -f "$SRC/manifest.json" ] || die "missing manifest.json"
[ -f "$SRC/APKBUILD" ] || die "missing APKBUILD"
[ -f "$SRC/scripts/check-versions.sh" ] || die "missing scripts/check-versions.sh"
sh "$SRC/scripts/check-versions.sh"

command -v apk >/dev/null 2>&1 || die "apk (apk-tools >= 3) is required"
apk --help 2>&1 | grep -q mkpkg || die "this apk has no mkpkg (apk-tools < 3?)"
command -v python3 >/dev/null 2>&1 || die "python3 is required"

# ---------------------------------------------------------------- staging
if [ "$KEEP" = "1" ]; then
	work="$SRC/stage"
	rm -rf "$work"
	mkdir -p "$work"
	PKG="$work/root"
else
	work=$(mktemp -d "${TMPDIR:-/tmp}/dsh-mu-smb-apk.XXXXXX")
	trap 'rm -rf "$work"' EXIT INT TERM
	PKG="$work/root"
fi
mkdir -p "$PKG"

startdir="$SRC"
srcdir="$work/src"
pkgdir="$PKG"
export startdir pkgdir
# shellcheck disable=SC1091
. "$SRC/APKBUILD"

ver="$pkgver"
rel="r$pkgrel"
[ -n "$ver" ] || die "cannot determine the version from APKBUILD"

say "staging $pkgname-$ver-$rel"
package || die "APKBUILD package() failed"
[ -f "$PKG/usr/share/dsh-mu/extensions/smb/manifest.json" ] || die "package() did not stage manifest.json"

# ----------------------------------------------------------------- package
mkdir -p "$OUT"
TARGET="$OUT/$pkgname-$ver-$rel.apk"
say "packing $TARGET (unsigned v3)"

# apk mkpkg keeps only the LAST -I depends:; space separated, not comma separated.
set -- \
	-I "name:$pkgname" \
	-I "version:$ver-$rel" \
	-I "description:$pkgdesc" \
	-I "url:$url" \
	-I "license:$license" \
	-I "arch:$arch" \
	-I "origin:$pkgname" \
	-I "maintainer:dsh-mu maintainers <maintainers@dsh-mu.invalid>" \
	-I "depends:$depends"
for script in $install; do
	action="${script##*.}"
	case "$action" in
		pre-install|post-install|pre-upgrade|post-upgrade|pre-deinstall|post-deinstall) ;;
		*) die "unsupported install hook name: $script" ;;
	esac
	[ -f "$SRC/$script" ] || die "APKBUILD install=$script not found"
	set -- "$@" -s "$action:$SRC/$script"
done

apk mkpkg -F "$PKG" -o "$TARGET" "$@" || die "apk mkpkg failed"
[ -s "$TARGET" ] || die "apk mkpkg produced no package"

say "done: $TARGET ($(du -h "$TARGET" | awk '{print $1}'))"
say "install: apk add --allow-untrusted $TARGET"
say "verify:  dsh-mu-smb status && rc-service dsh-mu-smb status && dsh-muctl ext status smb"
if [ "$KEEP" = "1" ]; then
	say "staged tree kept at: $PKG"
fi
