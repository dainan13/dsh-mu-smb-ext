# dsh-mu SMB 扩展（`dsh-mu-smb-ext`）

> 系统级扩展：把每个平台用户的实例工作区以 SMB 共享出去。
> 扩展自己安装并守护 samba，自带账号库、管理 CLI、管理页和客户端插件；
> **平台只提供站点入口、身份注入与观测，不参与 SMB 账号/配置管理**。

- **扩展版本**：`manifest.json` 的 `version`（当前 `0.1.42`，以该值为准），决定 apk 名与 git tag。
- **客户端插件版本**：`plugin/package.json` 的 `version`（当前 `0.4.25`），决定 bundles 里的 tgz 名。
- 两个版本号独立演进，不要混用。

## 1. 它是什么

```
平台用户 1:1 SMB 账号（同名）
  密码只存在 Samba 的 tdbsam：/var/lib/dsh-mu/smb/passdb.tdb
  文件系统身份 uid=0 / gid=0（实例本身以 root 运行，工作区也是 root 所有）

smbd 由本扩展的 OpenRC 单元守护：
  dsh-mu-smb      smbd，监听 445
  dsh-mu-smb-ui   unix socket /run/dsh-mu/smb/ui.sock，由平台网关代理到 /ext/smb/

Samba 需要的“虚拟用户”由 nss_wrapper 只注入 smbd 进程树：
  /var/lib/dsh-mu/smb/vpasswd = /etc/passwd + 每个开通用户一行 uid=0
  系统 /etc/passwd 保持干净
```

账号开通、改密码、停用、共享增删都由本扩展完成；平台只读观测单元状态。

### 1.1 实例真实路径

平台 1.9.382+ 允许每个实例的 home/workspace 放在不同根目录。扩展按以下顺序解析：

1. `/etc/dsh-mu/state.json` 的 `instances.<name>.home_host` / `workspace_host`（平台配置源）；
2. 缺失时回退 `/etc/dsh-mu/instances/<name>.conf` 的 `INSTANCE_HOME` / `INSTANCE_WORK`（运行期视图）；
3. 仍缺失时只用于状态展示的旧默认路径 `/var/lib/dsh-mu/instances/<name>/{home,workspace}`；
   **不会**在没有 conf/state 记录时擅自挂载旧默认路径。

实例 conf 缺失（即使 `state.json` 里还有路径）会报告 `state-only`，不建立视图挂载；
只有状态为 `ok`（或兼容旧平台的 `conf-only`）才会挂载。

`/var/lib/dsh-mu/instances/<name>/{home,workspace}` 可能是平台建立的兼容符号链接。
扩展不把 Samba 指向这些链接：它为每个用户在其 SMB 数据目录下建立稳定视图，
用 bind mount 挂载真实目录，Samba 配置保持 `follow symlinks = no` 与 `wide links = no`。

## 2. 共享布局

| 共享 | Samba 路径（每用户视图） | 权限 | 说明 |
|---|---|---|---|
| `[home]` | `/var/lib/dsh-mu/smb/views/%U/home` | 读写 | bind mount 到实例真实 `home`；其中的 `workspace` 再 bind mount 到真实 `workspace` |
| `[workspace]` | `/var/lib/dsh-mu/smb/views/%U/workspace` | 读写 | bind mount 到实例真实 `workspace`，最常用的一条 |
| 自定义共享 | 管理员在 `/ext/smb/` 指定 | 只读 | 名称与已存在目录，存于 `accounts.json` 的 `__shares__` |

`%U` 是平台用户名，也是 SMB 登录名。旧实例的真实路径就是
`/var/lib/dsh-mu/instances/<name>/{home,workspace}`；新实例可以是
`/data/dsh-mu-mount/home/<name>`、`/data/dsh-mu-mount/workspace/<name>` 等任意绝对路径。
两类实例在同一个 Samba 进程中并存：每个用户有独立的视图挂载，share 名称仍是 `home`
和 `workspace`。

访问形式：

```
\\<host>\workspace
\\<host>\home
\\<host>\<自定义共享>
```

`[home]` 会暴露实例的 `.dsh` 配置目录；不需要时管理员可以只保留 `[workspace]`。

视图目录位于 `/var/lib/dsh-mu/smb/views/<user>/{home,workspace}`，只是挂载点；
真实目录仍由平台记录决定。当前 bind 目标记录在
`/var/lib/dsh-mu/smb/mounts.json`，实例路径迁移后会先卸载旧 mount 再重建。

## 3. 对外接口

UI 服务监听 `/run/dsh-mu/smb/ui.sock`，平台把 `/ext/smb/` 代理到这里，并注入
`X-DSH-MU-Principal` / `X-DSH-MU-Role`。用户侧页面通过 `/ext/smb/u/<x>` 访问，
服务端把它归一成 `/api/<x>`；GET 的 `status` / `shares` / `users` 也接受
`/api/<x>`、`/<x>`、`/ext/smb/api/<x>`。页面在 `/ext/smb/` 下用相对路径，
不写死 `/api/...`。

### 3.1 HTTP API

