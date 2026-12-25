# APKBUILD for dsh-mu-smb-ext (system-level extension, service.kind=system).
#
# This packages the prebuilt extension tree in this repository:
#
#   bin/              management CLI, unix-socket UI server and shared path/mount helpers
#   etc/              OpenRC units and the smbd launcher
#   manifest.json     platform contract (the only extension version source)
#   plugin/           managed DSH client plugin
#
# On an Alpine build host:
#
#   abuild -r
#
# The quick path is `sh pack-apk.sh`; it stages exactly this package() payload
# and produces the same unsigned v3 apk.  samba/nss_wrapper stay system
# dependencies: this extension runs smbd outside a jail.

pkgname=dsh-mu-smb-ext
pkgver=0.1.43
pkgrel=0
pkgdesc="dsh-mu SMB extension: system-level samba shares with nss_wrapper accounts and a managed DSH plugin"
url="https://github.com/dsh-mu/dsh-mu-smb-ext"
arch="noarch"
license="MIT"
depends="samba samba-server samba-common-tools nss_wrapper python3"
makedepends=""
install="dsh-mu-smb-ext.post-install dsh-mu-smb-ext.pre-deinstall dsh-mu-smb-ext.post-deinstall"
subpackages=""
source=""
builddir="$srcdir/$pkgname-$pkgver"

# manifest.json is the only extension version source.  Fail the build instead
# of producing an apk whose filename and manifest disagree.
check_manifest_version() {
	_mf="$startdir/manifest.json"
	if [ ! -f "$_mf" ]; then
		echo "APKBUILD: missing manifest.json in $startdir" >&2
		return 1
	fi
	_mv=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$_mf" | head -1)
	if [ "$pkgver" != "$_mv" ]; then
		echo "APKBUILD pkgver=$pkgver, manifest.version=$_mv; 改 manifest 后忘了改 APKBUILD？" >&2
		return 1
	fi
}

build() {
	check_manifest_version
}

package() {
	check_manifest_version || return 1

	local ext="$pkgdir/usr/share/dsh-mu/extensions/smb"

	install -Dm755 "$startdir/bin/dsh-mu-smb" "$pkgdir/usr/local/sbin/dsh-mu-smb"
	install -Dm755 "$startdir/bin/dsh-mu-smbd" "$pkgdir/usr/local/sbin/dsh-mu-smbd"
	install -Dm644 "$startdir/bin/smb_common.py" "$pkgdir/usr/local/lib/dsh-mu/smb_common.py"
	install -Dm755 "$startdir/etc/smbd-run.sh" "$pkgdir/usr/local/lib/dsh-mu/smbd-run.sh"
	install -Dm755 "$startdir/etc/dsh-mu-smb.initd" "$pkgdir/etc/init.d/dsh-mu-smb"
	install -Dm755 "$startdir/etc/dsh-mu-smb-ui.initd" "$pkgdir/etc/init.d/dsh-mu-smb-ui"
	install -Dm644 "$startdir/manifest.json" "$ext/manifest.json"

	[ -d "$startdir/plugin" ] || { echo "APKBUILD: missing plugin/" >&2; return 1; }
	mkdir -p "$ext/plugin"
	cp -a "$startdir/plugin/." "$ext/plugin/"
	# Never let local build leftovers leak into the package.
	rm -rf "$ext/plugin/node_modules" "$ext/plugin/__pycache__"
	find "$ext/plugin" -name '*.tgz' -exec rm -f {} \; 2>/dev/null || true
	find "$ext/plugin" -name '*.pyc' -exec rm -f {} \; 2>/dev/null || true

	# The platform imports bundles/*.tgz; the tarball root must be package/.
	# The filename follows the *plugin* version, not the extension version.
	_plugver=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$startdir/plugin/package.json" | head -1)
	[ -n "$_plugver" ] || { echo "APKBUILD: plugin/package.json has no version" >&2; return 1; }
	_btmp=$(mktemp -d) || return 1
	mkdir -p "$_btmp/package"
	cp -a "$startdir/plugin/." "$_btmp/package/"
	rm -rf "$_btmp/package/node_modules" "$_btmp/package/__pycache__"
	find "$_btmp/package" -name '*.tgz' -exec rm -f {} \; 2>/dev/null || true
	find "$_btmp/package" -name '*.pyc' -exec rm -f {} \; 2>/dev/null || true
	# Fixed timestamps keep repeated builds of the same tree comparable.
	find "$_btmp/package" -exec touch -t 202001010000.00 {} \; 2>/dev/null || true
	mkdir -p "$ext/bundles"
	( cd "$_btmp" && tar czf "$ext/bundles/dsh-client-smb-$_plugver.tgz" package ) || {
		rm -rf "$_btmp"
		return 1
	}
	rm -rf "$_btmp"

	install -Dm644 "$startdir/README.md" "$pkgdir/usr/share/doc/dsh-mu-smb-ext/README.md"
	install -Dm644 "$startdir/CHANGELOG.md" "$pkgdir/usr/share/doc/dsh-mu-smb-ext/CHANGELOG.md"
	for doc in "$startdir"/docs/*.md; do
		[ -f "$doc" ] || continue
		install -Dm644 "$doc" "$pkgdir/usr/share/doc/dsh-mu-smb-ext/docs/$(basename "$doc")"
	done
}
