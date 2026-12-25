# 实例自定义路径验证记录（0.1.43）

目标：确认扩展同时支持旧默认路径实例和新自定义路径实例，`[home]`、`[workspace]`
与 `[home]/workspace` 都指向真实目录；Samba 保持 `follow symlinks = no`、
`wide links = no`，不能从 workspace 通过 symlink 读取宿主机文件。

## 1. 自动化测试

```sh
cd dsh-mu-smb-ext
python3 tests/test_instance_paths.py
```

结果：13 个用例全部通过（需要 root 与 bind mount 能力；无 root 时挂载用例会跳过）。
用例覆盖：

| 用例 | 断言 |
|---|---|
| old default paths | 旧 `/var/lib/dsh-mu/instances/<name>/{home,workspace}` 解析为真实路径；三个视图挂载成功 |
| new custom paths + compat links | 新实例自定义路径；旧路径兼容符号链接存在但不被 Samba 使用；三个视图挂载成功 |
| symlink inside workspace | workspace 内指向宿主机文件的 symlink 保留；share root 是真实 bind mount，不是 symlink；conf 保持两个安全选项 |
| home/workspace symlink guard | home 下的 `workspace` 是 symlink 时拒绝越过它挂载，返回 `unsafe-home-workspace` |
| missing conf | conf 与 state 记录都缺失时 `missing-conf`，不挂载、不报成功 |
| missing workspace | 真实 workspace 不存在时 `missing-workspace`，不挂载、detail 含缺失路径 |
| state-only / conf-only | conf 缺失时 `state-only` 且不挂载；state 条目缺失时 `conf-only` 可回退挂载 |
| state 优先 | 两处记录不一致时以 `state.json` 的 `home_host` / `workspace_host` 为准 |
| rebind cleanup | 实例路径变化后旧视图、旧 home/workspace mount 被清理，再绑定新路径 |
| unbind | 停用后移除视图、home/workspace mount 和 mounts.json 记录 |
| invalid name / nested paths | 非法用户名不触碰文件系统；home/workspace 嵌套被拒绝 |

## 2. 文件系统与挂载检查

自动化用例在隔离临时目录中实际执行了 `mount --bind`，并检查：

```
view_home                       -> 真实 home
view_workspace                  -> 真实 workspace
view_home/workspace             -> 真实 workspace
旧 home/workspace（旧版本 mount） -> 重绑前被卸载
```

同时确认 `smb.conf`：

```
[home]       path = /var/lib/dsh-mu/smb/views/%U/home
[workspace]  path = /var/lib/dsh-mu/smb/views/%U/workspace
follow symlinks = no
wide links = no
```

共享根不是兼容符号链接；实例真实路径只作为 bind mount 的 source，不出现在
Samba 配置的 path 中。

## 3. Samba 配置检查

用 Samba 4.23 的 `testparm -s` 检查生成的配置：

- `follow symlinks = No` 生效；
- `wide links` 保持默认的 No（未打开）；
- `[home]` / `[workspace]` 的 path 是每用户视图，而不是实例真实路径或平台兼容链接。

本地用隔离 chroot 的 Samba 4.23.15 做了登录/枚举尝试：认证通过后
`smbclient //127.0.0.1/workspace -c 'ls'` 列出了 `real.txt`，未列出指向宿主机
`/test2/secret.txt` 的 `escape` 符号链接（该次枚举在测试配置里临时加了
`get quota command = /bin/true` 规避 chroot 的配额调用；不改变
`follow symlinks` / `wide links`）。该隔离环境下的 Samba 目录枚举存在不稳定
（home share 枚举偶发超时），因此不把该次 Samba 枚举作为唯一通过依据；home/workspace
三项挂载的正确性由上面的自动化 bind mount 用例确认，部署环境可按
`docs/design.md` §7 用真实 `smbclient` 再复验一次。

## 4. 版本与接口检查

```sh
sh scripts/check-versions.sh
```

结果：`manifest.version`、`APKBUILD.pkgver`、插件版本和 bundle 名称一致。
`dsh-mu-smb status` / `sync` / `prepare` 在缺少 conf 或真实路径时返回非零，并输出
`missing-conf` / `missing-home` / `missing-workspace` / `mount-failed` 等明确状态。
