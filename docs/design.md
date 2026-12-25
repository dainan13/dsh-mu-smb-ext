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

## 4. 实例路径与共享

### 4.1 真实路径解析

平台 1.9.382+ 允许每个实例的 home/workspace 使用不同根目录。扩展按下面顺序取路径：

```
1. /etc/dsh-mu/state.json 的 instances.<name>.home_host / workspace_host
2. /etc/dsh-mu/instances/<name>.conf 的 INSTANCE_HOME / INSTANCE_WORK
3. 旧默认路径 /var/lib/dsh-mu/instances/<name>/{home,workspace}
```

- 前两项是平台记录的真实路径；旧实例可能是第一项的默认路径，新实例可能是
  `/data/dsh-mu-mount/{home,workspace}/<name>` 等任意绝对路径。
- 第三项只在没有 conf/state 记录时用于状态展示；**不会**据此擅自挂载（避免误报成功）。
- 实例 conf 缺失时状态为 `state-only` 且不挂载（即使 state.json 还有路径）；
  state.json 条目缺失但 conf 存在时按 `conf-only` 兼容旧平台。
- 旧路径可能是平台建立的兼容符号链接。解析时只在宿主机上解析一次到真实目录，
  Samba 的 share path 不指向该链接。
- 解析结果会校验：名字安全、路径绝对、无 `..`、不在系统目录、不在 SMB 状态目录内、
  home/workspace 不相同且不互相嵌套。

### 4.2 每用户视图（避免依赖 symlink）

同一台 Samba 上，不同用户可能使用不同的真实根目录，而 share 名称必须保持
`home` 和 `workspace`。扩展为每个启用用户建立：

```
/var/lib/dsh-mu/smb/views/<user>/home       <- bind mount 到真实 home
/var/lib/dsh-mu/smb/views/<user>/workspace  <- bind mount 到真实 workspace
/var/lib/dsh-mu/smb/views/<user>/home/workspace <- bind mount 到真实 workspace
```

`smb.conf` 的 path 固定为：

```
[home]       path = /var/lib/dsh-mu/smb/views/%U/home
[workspace]  path = /var/lib/dsh-mu/smb/views/%U/workspace
```

- 视图目录是真实目录/挂载点，不是 symlink；`follow symlinks = no` 与
  `wide links = no` 始终保持，不因自定义路径打开。
- 用户在工作区里创建的 symlink 不会被跟随；`home/workspace` 的 bind mount 在视图里建立，
  不会把宿主任意路径挂进真实 home 的命名空间。
- 每次重绑前会清理旧 mount：视图路径、旧默认路径的 home/workspace、当前真实
  home/workspace、以及 `mounts.json` 记录的上一次真实路径。`sync`/`prepare` 都会走
  这条清理路径；`smbd-run.sh` 每次启动 smbd 前调用 `dsh-mu-smb prepare`。
- 视图挂载失败、实例 conf 缺失、真实路径不存在都不会被报告为成功；状态由 CLI/API
  明确给出（见 §6）。

### 4.3 共享

```
内置两条（每用户视图）
  \\<host>\workspace  → 真实 workspace（旧实例为 /var/lib/dsh-mu/instances/<name>/workspace，
                       新实例为平台记录的 workspace_host）
  \\<host>\home       → 真实 home；其中的 workspace 指向真实 workspace

自定义共享：管理员在 /ext/smb/ 页面添加（名称 + 已存在的目录），只读，
存于 /var/lib/dsh-mu/smb/accounts.json 的 __shares__，渲染进 smb.conf
```

## 5. 风险与边界

```
· 安装本扩展 = 在系统层安装 root 权限的 smbd 并监听 445（manifest risk=high）
· 所有 SMB 会话 uid=0：只发给可信用户；445 不要暴露到不可信网络
· 用户能删改自己工作区里的任何内容（本来就是他们的数据）
· [home] 共享会暴露 .dsh 配置目录；不需要时管理员可只保留 [workspace]
· Samba 固定 follow symlinks=no、wide links=no；用户创建 symlink 不能读取宿主机文件
· 自定义实例路径通过每用户 bind mount 视图适配，不通过打开 Samba symlink 选项绕过
```

## 6. 安装 / 升级 / 排障

```sh
apk add --allow-untrusted dsh-mu-smb-ext-*.apk     # 依赖自动拉 samba/nss_wrapper
dsh-muctl ext reload                                # 注册 + 推送客户端插件
rc-service dsh-mu-smb start ; rc-service dsh-mu-smb-ui start
dsh-mu-smb status [user]                            # smbd / ui / 账号数 / 实例路径与挂载状态
dsh-mu-smb prepare                                  # 只重建视图挂载（smbd 启动前自动调用）
dsh-mu-smb sync                                     # 重建配置/视图，必要时重启 smbd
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
| `missing-conf` / `state-only` / `conf-only` | 实例 conf 与 state.json 记录缺失或不一致 | 检查 `/etc/dsh-mu/instances/<name>.conf` 与 `state.json`；缺 conf 时确认平台已渲染实例 |
| `missing-home` / `missing-workspace` / `missing-paths` | 实例真实路径不存在 | 检查平台实例路径/挂载；修正后 `dsh-mu-smb sync` |
| `mount-busy` / `mount-failed` / `unsafe-home-workspace` | 旧 mount 清理失败、bind 失败，或 home/workspace 是 symlink | 先 `dsh-mu-smb status <user>` 看具体路径；必要时手工卸载残留 mount，再 `sync` |
| `/home` 或 `/workspace` 能列出但读文件卡住 | Samba 环境/配额或挂载异常 | 确认 `testparm` 中 `follow symlinks = No`；检查视图 mount 与 Samba 日志 |

## 7. 验收清单

```
1. Windows：\\<host>\workspace 用平台用户名 + SMB 密码可读写
2. 改密码后旧密码立即失效（smbclient 返回 NT_STATUS_LOGON_FAILURE）
3. 停用后立即无法登录，数据不动
4. [home] 的 workspace 与真实工作区一致
5. 管理员页可增删自定义共享；DSH 设置页能列出全部共享
6. dsh-muctl doctor：0 FAIL
7. 旧默认路径实例：home、workspace、home/workspace 三个视图挂载成功
8. 新自定义路径实例（旧路径是兼容符号链接）：同样三项成功，且 share path 不指向符号链接
9. Samba 仍为 follow symlinks=no、wide links=no；workspace 内用户 symlink 不能读取宿主机文件
10. 缺失 conf / 缺失真实路径时状态明确、构建/挂载不误报成功
```
