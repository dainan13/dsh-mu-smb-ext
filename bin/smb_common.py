#!/usr/bin/env python3
"""Shared SMB extension helpers.

The platform records each instance's real home/workspace host paths in
``/etc/dsh-mu/state.json`` (home_host / workspace_host) and in the generated
runtime view ``/etc/dsh-mu/instances/<name>.conf`` (INSTANCE_HOME / INSTANCE_WORK).
Old instances may still use /var/lib/dsh-mu/instances/<name>/{home,workspace};
those paths can be
compatibility symlinks, so Samba must never use them directly while
follow symlinks = no is in effect.

Samba share names stay ``home`` and ``workspace``.  For each user we expose a
stable, symlink-free view directory under the SMB state directory and bind
mount the real directories onto it.  The config therefore never depends on a
platform compatibility symlink and the security options stay enabled.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, field

SMB_DIR = os.environ.get("DSHMU_SMB_DIR", "/var/lib/dsh-mu/smb")
SMB_ETC = os.environ.get("DSHMU_SMB_ETC", "/etc/dsh-mu/smb")
INSTANCES_DIR = os.environ.get("DSHMU_SMB_INSTANCES_DIR", "/var/lib/dsh-mu/instances")
INSTANCE_CONF_DIR = os.environ.get("DSHMU_SMB_INSTANCE_CONF_DIR", "/etc/dsh-mu/instances")
PLATFORM_STATE = os.environ.get("DSHMU_SMB_PLATFORM_STATE", "/etc/dsh-mu/state.json")
NSS_WRAPPER = os.environ.get("DSHMU_SMB_NSS_WRAPPER", "/usr/lib/libnss_wrapper.so")
SMB_SERVICE = "dsh-mu-smb"

_FORBIDDEN_PREFIXES = (
    "/etc", "/usr", "/bin", "/sbin", "/lib", "/proc", "/sys", "/dev", "/run",
)
_MOUNTINFO = "/proc/self/mountinfo"


@dataclass(frozen=True)
class Layout:
    smb_dir: str = SMB_DIR
    smb_etc: str = SMB_ETC
    instances_dir: str = INSTANCES_DIR
    conf_dir: str = INSTANCE_CONF_DIR
    platform_state: str = PLATFORM_STATE
    nss_wrapper: str = NSS_WRAPPER

    @property
    def view_root(self) -> str:
        return os.path.join(self.smb_dir, "views")

    @property
    def accounts_path(self) -> str:
        return os.path.join(self.smb_dir, "accounts.json")

    @property
    def mounts_path(self) -> str:
        return os.path.join(self.smb_dir, "mounts.json")

    @property
    def smb_conf(self) -> str:
        return os.path.join(self.smb_etc, "smb.conf")

    @property
    def vpasswd(self) -> str:
        return os.path.join(self.smb_dir, "vpasswd")

    @property
    def vgroup(self) -> str:
        return os.path.join(self.smb_dir, "vgroup")

    @property
    def passdb(self) -> str:
        return os.path.join(self.smb_dir, "passdb.tdb")


DEFAULT_LAYOUT = Layout()


def info(msg: str) -> None:
    print(msg, flush=True)


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def atomic_write(path: str, data: str, mode: int = 0o644) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def run(cmd, capture: bool = True, env=None, input=None):
    try:
        return subprocess.run(cmd, check=False, capture_output=capture, text=True,
                              env=env, input=input)
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", str(exc))


# ---------------------------------------------------------------- accounts
def load_accounts(layout: Layout = DEFAULT_LAYOUT) -> dict:
    with contextlib.suppress(ValueError):
        return json.loads(read_text(layout.accounts_path) or "{}")
    return {}


def save_accounts(rows: dict, layout: Layout = DEFAULT_LAYOUT) -> None:
    atomic_write(layout.accounts_path,
                 json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                 mode=0o600)


def enabled_users(layout: Layout = DEFAULT_LAYOUT) -> list[str]:
    rows = load_accounts(layout)
    return [n for n, r in rows.items() if not n.startswith("__") and (r or {}).get("enabled")]


def smb_env(layout: Layout = DEFAULT_LAYOUT) -> dict:
    env = dict(os.environ)
    env["LD_PRELOAD"] = layout.nss_wrapper
    env["NSS_WRAPPER_PASSWD"] = layout.vpasswd
    env["NSS_WRAPPER_GROUP"] = layout.vgroup
    return env


# ---------------------------------------------------------------- instance paths
def _safe_name(name: str) -> bool:
    if not name or name in (".", ".."):
        return False
    if "/" in name or "\\" in name or "\x00" in name:
        return False
    if os.path.basename(name) != name:
        return False
    return not any(ord(ch) < 32 or ord(ch) == 127 for ch in name)


def _validate_path(raw: str, label: str, layout: Layout) -> tuple[str | None, str]:
    text = str(raw or "").strip()
    if not text or "\x00" in text:
        return None, f"{label} is empty"
    if not text.startswith("/"):
        return None, f"{label} is not an absolute path: {text}"
    if ".." in text.split("/"):
        return None, f"{label} contains '..': {text}"
    path = os.path.normpath(text)
    if path == "/":
        return None, f"{label} must not be /"
    for prefix in _FORBIDDEN_PREFIXES:
        if path == prefix or path.startswith(prefix + "/"):
            return None, f"{label} must not be inside {prefix}: {path}"
    smb_dir = os.path.normpath(layout.smb_dir)
    if path == smb_dir or path.startswith(smb_dir + "/"):
        return None, f"{label} must not be inside the SMB state directory: {path}"
    return path, ""


def _actual_path(path: str) -> str:
    # Resolve the top-level compatibility link once, then bind-mount the real
    # directory.  Samba never sees a symlink as a share root.
    return os.path.realpath(path)


def _parse_conf(path: str) -> dict:
    out = {}
    for line in read_text(path).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            out[key] = value
    return out


def _load_platform_state(path: str) -> dict:
    with contextlib.suppress(ValueError, OSError):
        doc = json.loads(read_text(path) or "{}")
        if isinstance(doc, dict):
            return doc
    return {}


@dataclass
class InstancePaths:
    name: str
    home: str = ""
    workspace: str = ""
    legacy_home: str = ""
    legacy_workspace: str = ""
    view_home: str = ""
    view_workspace: str = ""
    conf_path: str = ""
    conf_exists: bool = False
    state_exists: bool = False
    state_entry_exists: bool = False
    home_source: str = ""
    workspace_source: str = ""
    home_exists: bool = False
    workspace_exists: bool = False
    valid: bool = True
    status: str = "ok"
    detail: str = ""

    @property
    def ok(self) -> bool:
        return (self.valid and self.home_exists and self.workspace_exists
                and self.status in ("ok", "conf-only"))

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "home": self.home,
            "workspace": self.workspace,
            "legacy_home": self.legacy_home,
            "legacy_workspace": self.legacy_workspace,
            "view_home": self.view_home,
            "view_workspace": self.view_workspace,
            "conf_exists": self.conf_exists,
            "state_exists": self.state_exists,
            "state_entry_exists": self.state_entry_exists,
            "home_source": self.home_source,
            "workspace_source": self.workspace_source,
            "home_exists": self.home_exists,
            "workspace_exists": self.workspace_exists,
            "valid": self.valid,
            "status": self.status,
            "detail": self.detail,
        }


def resolve_instance(name: str, layout: Layout = DEFAULT_LAYOUT) -> InstancePaths:
    safe = _safe_name(str(name or ""))
    conf_path = os.path.join(layout.conf_dir, f"{name}.conf")
    legacy_home = os.path.join(layout.instances_dir, str(name), "home")
    legacy_workspace = os.path.join(layout.instances_dir, str(name), "workspace")
    view_home = os.path.join(layout.view_root, str(name), "home")
    view_workspace = os.path.join(layout.view_root, str(name), "workspace")
    result = InstancePaths(
        name=str(name or ""),
        legacy_home=legacy_home,
        legacy_workspace=legacy_workspace,
        view_home=view_home,
        view_workspace=view_workspace,
        conf_path=conf_path,
    )
    if not safe:
        result.valid = False
        result.status = "invalid-name"
        result.detail = f"invalid instance/user name: {name!r}"
        return result

    result.conf_exists = os.path.isfile(conf_path)
    result.state_exists = os.path.isfile(layout.platform_state)
    state = _load_platform_state(layout.platform_state)
    instances = state.get("instances") if isinstance(state, dict) else None
    entry = instances.get(name) if isinstance(instances, dict) else None
    entry = entry if isinstance(entry, dict) else {}
    result.state_entry_exists = bool(entry.get("home_host") or entry.get("workspace_host"))
    conf = _parse_conf(conf_path) if result.conf_exists else {}

    conf_home = str(conf.get("INSTANCE_HOME") or "").strip()
    conf_workspace = str(conf.get("INSTANCE_WORK") or "").strip()
    state_home = str(entry.get("home_host") or "").strip()
    state_workspace = str(entry.get("workspace_host") or "").strip()

    # state.json records the creation-time path and is the configuration source;
    # the instance conf is the generated runtime view.  Prefer state when both
    # exist, but fall back to either one so a half-written view stays usable.
    if state_home:
        home_raw, result.home_source = state_home, "state"
    elif conf_home:
        home_raw, result.home_source = conf_home, "conf"
    else:
        home_raw, result.home_source = legacy_home, "default"

    if state_workspace:
        workspace_raw, result.workspace_source = state_workspace, "state"
    elif conf_workspace:
        workspace_raw, result.workspace_source = conf_workspace, "conf"
    else:
        workspace_raw, result.workspace_source = legacy_workspace, "default"

    has_meta = bool(conf_home or conf_workspace or state_home or state_workspace)
    if not has_meta:
        result.status = "missing-conf"
        result.detail = ("instance conf and state.json entry are both missing; "
                         "refusing to expose the legacy default paths")
        result.home = os.path.normpath(home_raw)
        result.workspace = os.path.normpath(workspace_raw)
        result.home_exists = os.path.isdir(result.home)
        result.workspace_exists = os.path.isdir(result.workspace)
        return result

    home_path, home_error = _validate_path(home_raw, "INSTANCE_HOME", layout)
    workspace_path, workspace_error = _validate_path(workspace_raw, "INSTANCE_WORK", layout)
    home_path = home_path or os.path.normpath(home_raw)
    workspace_path = workspace_path or os.path.normpath(workspace_raw)
    result.home = _actual_path(home_path) if home_path else ""
    result.workspace = _actual_path(workspace_path) if workspace_path else ""
    result.home_exists = bool(result.home) and os.path.isdir(result.home)
    result.workspace_exists = bool(result.workspace) and os.path.isdir(result.workspace)

    if home_error or workspace_error:
        result.valid = False
        result.status = "invalid-path"
        result.detail = "; ".join(x for x in (home_error, workspace_error) if x)
        return result
    if result.home == result.workspace:
        result.valid = False
        result.status = "invalid-path"
        result.detail = "home and workspace resolve to the same directory"
        return result
    for a, b, label in ((result.home, result.workspace, "home/workspace"),
                        (result.workspace, result.home, "workspace/home")):
        if a.startswith(b.rstrip("/") + "/"):
            result.valid = False
            result.status = "invalid-path"
            result.detail = f"{label} paths must not be nested"
            return result

    if not result.home_exists and not result.workspace_exists:
        result.status = "missing-paths"
        result.detail = f"home and workspace directories are missing: {result.home}, {result.workspace}"
    elif not result.home_exists:
        result.status = "missing-home"
        result.detail = f"home directory is missing: {result.home}"
    elif not result.workspace_exists:
        result.status = "missing-workspace"
        result.detail = f"workspace directory is missing: {result.workspace}"
    elif not result.conf_exists and result.state_entry_exists:
        result.status = "state-only"
        result.detail = "instance conf is missing; using state.json home_host/workspace_host"
    elif result.conf_exists and not result.state_entry_exists:
        result.status = "conf-only"
        result.detail = "state.json entry is missing; using instance conf"
    else:
        result.status = "ok"
    return result


# ---------------------------------------------------------------- mount helpers
def _unescape_mountinfo(value: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), value)


def _mount_targets() -> list[str]:
    targets = []
    for line in read_text(_MOUNTINFO).splitlines():
        parts = line.split()
        if len(parts) >= 5:
            targets.append(_unescape_mountinfo(parts[4]))
    return targets


def is_mount_point(path: str) -> bool:
    target = os.path.realpath(path)
    if target == "/":
        return False
    return any(os.path.realpath(mp) == target for mp in _mount_targets())


def unmount_path(path: str) -> bool:
    target = os.path.realpath(path)
    if target == "/":
        return False
    changed = False
    for _ in range(64):
        if not is_mount_point(target):
            return True
        res = run(["umount", target])
        if res.returncode != 0:
            res = run(["umount", "-l", target])
        if res.returncode != 0:
            return False
        changed = True
        if not is_mount_point(target):
            return True
    return not is_mount_point(target) and changed


def mount_bind(source: str, target: str) -> bool:
    if not os.path.isdir(source) or os.path.islink(target):
        return False
    if is_mount_point(target):
        return False
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if not os.path.isdir(target):
        return False
    res = run(["mount", "--bind", source, target])
    return res.returncode == 0 and is_mount_point(target) and same_dir(source, target)


def same_dir(left: str, right: str) -> bool:
    try:
        a = os.stat(left)
        b = os.stat(right)
    except OSError:
        return False
    return a.st_dev == b.st_dev and a.st_ino == b.st_ino


def view_mount_status(layout: Layout, inst: InstancePaths) -> dict:
    if not inst.view_home or not inst.home or not inst.workspace:
        return {"home": False, "workspace": False, "home_workspace": False}
    home_workspace = os.path.join(inst.view_home, "workspace")
    return {
        "home": is_mount_point(inst.view_home) and same_dir(inst.view_home, inst.home),
        "workspace": is_mount_point(inst.view_workspace)
                     and same_dir(inst.view_workspace, inst.workspace),
        "home_workspace": (not os.path.islink(home_workspace)
                           and is_mount_point(home_workspace)
                           and same_dir(home_workspace, inst.workspace)),
    }


def _load_mounts(layout: Layout) -> dict:
    raw = read_text(layout.mounts_path)
    if not raw:
        return {"users": {}}
    try:
        doc = json.loads(raw)
    except ValueError:
        return {"users": {}}
    if not isinstance(doc, dict):
        return {"users": {}}
    users = doc.get("users")
    if not isinstance(users, dict):
        users = {}
    return {"users": users}


def _save_mounts(doc: dict, layout: Layout) -> None:
    atomic_write(layout.mounts_path,
                 json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                 mode=0o600)


def _drop_mount_entry(layout: Layout, name: str) -> None:
    doc = _load_mounts(layout)
    if name in doc["users"]:
        del doc["users"][name]
        _save_mounts(doc, layout)


def _set_mount_entry(layout: Layout, name: str, inst: InstancePaths) -> None:
    doc = _load_mounts(layout)
    doc["users"][name] = {"home": inst.home, "workspace": inst.workspace}
    _save_mounts(doc, layout)


def _cleanup_targets(layout: Layout, inst: InstancePaths, old: dict) -> bool:
    targets = []

    def add(path: str) -> None:
        if path and path not in targets:
            targets.append(path)

    # Child mounts first, then the view roots themselves.
    add(os.path.join(inst.view_home, "workspace"))
    add(os.path.join(inst.legacy_home, "workspace"))
    if inst.home:
        add(os.path.join(inst.home, "workspace"))
    old_home = str((old or {}).get("home") or "")
    if old_home:
        add(os.path.join(old_home, "workspace"))
    add(inst.view_home)
    add(inst.view_workspace)
    ok = True
    for target in targets:
        if not unmount_path(target):
            ok = False
    return ok


def _remove_empty_view_dirs(layout: Layout, name: str, inst: InstancePaths) -> None:
    for path in (os.path.join(inst.view_home, "workspace"), inst.view_home,
                 inst.view_workspace, os.path.join(layout.view_root, name)):
        with contextlib.suppress(OSError):
            os.rmdir(path)


@dataclass
class UserStatus:
    name: str
    instance: InstancePaths
    ok: bool
    status: str
    detail: str = ""
    mounts: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "ok": self.ok,
            "status": self.status,
            "detail": self.detail,
            "mounts": self.mounts,
            "instance": self.instance.to_dict(),
        }


def bind_workspace(name: str, layout: Layout = DEFAULT_LAYOUT) -> UserStatus:
    """Prepare one user's symlink-free views.

    Old bind mounts (legacy path, current real path, previous recorded path and
    the view paths) are removed before any new mount is made.
    """
    inst = resolve_instance(name, layout)
    old = _load_mounts(layout)["users"].get(str(name), {})
    if not _safe_name(str(name)) or not inst.valid:
        _drop_mount_entry(layout, name)
        return UserStatus(name, inst, False, inst.status, inst.detail, {})

    cleaned = _cleanup_targets(layout, inst, old)
    if not cleaned:
        _drop_mount_entry(layout, name)
        return UserStatus(name, inst, False, "mount-busy",
                          "old bind mount could not be removed", {})

    if not inst.ok:
        _remove_empty_view_dirs(layout, name, inst)
        _drop_mount_entry(layout, name)
        return UserStatus(name, inst, False, inst.status, inst.detail, {})

    if os.path.islink(inst.view_home) or os.path.islink(inst.view_workspace):
        return UserStatus(name, inst, False, "unsafe-view",
                          "view directory is a symlink", {})
    if os.path.islink(inst.home) or os.path.islink(inst.workspace):
        # resolve_instance normally already resolves these, but keep the guard
        # explicit: a user-controlled symlink must never become a bind source.
        return UserStatus(name, inst, False, "unsafe-source",
                          "real home/workspace is still a symlink", {})
    try:
        os.makedirs(inst.view_home, exist_ok=True)
        os.makedirs(inst.view_workspace, exist_ok=True)
    except OSError as exc:
        return UserStatus(name, inst, False, "view-create-failed", str(exc), {})
    if not os.path.isdir(inst.view_home) or not os.path.isdir(inst.view_workspace):
        return UserStatus(name, inst, False, "unsafe-view",
                          "view path is not a directory", {})

    if not mount_bind(inst.workspace, inst.view_workspace):
        unmount_path(inst.view_workspace)
        return UserStatus(name, inst, False, "mount-failed",
                          f"cannot bind workspace -> {inst.view_workspace}", {})
    if not mount_bind(inst.home, inst.view_home):
        unmount_path(inst.view_workspace)
        unmount_path(inst.view_home)
        return UserStatus(name, inst, False, "mount-failed",
                          f"cannot bind home -> {inst.view_home}", {})

    home_workspace = os.path.join(inst.view_home, "workspace")
    if os.path.islink(home_workspace):
        _set_mount_entry(layout, name, inst)
        return UserStatus(name, inst, False, "unsafe-home-workspace",
                          "home/workspace is a symlink; refusing to mount through it",
                          view_mount_status(layout, inst))
    try:
        if os.path.exists(home_workspace) and not os.path.isdir(home_workspace):
            _set_mount_entry(layout, name, inst)
            return UserStatus(name, inst, False, "unsafe-home-workspace",
                              "home/workspace is not a directory",
                              view_mount_status(layout, inst))
        os.makedirs(home_workspace, exist_ok=True)
    except OSError as exc:
        _set_mount_entry(layout, name, inst)
        return UserStatus(name, inst, False, "mount-failed",
                          f"cannot create home/workspace: {exc}",
                          view_mount_status(layout, inst))

    if not mount_bind(inst.workspace, home_workspace):
        _set_mount_entry(layout, name, inst)
        return UserStatus(name, inst, False, "mount-failed",
                          f"cannot bind workspace -> {home_workspace}",
                          view_mount_status(layout, inst))

    _set_mount_entry(layout, name, inst)
    mounts = view_mount_status(layout, inst)
    ok = all(mounts.values())
    return UserStatus(
        name, inst, ok, inst.status if ok else "mount-failed",
        "" if ok else f"view mounts incomplete: {mounts}", mounts,
    )


def unbind_workspace(name: str, layout: Layout = DEFAULT_LAYOUT) -> UserStatus:
    inst = resolve_instance(name, layout)
    old = _load_mounts(layout)["users"].get(str(name), {})
    if not _safe_name(str(name)):
        _drop_mount_entry(layout, name)
        return UserStatus(name, inst, False, inst.status, inst.detail, {})
    cleaned = _cleanup_targets(layout, inst, old)
    if cleaned:
        _remove_empty_view_dirs(layout, name, inst)
    _drop_mount_entry(layout, name)
    mounts = view_mount_status(layout, inst)
    ok = cleaned and not any(mounts.values())
    return UserStatus(name, inst, ok, "unbound" if ok else "unmount-failed",
                      "" if ok else f"bind mounts remain: {mounts}", mounts)


def prepare_all(layout: Layout = DEFAULT_LAYOUT) -> list[UserStatus]:
    """Ensure views for every enabled account and clean disabled users' views."""
    results = [bind_workspace(name, layout) for name in enabled_users(layout)]
    known = set(_load_mounts(layout)["users"])
    for name in sorted(known - set(enabled_users(layout))):
        unbind_workspace(name, layout)
    return results


