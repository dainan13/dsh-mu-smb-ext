#!/bin/sh
# dsh-mu SMB 启动包装器（系统级服务，不在 jail 内）
# 只给 smbd 进程树注入 nss_wrapper：系统 /etc/passwd 保持干净，
# 但 smbd 看到的用户表是 /var/lib/dsh-mu/smb/vpasswd（真实条目 + 每个开通用户一行 uid=0）。
set -e
export LD_PRELOAD=/usr/lib/libnss_wrapper.so
export NSS_WRAPPER_PASSWD=/var/lib/dsh-mu/smb/vpasswd
export NSS_WRAPPER_GROUP=/var/lib/dsh-mu/smb/vgroup
exec /usr/sbin/smbd --foreground --no-process-group -s /etc/dsh-mu/smb/smb.conf
