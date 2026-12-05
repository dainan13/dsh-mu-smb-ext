#!/bin/sh
# Build the three release assets and (when git is available) create the tag.
#
#   sh scripts/release.sh
#   sh scripts/release.sh --release-dir /tmp/release --push
#
# Assets (the versioned and stable apk have the same bytes):
#   dsh-mu-smb-ext.apk
#   dsh-mu-smb-ext-<manifest.version>-r0.apk
#   SHA256SUMS
#
# Release notes come from CHANGELOG.md's same-version section and must contain
# product behaviour only (no machine names, IPs, or test counts).
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
RELEASE_DIR=""
PUSH=0

say() { printf 'release: %s\n' "$*"; }
die() { printf 'release: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
	case "$1" in
		--release-dir) RELEASE_DIR="$2"; shift 2 ;;
		--push) PUSH=1; shift ;;
		-h|--help) sed -n '2,18p' "$0"; exit 0 ;;
		*) die "unknown argument: $1" ;;
	esac
done

command -v python3 >/dev/null 2>&1 || die "python3 is required"

ver=$(python3 -c "import json;print(json.load(open('$ROOT/manifest.json'))['version'])")
[ -n "$ver" ] || die "manifest.json has no version"

# manifest.json is the single version source; a drifted APKBUILD is a build
# error, not something the release script silently rewrites.
sh "$ROOT/scripts/check-versions.sh"

build_out=${BUILD_OUT:-"$ROOT/dist"}
sh "$ROOT/pack-apk.sh" --out "$build_out"

versioned="$build_out/dsh-mu-smb-ext-$ver-r0.apk"
[ -f "$versioned" ] || die "missing $versioned"
release_dir=${RELEASE_DIR:-"$build_out/release/$ver"}
mkdir -p "$release_dir"
cp -f "$versioned" "$release_dir/dsh-mu-smb-ext-$ver-r0.apk"
cp -f "$versioned" "$release_dir/dsh-mu-smb-ext.apk"

# Release notes: same-version CHANGELOG section only.
{
	printf '# dsh-mu-smb-ext %s\n\n' "$ver"
	awk -v v="$ver" '
		$0 == "## " v { inside = 1; next }
		inside && /^## / { exit }
		inside { print }
	' "$ROOT/CHANGELOG.md"
} > "$release_dir/RELEASE_NOTES.md"
[ "$(wc -l < "$release_dir/RELEASE_NOTES.md")" -gt 2 ] || die "CHANGELOG has no usable $ver section"

(
	cd "$release_dir"
	sha256sum dsh-mu-smb-ext.apk "dsh-mu-smb-ext-$ver-r0.apk" > SHA256SUMS
)
say "assets in $release_dir:"
ls -l "$release_dir"
say "sha256:"
cat "$release_dir/SHA256SUMS"

tag="v$ver"
if command -v git >/dev/null 2>&1; then
	if git rev-parse --git-dir >/dev/null 2>&1; then
		if ! git rev-parse -q --verify HEAD >/dev/null 2>&1; then
			say "no commits yet; tag $tag must be created after the initial commit"
		elif git rev-parse -q --verify "refs/tags/$tag" >/dev/null 2>&1; then
			die "tag $tag already exists"
		else
			git tag -a "$tag" -m "dsh-mu-smb-ext $ver"
			say "created tag $tag"
			if [ "$PUSH" = "1" ]; then
				git push origin "$tag"
				say "pushed tag $tag"
			else
				say "push with: git push origin $tag"
			fi
		fi
	else
		say "no git work tree; tag not created"
	fi
else
	say "git is not installed; tag $tag must be created in the repository environment"
fi
