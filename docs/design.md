# dsh-mu-smb-ext · 设计说明

> 目标：让每个平台用户用自己的 SMB 账号，直接在自己的工作区里读写文件；
> **SMB 由本扩展管理，平台不参与账号与配置**。

## 1. 归属划分

```
扩展（本仓库 / apk 包）
  · samba / samba-server / nss_wrapper 的依赖声明
  · openrc 单元：dsh-mu-smb（smbd，445）、dsh-mu-smb-ui（界面服务，unix socket）
  · 管理 CLI：/usr/local/sbin/dsh-mu-smb
  · 账号库、虚拟用户表、smb.conf、日志：/var/lib/dsh-mu/smb、/etc/dsh-mu/smb
  · 客户端插件（设置页 + 引导区卡片），随包分发、平台负责推送到实例
  · 界面：/ext/smb/（管理员，admin 会话）；用户接口：/ext/smb/u/（任意登录用户）

平台（dsh-mu 本体）
  · 安装/升级 apk；`dsh-muctl ext reload` 注册扩展、推送插件
  · 为扩展渲染 /ext/smb/ 与 /ext/smb/u/ 的反向代理（manifest 的 admin.socket）
  · 只读观测：扩展列表显示 system 单元 running/stopped
  · 不提供任何 SMB 账号/配置/面板接口
```

## 2. 账号模型

```
平台用户 1:1 SMB 账号（同名）
密码：只存在 Samba 的 tdbsam（/var/lib/dsh-mu/smb/passdb.tdb）
文件系统身份：uid 0 / gid 0（有意为之）

为什么是 root：
  DSH 实例本身以 root 运行，工作区目录也是 root 所有；
  SMB 会话用同一个身份，读写不会出现权限错配。
代价：共享范围内是 root 级权限，没有文件级隔离（见 §5）。
```

## 3. 虚拟用户表（nss_wrapper）

Samba 4.23 没有 Non-Unix Account 后端：`smbpasswd -a` 必须能 `getpwnam` 出 uid。
本扩展只给 smbd 进程树注入一份**合并**用户表：

```
/var/lib/dsh-mu/smb/vpasswd = /etc/passwd + 每个开通用户一行 "<name>:x:0:0:…"
/var/lib/dsh-mu/smb/vgroup  = /etc/group  + smbusers 组
smbd 启动时：LD_PRELOAD=libnss_wrapper.so + NSS_WRAPPER_PASSWD/GROUP
```

- 必须是合并文件：只写虚拟条目时 Samba 连 `root` 都解析不出来，会报
  `Failed to open .../secrets.tdb`。
- 系统 `/etc/passwd` 保持干净；合并表在 `sync`、开通、增删用户时重建。

## 4. 共享

```
内置两条（path 用 %U，登录名展开）
  \\<host>\workspace  → /var/lib/dsh-mu/instances/%U/workspace
  \\<host>\home       → /var/lib/dsh-mu/instances/%U/home

[home] 里的 workspace 在启动 smbd 前 bind mount 成真实工作区
（os.path.ismount 对同文件系统的目录 bind 返回 False，按 mountinfo 判断）

自定义共享：管理员在 /ext/smb/ 页面添加（名称 + 已存在的目录），只读，
存于 /var/lib/dsh-mu/smb/accounts.json 的 __shares__，渲染进 smb.conf
```

## 5. 风险与边界

```
· 安装本扩展 = 在系统层安装 root 权限的 smbd 并监听 445（manifest risk=high）
· 所有 SMB 会话 uid=0：只发给可信用户；445 不要暴露到不可信网络
· 用户能删改自己工作区里的任何内容（本来就是他们的数据）
· [home] 共享会暴露 .dsh 配置目录；不需要时管理员可只保留 [workspace]
```

## 6. 安装 / 升级 / 排障

```sh
apk add --allow-untrusted dsh-mu-smb-ext-*.apk     # 依赖自动拉 samba/nss_wrapper
dsh-muctl ext reload                                # 注册 + 推送客户端插件
rc-service dsh-mu-smb start ; rc-service dsh-mu-smb-ui start
dsh-mu-smb status                                   # smbd / ui / 账号数
dsh-mu-smb list                                     # 账号与 passdb 一致性
```

| 现象 | 原因 | 处理 |
|---|---|---|
| `Failed to add entry for user X` | vpasswd 缺 X 或不是合并文件 | `dsh-mu-smb sync` |
| `Failed to open .../secrets.tdb` | vpasswd 缺真实用户（root） | 确认合并表 |
| `/ext/smb/` 8 秒无响应 | 页面没回 `dshmu:ready` 握手 / 代理路径不对 | 检查页面握手与 `admin.socket` |
| `/ext/smb/*` 404 | 网关前缀剥离与上游路径不一致 | 页面用相对路径；服务端按后缀归一 |
| 改密码后 Windows 不弹框 | Windows 缓存旧凭据 | `cmdkey /delete:<host>`、重启 WebClient |
| `[home]` 里 workspace 为空 | bind mount 未建立 | `dsh-mu-smb sync` |

## 7. 验收清单

```
1. Windows：\\<host>\workspace 用平台用户名 + SMB 密码可读写
2. 改密码后旧密码立即失效（smbclient 返回 NT_STATUS_LOGON_FAILURE）
3. 停用后立即无法登录，数据不动
4. [home] 的 workspace 与真实工作区一致
5. 管理员页可增删自定义共享；DSH 设置页能列出全部共享
6. dsh-muctl doctor：0 FAIL
```