| 方法 | 路径 | 角色 | 返回 / 请求 |
|---|---|---|---|
| GET | `/api/status` | 任意登录用户 | `{user, role, enabled, workspace_url, home_url, ready, instance_status, instance_detail, home_host, workspace_host, home_exists, workspace_exists, home_source, workspace_source, view_mounts}` |
| GET | `/api/shares` | 任意登录用户 | `{shares:[{name, path, host_path, exists, jail_path, builtin, status}]}` |
| GET | `/api/users` | 管理员 | `{users:[{user, enabled, password_set_at, home_host, workspace_host, instance_status, paths_ok}]}` |
| POST | `/api/enable` | 任意登录用户 | `{password}`，开通自己的账号 |
| POST | `/api/passwd` | 任意登录用户 | `{password}`，改自己的密码 |
| POST | `/api/disable` | 任意登录用户 | 停用自己的账号（数据不动） |
| POST | `/api/admin` | 管理员 | `{action:"reset" 或 "disable", user, password?}` |
| POST | `/api/shares` | 管理员 | `{action:"add" 或 "remove", name, path?}` |

- `/api/status` 与 `/api/shares` 的 `user` 来自网关注入的身份头，不接受请求体自报。
- `/api/users`、`/api/admin` 的写操作、`/api/shares` 的写操作要求 `role=admin`。
- `jail_path` 是共享在实例 jail 里的路径（内置：`/home/dsh`、`/home/dsh/workspace`）；
  自定义共享按实例配置的 `EXTRA_MOUNTS` 做最长前缀匹配，未挂载时为 `null`。
- `home_host` / `workspace_host` 是实例真实宿主路径；`instance_status` 会明确区分
  `ok`、`state-only`（conf 缺失；即使 state.json 有记录也不挂载）、`conf-only`、
  `missing-conf`、`missing-home`、`missing-workspace`、`missing-paths` 和 `invalid-path`。
  `ready=false` 表示路径缺失、instance conf 缺失、实例记录缺失或视图挂载未完成，
  不应视为可访问成功。
- `/api/shares` 的内置 `home` / `workspace` 返回真实 `host_path`，并带同一个 `status`；
  共享根实际是 `/var/lib/dsh-mu/smb/views/<user>/...` 的 bind mount。
- 管理页读取 `/api/users`（或网关剥离前缀后的 `/users`）；用户页读取 `/ext/smb/u/status`。

### 3.2 CLI

装在 `/usr/local/sbin/dsh-mu-smb`，需要 root：

```sh
dsh-mu-smb status [user]        # 单元状态 / 账号数；给 user 时看该用户
dsh-mu-smb list                 # 账号与 Samba passdb 是否一致
dsh-mu-smb sync                 # 重建 smb.conf / vpasswd / vgroup，补 bind mount（必要时重启 smbd）
dsh-mu-smb prepare              # 只重建配置/视图挂载，不重启服务（smbd 启动前自动调用）
dsh-mu-smb enable <user> --password '...'
dsh-mu-smb passwd <user> --password '...'
dsh-mu-smb disable <user>
dsh-mu-smb share add --share <name> --path /dir
dsh-mu-smb share remove --share <name>
```

`status [user]` 会显示实例记录来源、真实 home/workspace 是否存在以及三个视图挂载
（`home`、`workspace`、`home/workspace`）状态；`sync` / `prepare` 在实例缺 conf、
缺实际路径或视图挂载失败时返回非零并列出原因。`smbd-run.sh` 每次启动 smbd 前调用
`dsh-mu-smb prepare`，所以重启后视图挂载会自动恢复。

## 4. 平台约定

### 4.1 manifest 必需字段

`manifest.json` 是平台契约，也是**扩展版本的唯一来源**：

| 字段 | 值 / 要求 |
|---|---|
| `name` | `smb` |
| `version` | 扩展版本，如 `0.1.42`；必须等于 `APKBUILD` 的 `pkgver` |
| `summary` / `description` | 扩展列表与详情展示 |
| `service.kind` | `system`（系统级扩展，自带单元） |
| `service.unit` | `dsh-mu-smb` |
| `admin.url` | `/ext/smb/`（浏览器入口） |
| `admin.socket` | `/run/dsh-mu/smb/ui.sock` |
| `admin.ui` | `{"kit":1,"chrome":"host"}`，宿主外壳 |
| `admin.nav` | 左轨入口（`label` / `icon`） |
| `admin.pages` | 至少一页；`default: true` 指定首屏，缺省取第一页 |
| `admin.user_api` | `true`，配置页同时服务普通用户 |
| `user_api` | **`true`**，平台据此开放 `/ext/smb/u/` 用户接口 |
| `plugin.dir` | `plugin` |
| `risk` / `risk_note` | `high` + 安装风险说明（root smbd、监听 445） |

`user_api=true` 是用户侧可用性的硬条件：登录用户通过 `/ext/smb/u/` 管理**自己的**
账号；管理员接口仍要求 `role=admin`。

### 4.2 单元名与文件位置