# ---------------------------------------------------------------- samba config
def conf_text(layout: Layout = DEFAULT_LAYOUT) -> str:
    rows = load_accounts(layout)
    extra = rows.get("__shares__") or {}
    view_root = layout.view_root
    shares = {
        "home": os.path.join(view_root, "%U", "home"),
        "workspace": os.path.join(view_root, "%U", "workspace"),
    }
    lines = [
        "# generated by dsh-mu-smb (extension) - do not edit",
        "# Shares point at per-user view bind mounts, never at platform symlinks.",
        "[global]",
        "   workgroup = WORKGROUP",
        "   server string = dsh-mu",
        "   security = user",
        f"   passdb backend = tdbsam:{layout.passdb}",
        f"   private dir = {layout.smb_dir}/private",
        f"   state directory = {layout.smb_dir}/state",
        f"   cache directory = {layout.smb_dir}/cache",
        f"   lock directory = {layout.smb_dir}/lock",
        f"   pid directory = {layout.smb_dir}/run",
        "   server min protocol = SMB2_10",
        "   load printers = no",
        "   printing = bsd",
        "   disable spoolss = yes",
        "   map to guest = never",
        "   unix extensions = no",
        "   wide links = no",
        "   follow symlinks = no",
        "   log file = /var/log/dsh-mu/smbd.log",
        "",
    ]
    for name, path in shares.items():
        lines += [f"[{name}]", f"   path = {path}", "   valid users = %U",
                  "   read only = no", "   create mask = 0644",
                  "   directory mask = 0755", ""]
    for name, path in sorted(extra.items()):
        if name.startswith("__"):
            continue
        lines += [f"[{name}]", f"   path = {path}", "   read only = yes", ""]
    return "\n".join(lines)


