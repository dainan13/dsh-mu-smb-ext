#!/bin/sh
# dsh-mu SMB 启动包装器（系统级服务，不在 jail 内）
# 只给 smbd 进程树注入 nss_wrapper：系统 /etc/passwd 保持干净，
# 但 smbd 看到的用户表是 /var/lib/dsh-mu/smb/vpasswd（真实条目 + 每个开通用户一行 uid=0）。
set -e

# 实例真实 home/workspace 可能不在 /var/lib/dsh-mu/instances 下，且平台兼容
# 符号链接不能交给 Samba（follow symlinks=no / wide links=no）。每次启动前重建
# 每用户视图 bind mount；个别实例缺 conf/路径只报错，不阻止其他用户访问。
if [ -x /usr/local/sbin/dsh-mu-smb ]; then
    /usr/local/sbin/dsh-mu-smb prepare || echo "dsh-mu-smb: prepare reported problems" >&2
fi

export LD_PRELOAD=/usr/lib/libnss_wrapper.so
export NSS_WRAPPER_PASSWD=/var/lib/dsh-mu/smb/vpasswd
export NSS_WRAPPER_GROUP=/var/lib/dsh-mu/smb/vgroup
exec /usr/sbin/smbd --foreground --no-process-group -s /etc/dsh-mu/smb/smb.conf
