# HaC-of

`of-ps` 的私服定制 Fork。上游：[byzp/of-ps](https://github.com/byzp/of-ps)（原版 README 见 `README_upstream.md` / `README_zh_upstream.md`）。

上游是个「能连上去」的服务端骨架，但假设客户端已被改过、且登录是 QuickSDK 占位实现。
本 Fork 把它改成**原版客户端 + DNS 劫持就能玩**：不改客户端数据文件，自带中文登录页与注册，
并拦掉安卓侧的游客登录。

详细说明（改动清单、排查过程、RVA 表、已知问题）见 **[HaC-of.md](HaC-of.md)**。

## 部署

### 1. 编译协议

```bash
cd proto
protoc net.proto --python_out .
```

（上游要求，`net.proto` 必需，`cfg.proto` 只用于资源转换。）

### 2. 下载游戏资源

仓库**不包含**游戏资源。按上游说明，从
[releases](https://github.com/byzp/of-ps/releases) 下载最新的 `data.zip`，
解压到 `resources/` 目录（会得到 `resources/data` 等）。

### 3. 依赖

```bash
pip install -r requirements-server.txt
pip install pycryptodome        # 解 QuickSDK 的 DES
```

### 4. 启动

```bash
python main.py
```

| 端口 | 用途 |
|---|---|
| `21000` HTTP | 常规接口、`/Resources` 热更、`/api/login` 登录页 |
| `443` HTTPS | 官方域名劫持（`https://sdkapi-of.inutan.com/...`） |
| `11033` TCP | 游戏网关 |

不需要 HTTPS 的话把 `config.py` 的 `HTTPS_ENABLED` 改成 `False`。

## 客户端接入

### PC

1. hosts 加一行（局域网把 IP 换成私服地址）：
   ```
   127.0.0.1 sdkapi-of.inutan.com
   ```
2. 生成证书并装 CA（一次性，管理员）——仓库不含证书，生成命令见
   [docs/certs.md](docs/certs.md)：
   ```
   certutil -addstore -f Root resources\certs\ca.crt
   ```
3. 给 `GameAssembly.dll` 打补丁：
   ```bash
   python client-tools/patch_pc_login.py \
     --dll <GameAssembly.dll> --no-login-stub --sdk-listener --no-close-button --fix-scene-teardown
   ```
4. 登录窗口会被游戏拉起。要让它不漂出游戏窗口、不被裁掉按钮，跑一下窗口管家：
   ```
   # 需先用 Windows 自带 csc.exe 编译：
   #   csc /nologo /target:winexe /out:ofps_window_keeper.exe client-tools/pcsdkui/ofps_window_keeper.cs
   ofps_window_keeper.exe
   ```

### 安卓

装 `android/mod/base_v20_signed.apk`（APK 里已内置私服地址）。
要重新出包用 `android/build_private_apk.py`。

## 登录与账号

登录框里直接输：

| 输入 | 行为 |
|---|---|
| 已有账号 + 密码 | 登录 |
| 游戏内昵称 + 密码 | 登录 |
| UID + 密码 | 登录 |
| 全新账号 + 密码 | 注册并登录（uid == 游戏内 player_id） |

账号**不限制字符集**（中日文、特殊符号、emoji 都行），只拦：长度 >32、控制字符、保留字、
「纯数字且撞已有 UID」。

### 新账号初始状态

上游给新号固定 Lv.50 / exp 200 / 生日 `1992-02-25`，并塞一封带 `item 108 × 1488891` 的欢迎邮件。
HaC-of 把这四项都改成可配置，默认按正常新号来：

| `config.py` | 默认 | 说明 |
|---|---|---|
| `NEW_PLAYER_LEVEL` | `1` | 初始等级（上游 50） |
| `NEW_PLAYER_EXP` | `0` | 初始经验（上游 200） |
| `NEW_PLAYER_BIRTHDAY` | `""` | 生日，留空 = 不设置（上游 `1992-02-25`） |
| `NEW_PLAYER_WELCOME_MAIL` | `False` | 注册时发那封给东西的欢迎邮件 |

这四项都能在 WebUI 的「配置」页直接改，不用动代码。

## WebUI 管理后台

启动后访问 `http://<服务器IP>:21000/admin`。

token 取自环境变量 `OFPS_ADMIN_TOKEN`；没设过的话首次启动会自动生成一个，
写在 `data/admin_token.txt` 并打印到控制台——**上线前请改掉**。
也可以用 `http://<IP>:21000/admin?token=xxx#players` 直接进（token 会立刻从地址栏擦掉）。

| 页面 | 能做什么 |
|---|---|
| 概览 | 运行时长、内存/CPU、在线玩家与所在场景频道、玩家/账号数、实际库大小、端口监听 |
| **发放** | **自定义发放**（指定 UID / 全部在线 / 全部玩家，邮件或直接入包，**在线玩家实时收到**）+ **自动发放规则**（注册 / 登录 / 每日定时）+ 发放日志 |
| 玩家 | 搜索（UID/昵称/账号）、详情（角色/物品/邮件）、改昵称/等级/经验/世界等级、**发物品**、**发邮件**（都是实时推送）、删除（连带所有关联表） |
| 账号 | 列表、改密码、删除 |
| 游客黑名单 | 查看/解除被拦的游客身份 |
| 配置 | 在线改 `Config` 白名单项，即时生效并落盘到 `data/admin_config.json`（重启仍生效） |
| 日志 | 尾部查看 `ofps_stdout.log` / `ofps_quicksdk.log` |
| 数据库 | 只读 SQL（SELECT/PRAGMA/EXPLAIN）+ 一键在线备份到 `data/` |

### 实时发放

邮件写库后立刻给在线会话推 `ReceiveMailNotice`(1128)，直接入包推 `PackNotice`(1400)，
**玩家不用重登就能看到**。离线玩家照常写库，下次登录时客户端自己拉。

### 自定义发放

选目标（指定 UID / 全部在线 / 全部玩家）+ 方式（邮件可领取 / 直接入包）+ 物品列表
（每行 `item_id 数量`），点「立即发放」。

### 自动发放

规则存在 `data/auto_grant.json`，改完立即生效（不用重启）：

| 触发器 | 什么时候跑 | 默认去重 |
|---|---|---|
| 新号注册 | `init_player()` 建档末尾 | 仅一次 |
| 每次登录 | 登录完成（`logged_in` 置位后） | 每天一次 |
| 每日定时 | 后台线程每分钟检查，到 `daily_time` 跑一次 | 每天一次（全局只跑一次） |

每条规则可选：方式（邮件/直接入包）、去重（仅一次 / 每天一次 / 每次都发）、
标题/内容/发件人/有效天数、物品列表。每日规则还能选目标是「全部玩家」还是「仅在线」。

去重记录在 `auto_grant_log(rule_id, player_id, day)`，`player_id=0` 是「这条规则今天已跑过」的全局标记。
「试发」按钮会无视去重日志对全部玩家跑一遍，方便调试。

说明：

- 后台挂在主 app 的 `/admin`，和游戏服务端同进程、共用数据库连接，所以看到的是实时数据。
- 配置页里标「需重启」的项（端口、`RES_URL`、`IN_MEMORY`）改了要重启进程才生效。
- 别把 `/admin` 暴露到公网；需要远程管理建议走 SSH 隧道或反代加一层认证。

## 常用环境变量

| 变量 | 作用 |
|---|---|
| `OFPS_ADMIN_TOKEN` | WebUI 管理后台 token（不设则自动生成到 `data/admin_token.txt`） |
| `OFPS_ALLOW_GUEST=1` | 放开游客登录（默认拒绝，安卓「切换账号」靠它退回账号表单） |
| `OFPS_DLL` | `client-tools/py/dis_annot.py` / `xref.py` 要分析的 `GameAssembly.dll` |
| `OFPS_DUMP` | il2cpp dump 目录（含 `rva_map.pkl` / `slot_map.pkl` / `stringliteral.json`） |
| `OFPS_GAME_DIR` | 原版游戏目录（`build_runtime3.py` / `patch_pc_metadata.py --restore`） |
| `OFPS_RUNTIME_DIR` | `build_runtime3.py` 输出的硬链接农场目录 |
| `OFPS_PATCH_INITCONFIG` | `android-tools/build_private_apk.py` 用的 `patch_initconfig.py` 路径 |

## 已知问题

- PC 设置菜单里的「退出登陆」按钮还没接上（按钮实际调的委托未定位）。
- 安卓 QuickSDK 表单在客户端就限制了只能输字母数字，**中文账号只能在 PC 注册/登录**。
- 密码是客户端算的 MD5、无盐。
- `/ofps/accounts` 会列出库内全部账号，建议加鉴权。
- 每日定时发放用的是服务器本地时间，且依赖进程一直开着；进程重启后当天没跑过的规则会在下一个整分补跑。

## 许可

沿用上游 LICENSE。

## 致谢

- **[byzp/of-ps](https://github.com/byzp/of-ps)** —— 本项目的基础。服务端骨架、协议定义、handlers、网络层全部来自上游，
  本 Fork 只在其上做了「客户端接入方式」与「登录/账号体系」的定制，未改动协议层与 handlers，
  以便后续能继续同步上游的修复。
- **[qinfyy/OverFieldPS](https://github.com/qinfyy/OverFieldPS)** —— 上游致谢的项目，本 Fork 同样受惠。
- **[BanterSR/Lolo](https://github.com/BanterSR/Lolo)** —— 上游致谢的项目（客户端包版本与资源版本的映射参考）。
- **《开放空间 / Overfield》** —— 没有这款游戏就没有这个项目。游戏已关停，本项目仅用于学习与私服研究，
  不提供任何官方资源、不用于任何商业用途；仓库内不包含游戏本体、APK、资源包、证书私钥或任何官方数据。
- 感谢所有为 il2cpp 逆向、YooAsset 热更、QuickSDK 协议分析提供公开资料的社区与工具作者
  （Il2CppDumper、Frida、Capstone、keystone 等）。