def vpasswd_text(layout: Layout = DEFAULT_LAYOUT) -> str:
    out = [read_text("/etc/passwd").rstrip("\n")]
    for name in enabled_users(layout):
        out.append(f"{name}:x:0:0:{name}:/nonexistent:/sbin/nologin")
    return "\n".join(out) + "\n"


def vgroup_text(layout: Layout = DEFAULT_LAYOUT) -> str:
    out = [read_text("/etc/group").rstrip("\n")]
    names = enabled_users(layout)
    if names:
        out.append("smbusers:x:0:" + ",".join(sorted(names)))
    return "\n".join(out) + "\n"


def render(layout: Layout = DEFAULT_LAYOUT, force: bool = False) -> list[str]:
    for sub in ("private", "state", "cache", "lock", "run", "views"):
        os.makedirs(os.path.join(layout.smb_dir, sub), exist_ok=True)
    os.makedirs(layout.smb_etc, exist_ok=True)
    changed = []
    for path, text in (
        (layout.smb_conf, conf_text(layout)),
        (layout.vpasswd, vpasswd_text(layout)),
        (layout.vgroup, vgroup_text(layout)),
    ):
        if force or read_text(path) != text:
            atomic_write(path, text, mode=0o644)
            changed.append(path)
    return changed


def pdb_names(layout: Layout = DEFAULT_LAYOUT) -> list[str]:
    res = run(["/usr/bin/pdbedit", "-s", layout.smb_conf, "-L"], env=smb_env(layout))
    return [line.split(":", 1)[0] for line in (res.stdout or "").splitlines() if ":" in line]


def service(action: str) -> int:
    return run(["/sbin/rc-service", SMB_SERVICE, action]).returncode