| 单元 | 包内文件 | 作用 |
|---|---|---|
| `dsh-mu-smb` | `/etc/init.d/dsh-mu-smb` | `smbd --foreground`，监听 445；`need net`、`after firewall` |
| `dsh-mu-smb-ui` | `/etc/init.d/dsh-mu-smb-ui` | UI + API 的 unix socket 服务；`after dsh-mu-smb` |

安装后两个单元都加入 `default` runlevel 并启动；卸载时停止并从 runlevel 移除。
`supervise-daemon` 负责拉起，日志在 `/var/log/dsh-mu/smbd.*.log`、`/var/log/dsh-mu/smb-ui.*.log`。

## 5. 构建与发布

前置：`apk`（apk-tools 3，需带 `mkpkg`）、`python3`、`tar`、`gzip`；正式构建还需要 `abuild`。

```sh
# 版本一致性：manifest.version == APKBUILD.pkgver，插件/包名/bundle 也在这里校验
sh scripts/check-versions.sh

# 本地快速构建：产出 dist/dsh-mu-smb-ext-0.1.42-r0.apk
sh pack-apk.sh

# 正式 abuild 构建
abuild -r

# 三件套资产 + tag（有 git 时自动打 v<manifest.version>）
sh scripts/release.sh

# 或在 GitHub Actions → release → Run workflow（.github/workflows/release.yml）
```

`pack-apk.sh` 直接 source `APKBUILD` 并调用其中的 `package()`，因此
**`abuild -r` 与 `sh pack-apk.sh` 的包内容一致**；版本校验在写包之前失败。

**不建 `VERSION` 文件**：扩展版本源只有 `manifest.json` 的 `version`，
`APKBUILD` 的 `pkgver` 必须跟随它。GitHub release 工作流把新版本写回这两处，
而不是写 `VERSION`；工作流在 Alpine 3.24 容器里构建（Ubuntu runner 的 apk
是 apk-tools 2.x，没有 `mkpkg`）。

### 5.1 目录

```
manifest.json                 平台契约 + 扩展版本（唯一版本源）
APKBUILD                      pkgver 必须等于 manifest.version
pack-apk.sh                   本地构建：apk mkpkg -F <tree> -o dist/...
.github/workflows/release.yml 版本写回 + 构建 + 三件套 + GitHub Release
scripts/
  check-versions.sh           版本/契约/CHANGELOG 硬校验
  release.sh                  本地构建 + 三件套 + tag
bin/
  dsh-mu-smb                  管理 CLI
  dsh-mu-smbd                 unix socket UI/API 服务
  smb_common.py               实例真实路径解析 + 视图 bind mount + Samba 配置
etc/
  dsh-mu-smb.initd            smbd 单元
  dsh-mu-smb-ui.initd         UI 单元
  smbd-run.sh                 smbd + nss_wrapper 启动包装
plugin/                       客户端插件（package.json + lib/）
docs/design.md                设计与排障
docs/test-record-instance-paths.md  旧/新实例路径与 symlink 验证记录
tests/test_instance_paths.py  路径解析、挂载、清理与 symlink 边界测试
CHANGELOG.md                  每个版本一节，发布说明从这里生成
dist/                         构建输出（不入库）
stage/                        KEEP=1 的中间树（不入库）
```

### 5.2 版本纪律

| 位置 | 版本含义 | 当前 |
|---|---|---|
| `manifest.json` `version` | 扩展版本 → apk 名、tag、发布 | `0.1.42`（以 manifest 为准） |
| `APKBUILD` `pkgver` | 必须等于 `manifest.version` | `0.1.42` |
| `plugin/package.json` `version` | 客户端插件版本 → bundle tgz 名 | `0.4.25` |
| apk 文件名 | `<pkgname>-<manifest.version>-r0.apk` | `dsh-mu-smb-ext-0.1.42-r0.apk` |
| git tag | `v<manifest.version>` | `v0.1.42` |
| bundle | `dsh-client-smb-<plugin.version>.tgz` | `dsh-client-smb-0.4.25.tgz` |

## 6. 依赖、数据与风险

- 系统依赖：`samba`、`samba-server`、`samba-common-tools`、`nss_wrapper`、`python3`
  （最后一项供管理 CLI 与 UI 服务使用）。
- 数据：`/var/lib/dsh-mu/smb/{accounts.json,passdb.tdb,vpasswd,vgroup,mounts.json,views/,private,state,cache,lock,run}`；
  配置：`/etc/dsh-mu/smb/smb.conf`（由扩展生成，不要手改）。
- 卸载保留账号数据和 `smb.conf`，重装后账号还在；需要彻底清理时手动删除上述目录。
- **风险**：安装本扩展会在系统层安装 root 权限的 smbd 并监听 445；所有 SMB 会话
  uid=0，没有文件级隔离。只应安装可信来源的扩展包，不要把 445 暴露到不可信网络。
- **安全边界**：`smb.conf` 固定 `follow symlinks = no`、`wide links = no`；用户在工作区
  内创建的 symlink 不会被 Samba 跟随。共享根是真实 bind mount，不是平台兼容符号链接。
  不要通过打开这两项来适配自定义实例路径。
