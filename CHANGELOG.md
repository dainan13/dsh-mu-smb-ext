# 变更记录

## 0.1.43

- 适配实例自定义 home/workspace 宿主路径：以
  `state.json` 的 `home_host` / `workspace_host` 为准，缺失时回退
  `/etc/dsh-mu/instances/<name>.conf` 的 `INSTANCE_HOME` / `INSTANCE_WORK`，
  兼容旧默认路径。
- `[home]` / `[workspace]` 改为按用户建立视图 bind mount 后再交给 Samba：
  不再依赖平台兼容符号链接，Samba 保持 `follow symlinks = no`、`wide links = no`；
  `[home]` 里的 `workspace` 也绑定真实工作区。
- 实例路径变化或重绑前清理旧 mount；`smbd` 启动前自动重建视图；
  缺失 conf 或真实路径不存在时 `status` / `sync` / API 给出明确状态，不再误报成功。
- 管理页和 API 返回实例真实路径、挂载状态；`status` / `sync` / `prepare` 输出可诊断信息。

## 0.1.42

- 扩展包改为标准 `APKBUILD` + `apk mkpkg` 构建：apk 内含管理 CLI/UI、
  `dsh-mu-smb` 与 `dsh-mu-smb-ui` 两个 OpenRC 单元、manifest 和客户端插件。
- 安装时两个单元加入 default runlevel 并启动；卸载时停用、移除 runlevel
  链接并清理 pid/socket，账号数据保留。
- 版本纪律收紧：`manifest.version` 必须等于 `APKBUILD.pkgver`；插件包按
  插件版本命名（`dsh-client-smb-0.4.25.tgz`），与扩展版本独立。
- 客户端插件保持 0.4.25，无行为变化。

## 0.1.41

- 复制 SMB 路径改为在点击手势内同步执行，不再先等状态请求再写剪贴板，
  避免浏览器以“非用户手势”为由拒绝复制。
- 点击后的后台刷新只在拿到非空路径时更新按钮目标；一次探测失败不再把
  原本可用的路径清空或把按钮置灰。
- 插件包改用插件版本命名（`dsh-client-smb-0.4.25.tgz`），不再用扩展版本；
  扩展 `0.1.41` 与插件 `0.4.25` 独立发布。
- 客户端插件 0.4.25。

## 0.1.40

- manifest 增加顶层 `user_api: true`：登录用户通过 `/ext/smb/u/` 管理自己的
  SMB 账号；账号列表、重置/停用、共享增删等管理接口仍要求管理员角色。
- 当前目录识别支持中文、空格等非 ASCII 名称，此前这类目录会被判成“不是路径”。
- 优先采用文件面板传入的当前目录；取不到时提示“先打开文件面板”，
  与“目录不在共享内”分开显示，避免误导。
- 客户端插件 0.4.24。

## 0.1.39

- 工作区文件面板头部提供 SMB 路径按钮：已开通时按当前目录解析共享路径，
  有本机映射用映射，否则给出 `\\<host>\<share>\...`。
- 目录不在任何共享内时按钮置灰并提示，不复制错误路径。
- 设置页「SMB 共享」覆盖开通、改密码、停用；共享清单同时列出内置
  `home` / `workspace` 与管理员添加的只读共享。
- 客户端插件 0.4.23。
