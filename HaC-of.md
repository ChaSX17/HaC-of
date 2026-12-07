# HaC-of —— of-ps 的私服定制 Fork

> 上游：`byzp/of-ps`（`https://github.com/byzp/of-ps`）
> 本 Fork：`HaC-of`（本仓库根目录）
> 整理时间：2026-12-07

上游 of-ps 是个「能连上去」的服务端骨架：登录、场景、移动、聊天、好友这些通了，
但**它假设客户端已经被改过**（客户端里写死了私服地址），而且登录链路是 QuickSDK 的
占位实现。本 Fork 在不破坏上游结构的前提下，把它改成**「原版客户端 + DNS 劫持」就能玩的私服**。

---

## 一、相对上游改了什么

### 1.1 改动的文件（7 个 py + 2 个资源）

> 仓库**只发布源码**：游戏资源（`resources/data` 等）按上游说明从 releases 下载，
> 证书（`resources/certs`）自行生成，il2cpp dump / APK / 存档 / 日志都不随仓库发布。

| 文件 | 改动 |
|---|---|
| `config.py` | 新增 `HTTPS_ENABLED / HTTPS_PORT / HTTPS_CERT / HTTPS_KEY / HTTPS_MODE`；新增 `NEW_PLAYER_LEVEL / NEW_PLAYER_EXP / NEW_PLAYER_BIRTHDAY / NEW_PLAYER_WELCOME_MAIL`；末尾套用 `data/admin_config.json` 覆盖 |
| `main.py` | 多起一个 443 HTTPS 监听线程 |
| `http_server/server.py` | 443 监听、`/static` 挂载、`/sdkpc` 前缀剥离中间件、`/ofps/accounts`、`/api/login` 新账号校验、`/api/register`、`/loginCancel.html`；末尾挂载 `/admin` |
| `http_server/admin.py` | **新增：WebUI 管理后台**（概览/玩家/账号/游客/配置/日志/数据库） |
| `http_server/quick_sdk.py` | `login_by_name` 加新账号校验 + 中文报错 |
| `http_server/quick_sdk_base.py` | 游客识别 + `guest_blocklist` 黑名单 |
| `utils/db.py` | `register_sdk_user` / `sdk_account_error` / `sdk_account_known` / `RESERVED_ACCOUNTS`；`init_player` 改用可配置等级/经验/生日、欢迎邮件可关 |
| `utils/db_schema.py` | `players.birthday` 默认值 `'1992-02-25'` → `''` |
| `resources/webstatic/oauth.html` | **自写的登录页**（上游没有） |
| `resources/webstatic/admin/index.html` | **自写的 WebUI 后台页面**（单文件，无构建依赖） |
| `resources/webstatic/static/site/css/open_common.css` | 从 PCSDKUI webview 缓存里挖出来的官方登录页样式（**已不再引用，未随仓库发布**） |
| `resources/certs/{ca.crt,ca.key,srv.crt,srv.key}` | 自签 CA + 服务器证书（SAN 覆盖 `sdkapi-of.inutan.com` / `*.inutan.com`）——**仓库不含，需自行生成**，见 `docs/certs.md` |

### 1.2 核心能力

| 能力 | 上游 | HaC-of |
|---|---|---|
| 客户端怎么找到私服 | 要改客户端文件 | **hosts + 443 劫持**，客户端文件不动（只补一处 IFix 逻辑） |
| 登录页 | 无（占位） | 自写中文登录页，支持账号 / 游戏内昵称 / UID |
| 注册 | 无 | **登录框里直接注册**（注册即登录，uid == player_id） |
| 账号字符集 | — | **不限制**：中日文、特殊符号、emoji、空格都允许 |
| 安卓「切换账号」 | 走游客登录 | **服务端拒绝游客**，SDK 退回账号表单 |
| 存档 | 内存 | 文件库（`IN_MEMORY=False`），进程被强杀不丢档 |
| 新号初始 | 固定 Lv.50 / exp 200 / 生日写死 / 发欢迎邮件 | 全部可配置，默认 Lv.1 / exp 0 / 无生日 / 不发邮件 |
| 远程管理 | 无 | **WebUI 后台**（`/admin`，token 鉴权） |

---

## 二、部署

### 2.1 依赖

上游要求的东西照旧（`protoc` 编译 `proto/net.proto`、Python 依赖）。
本 Fork 额外需要：

```bash
pip install uvicorn fastapi pycryptodome      # pycryptodome 用于解 QuickSDK 的 DES
```

### 2.2 启动

```bash
python main.py
```

会同时监听：

| 端口 | 用途 |
|---|---|
| `21000` (HTTP) | 常规接口、`/Resources` 热更资源、`/api/login` 登录页 |
| `443` (HTTPS) | **官方域名劫持**：`https://sdkapi-of.inutan.com/...` 走这里 |
| `11033` (TCP) | 游戏网关 |

### 2.3 客户端要做什么

**PC**（以 `client-tools/py/build_runtime3.py` 建的硬链接农场为例）：

1. `hosts` 加 `127.0.0.1 sdkapi-of.inutan.com`（局域网把 `127.0.0.1` 换成私服 IP）
2. 生成证书并装 CA（一次性，管理员）——仓库不含证书，命令见 `docs/certs.md`：
   ```
   certutil -addstore -f Root resources\certs\ca.crt
   ```
3. `GameAssembly.dll` 打补丁（见 3.1）
4. 窗口管家（可选，但推荐）：
   ```
   client-tools\pcsdkui\ofps_window_keeper.exe   # 需先用 csc 编译
   ```

**安卓**（`android/mod/base_v20_signed.apk`）：APK 里已经内置私服地址，直接装。

---

## 三、补丁

### 3.1 PC 端 `GameAssembly.dll`

```bash
python client-tools/patch_pc_login.py \
  --dll <GameAssembly.dll> \
  --no-login-stub --sdk-listener --no-close-button --fix-scene-teardown
```

| 开关 | 作用 | 必需 |
|---|---|---|
| `--no-login-stub` | `QuickSDKImp.login()` 保持原版（走原版 PCSDKUI 登录窗口） | ✅ |
| `--sdk-listener` | 补官方 IFix 补丁缺失的 `onLoginSuccess`：写 `MainSDK.SDKUid/SDKToken/SDKUserName` + 清 `_isLoggingIn` | ✅ |
| `--no-close-button` | 去掉 PCSDKUI 自带的圆形 X（登录页里有自己的） | 建议 |
| `--fix-scene-teardown` | 修场景卸载崩溃 | 建议 |
| `--tap-login-to-account` | `tapLogin()` → `login()` | 可选 |
| `--switch-in-place` | 游戏内「退出登陆」相关（当前不触发） | 否 |
| `--force-sdk-login` | ❌ **别用**，会丢「登录完成」回调 | 否 |

**为什么必须补 IFix 逻辑**：官方包里 `QuickSDK_cn_win.onLoginSuccess` 是被 IFix 热更补丁替换的，
补丁负责写 `MainSDK.SDKUid`。私服没有那份补丁 → `MainSDK.IsSDKHasLogin` 永远 false →
`UILoginSystem.OnStartGame` 只会 `LoginSDK()` 不会 `OnLoginGateWay()` → 永远进不了游戏。
实测 Frida 钩 `IFix.WrappersManagerImpl.IsPatched`（RVA `0x2B5D860`）：787 次调用只有 2 个 id 返回 true，
**补丁列表几乎是空的**，所以这些逻辑都得手补。

**为什么必须清 `_isLoggingIn`**（`MainSDK` 偏移 `0x31`）：不清的话，游戏后续所有
`QuickSDK_cn_win.LoginSDK()` 都撞 `if (_isLoggingIn) return;`，
日志刷 `QuickSDK_cn_win if (_isLoggingIn)`，登录窗口永远弹不出来。

### 3.2 安卓端

`android/mod/base_v20_signed.apk`（或从 `base_v14_signed.apk` 重打包）：
- `quicksdk.xml` 四个官方域名 → 私服（AES-128-ECB 重加密）
- `data.unity3d` 的 `InitConfigAsset` → 私服（`client-tools/py/patch_initconfig.py`）
- `libil2cpp.so` 只打 `--no-cave`（两个 init 空转）

---

## 四、账号体系

### 4.1 一个登录框搞定登录 + 注册

| 输入 | 行为 |
|---|---|
| 已有账号 + 密码 | 登录 |
| **游戏内昵称** + 密码 | 登录 |
| UID + 密码 | 登录 |
| **全新账号 + 密码** | **注册并登录**，账号 uid == 游戏内 `player_id`，昵称默认 = 账号 |

### 4.2 账号规则（`utils/db.py: sdk_account_error()`）

**不限制字符集**——中日文、特殊符号、emoji、空格都允许。只拦：

| 规则 | 说明 |
|---|---|
| 长度 1~32 | 超过拒绝 |
| 控制字符 | 换行/制表 |
| 保留字 | `admin/root/gm/system/ofps/nekotan/tap/taptap/quicksdk/test/guest/客服/官方` |
| 纯数字且撞已有 UID | 拒绝（否则登录会串到那个角色） |

### 4.3 接口

| 接口 | 用途 |
|---|---|
| `POST /api/login` | PC 登录页（`{username,password}` → `{success,successUrl}`） |
| `POST /api/register` | 显式注册 API（UI 已删，留作 API） |
| `POST /v1/user/loginByName` | 安卓 QuickSDK 表单（密码是客户端算的 MD5） |
| `POST /v2/users/checkLogin` | QuickSDK 基座校验（游客拦截在这里） |
| `GET /loginSuccess.html` / `/loginCancel.html` | PCSDKUI 拦下的跳转目标 |
| `GET /ofps/accounts` | 列库内账号（自写账号选择器用；⚠️ 会暴露全部账号，建议加鉴权） |
| `GET /static/...` | 静态资源（官方登录页 CSS） |

---

## 五、游客拦截（安卓「切换账号」）

### 5.1 现象

安卓登录界面那个「自动登录中N秒 / 切换账号」点了之后不回到账号表单，
直接以**游客身份**进游戏（`ofps_quicksdk.log`：`checkLogin uid=9000001 user_name=100003`）。

### 5.2 排查中被推翻的三个假设

1. ❌ 不是 `QuickSDKImp.tapLogin()` —— **安卓包压根没这个方法**（PC 有，RVA `0x1194C20`）
2. ❌ 不是游戏 UI 的按钮 —— `UI_Login_ViewAPI` 只有
   `Set_Login_ButtonStartGame / ButtonNotice / ButtonUserCenter / ButtonUserAgreement /
   Scanner_ButtonNotice / ButtonPrivacy / ButtonKefu`，**没有「切换账号」**
3. ❌ 不是 IFix 补丁缺失 —— 补丁列表几乎是空的（见 3.1），但那不是这个现象的原因

### 5.3 真因与判据

那是 **QuickSDK Java 层的签名自动登录（游客）**。`json_data` 字段：

| | 字段数 | 特征字段 |
|---|---|---|
| 缓存 token 自动登录 | 5 | `channel_code/product_v/token/uid/user_name` |
| **账号表单登录** | 33 | `sign_sha1 / certificates / signIssuer / check_time / session_id / androidid` … |
| **游客** | 33 | **与账号表单完全一样** |

⚠️ 所以**光看字段不够**（第一版把 `100002` 误拒了）。最终是三层判据
（`http_server/quick_sdk_base.py: check_login`）：

1. 命中 `guest_blocklist` 表 → 拒绝
2. 不在黑名单、但 `users` 里没这个 `(uid, user_name)` → 拉黑 + 拒绝
3. 不在黑名单、库里有账号 → 放行

（第二版只查「库里有没有」也被绕过：游客流程自己会调 `/v1/user/loginByName`，
服务端给它自动建号/认领密码，之后它跟真账号一样 —— 实测 `100002 -> uid 1011012`，token 也一致。
所以 `guest_blocklist` 表是必需的。）

拒绝时返回 `_fail(40010, ...)`，**实测 QuickSDK 收到失败会退回账号登录表单** ✅。

放开游客：`OFPS_ALLOW_GUEST=1` 启动。

---

## 六、登录页与登录窗口

### 6.1 登录页（`resources/webstatic/oauth.html`）

- 透明底 + 白色方角卡片，NEKOTAN logo，`手机号登录 | 账号登陆` 双 Tab
- 灰色填充输入框、方框协议勾选、青色方角「登录」按钮、右上角 X
- **自动登录卡片**：记住过账号密码就 3 秒倒计时自动登录，带「切换账号」
- 两个卡片各有一个状态区（早期版本只有表单有，自动登录失败时用户看不到任何提示）
- 官方样式参考：`resources/webstatic/static/site/css/open_common.css`
  （从 `PCSDK_release/cache/Cache/f_000014` 挖出来的 `gameyttest.quickapi.net` 官方登录页 CSS）

### 6.2 登录窗口（`client-tools/pcsdkui/ofps_window_keeper.cs`）

PCSDKUI 的窗口有三个坑：

| 坑 | 表现 |
|---|---|
| `w_left/w_top/w_width/w_height` 是过期值 | 登录窗口会漂到游戏窗口外 |
| 实际只开 334×347 | 把页面下半截的「登录」按钮裁掉 |
| 透明底 | 页面不给背景就透出游戏画面 |

管家做三件事：放大到至少 470×400、居中并夹在游戏窗口内、保持置顶。

**Z 序只能用 `HWND_TOPMOST`**（另外三种都试过）：

| 做法 | 结果 |
|---|---|
| `GWL_HWNDPARENT` 挂 owner 到游戏窗口 | Qt 窗口**直接消失** |
| `SetWindowPos(HWND_TOP)` 抬窗 | PrintWindow 能抓到内容，但**屏幕上不画** |
| 前台联动 TOPMOST（游戏在前台才置顶） | 同样不显示 |

### 6.3 webview 的坑

PCSDKUI 的 webview `window.innerWidth / clientWidth` **恒为 0×0**（dpr=1.5），
所以页面里**百分比宽度、`margin:auto` 居中、`100vh` 全都不可靠**；
而且 **webview 不跟随窗口缩放**（也不是原生子窗口，外部改不了）。
→ 页面只能写**固定像素 + 左对齐**。

---

## 七、已知问题 / 未完成

| 项 | 状态 |
|---|---|
| **游戏内「退出登陆」按钮**（PC 设置菜单） | ❌ 按钮实际调的委托没定位到；它**不走** `NetworkSystem.BackToLoginScene(bool)` → `SDKHandler.LogOut()`。`--switch-in-place` 的两个补丁当前不触发 |
| 安卓中文账号 | ❌ QuickSDK 表单在客户端就限制了只能输字母数字；中文账号只能在 PC 注册/登录。要放开得改 APK（dex/layout → 重打包 → 重签） |
| 游客黑名单 | 第一次判定为游客就永久拉黑；换了设备/重装后 SDK 可能生成新游客身份，会再拉黑一条 |
| 密码存储 | 客户端算的 MD5，**无盐**。私服场景可接受，介意的话要改成服务端加盐 sha256（需兼容旧数据） |
| `/ofps/accounts` | 会列出库内全部账号，建议加鉴权或只留 fallback |

---

## 八、关键 RVA（PC `GameAssembly.dll`，来自 `OFPS_DUMP` 指向的 il2cpp dump 目录）

| 方法 | RVA |
|---|---|
| `QuickSDKImp.login` | `0x1191CB0` |
| `QuickSDKImp.onLoginSuccess(uid,name,token,timeLeft)` | `0x1194F20` |
| `QuickSDKImp.CheckStartArgs` | `0x11910D0` |
| `QuickSDKImp.tapLogin` | `0x1194C20` |
| `QuickSDKImp.logout` | `0x1195910` |
| `QuickSDK_cn_win.LoginSDK` | `0x185A260` |
| `QuickSDK_cn_win.LogoutSDK` | `0x185A7A0` |
| `QuickSDK_cn_win.onLogoutSuccess` | `0x185A840` |
| `QuickSDK_cn_win.onLoginSuccess`（IFix 替换） | `0x185A330` |
| `SDKHandler.LoginSDK` | `0x25AD280` |
| `SDKHandler.LogOut` | `0x25ADB90` |
| `SDKHandler.BackToLoginScene` | `0x25AF7E0` |
| `NetworkSystem.BackToLoginScene(bool)` | `0x1932E00` |
| `UILoginSystem.OnStartGame` | `0x1C13C80` |
| `FIMSpace.Optimizers_CullingContainer.MoveStackOptimizerToFreeSlot` | `0x84D840` |
| `IFix.WrappersManagerImpl.IsPatched` | `0x2B5D860` |
| `quicksdk.Util.GetPipeName` | `0x119B330` |

字段偏移：`MainSDK.SDKUid@0x38 / SDKToken@0x40 / SDKUserName@0x50 / _isLoggingIn@0x31`；
`UserInfo.uid@0x20 / userName@0x28 / token@0x30 / timeLeft@0x38`。

⚠️ `dump.cs` 里每条方法的 `Offset:` 与真实文件偏移**差 0x360**，要用 `rva_to_off()` 换算。

---

## 九、配套工具（`client-tools/` 与 `android-tools/`）

| 路径 | 用途 |
|---|---|
| `client-tools/patch_pc_login.py` | PC `GameAssembly.dll` 补丁（7 个开关） |
| `client-tools/patch_pc_metadata.py` | 改 `global-metadata.dat` 里的 SDK baseUrl（同长度替换） |
| `client-tools/py/dis_annot.py` | **带注解的反汇编器**（`rva_map.pkl` / `slot_map.pkl` / `stringliteral.json` 三表合一） |
| `client-tools/py/xref.py` | 查「谁引用了这个地址」 |
| `client-tools/py/patch_initconfig.py` | 按字段改写 `InitConfigAsset`（安卓/PC 通用） |
| `client-tools/py/build_runtime3.py` | 建免 Frida 客户端的硬链接农场 |
| `client-tools/pcsdkui/ofps_window_keeper.cs` | 登录窗口管家 |
| `client-tools/pcsdkui/ofps_pipe_send.cs` | 直接往游戏命名管道发 JSON（调试用） |
| `client-tools/diag_login.js` / `diag_ifix.js` | Frida 诊断脚本 |

---

## 十、上游 vs Fork 的取舍说明

- **没改上游的协议层/handlers/网络层**，全部改动集中在「客户端怎么找到我们」+「登录/账号」。
  这样以后同步上游的 handler 修复不会冲突。
- **没引入 CA/证书校验的强依赖**：`HTTPS_ENABLED=False` 就能退回纯 HTTP（客户端改 metadata baseUrl 指向私服）。
  两条路都留着——443 劫持是「零改客户端」方案，metadata 补丁是「零证书」方案。
- **没动 `VERIFY_TOKEN=False` / `SKIP_QUESTS=True` / `IN_MEMORY=False`** 这些私服开关（都是上游本来就有的）。

---

## 十一、新号初始化（去掉了上游写死的三项）

上游 `utils/db.py: init_player()` 给新号写死了三样东西，HaC-of 全部改成可配置：

| 项 | 上游 | HaC-of 默认 | 配置项 |
|---|---|---|---|
| 等级 | `50`（配合 `SKIP_QUESTS`） | `1` | `Config.NEW_PLAYER_LEVEL` |
| 经验 | `200` | `0` | `Config.NEW_PLAYER_EXP` |
| 生日 | `'1992-02-25'`（写在 `db_schema.py` 的列默认值里） | `''` | `Config.NEW_PLAYER_BIRTHDAY` |
| 欢迎邮件 | 必发，附件 `item_id=108 × 1488891` | 不发 | `Config.NEW_PLAYER_WELCOME_MAIL` |

实现要点：

- `init_player()` 的 `INSERT` 显式带上 `birthday` 列，不再吃 schema 默认值；
  `utils/db_schema.py` 的默认值也一并改成 `''`，两条路都堵住。
- 等级/经验不再看 `Config.SKIP_QUESTS`，直接读 `NEW_PLAYER_LEVEL / NEW_PLAYER_EXP`。
  `SKIP_QUESTS` 仍然控制「跳过任务 + 客户端新手引导」，两者解耦。
- 欢迎邮件整段包在 `if Config.NEW_PLAYER_WELCOME_MAIL:` 里，**但保留了它后面的
  `tutorial_state.complete_all(player_id)`**——那个是教程状态，跟邮件无关，不能一起删。
- 四项都能在 WebUI「配置」页在线改。

> 注意：上游的 `Config.NEW_PLAYER_MAIL_REWARDS`（三封「预约奖励」邮件）**本来就没接**，
> 全仓库搜不到引用，是死配置；真正会发信的只有 `init_player` 里那一封。

---

## 十二、WebUI 管理后台

### 12.1 结构

```
http_server/admin.py                     FastAPI router，prefix=/admin
resources/webstatic/admin/index.html     单文件前端（原生 JS，无构建依赖）
data/admin_token.txt                     自动生成的 token（已 .gitignore）
data/admin_config.json                   WebUI 改过的配置（已 .gitignore）
```

`http_server/server.py` 在**所有游戏路由注册完之后**才调 `admin.register(app)`，
避免 `/admin` 抢占已有路由。`register()` 里会先 `apply_overrides()`，
把 `data/admin_config.json` 灌进 `Config`——所以 WebUI 改配置既能立即生效，重启也还在。

### 12.2 鉴权

- `OFPS_ADMIN_TOKEN` 环境变量优先；否则读/生成 `data/admin_token.txt`。
- 每个 `/admin/api/*` 都挂 `require_token`，用 `secrets.compare_digest` 比对，认
  `X-Admin-Token` 头或 `?token=` 查询参数。
- 前端把 token 存在 `localStorage`；也支持 `/admin?token=xxx#players` 直接进，
  进入后立刻 `history.replaceState` 把 token 从地址栏擦掉。

### 12.3 页面与接口

| 页面 | 接口 |
|---|---|
| 概览 | `GET /admin/api/overview` |
| 玩家 | `GET /admin/api/players` · `GET /admin/api/players/{id}` · `POST .../update` · `DELETE .../{id}` · `GET/POST .../items` · `POST .../mail` |
| 账号 | `GET /admin/api/users` · `POST /admin/api/users/{uid}/password` · `DELETE /admin/api/users/{uid}` |
| 游客黑名单 | `GET /admin/api/guests` · `DELETE /admin/api/guests` |
| 配置 | `GET/POST /admin/api/config` |
| 日志 | `GET /admin/api/logs/{stdout\|quicksdk}` |
| 数据库 | `POST /admin/api/sql`（只读）· `POST /admin/api/backup` |

### 12.4 几个实现上的坑

- **不能用 `db.execute()` 取列名**：`utils/db.py` 的 `db_warp.execute()` 返回自定义的
  `db_result`（只有 `fetchone/fetchall/rowcount`），已经脱离游标，拿不到 `.description`。
  后台改成在 `db_warp._rw_lock` 内直接用 `_conn.execute()` 取 `cur.description`，
  锁语义不变。
- **BLOB 列不能直接进 JSON**：`players` 表有 blob 列，`SELECT *` 会让 FastAPI 抛
  `UnicodeDecodeError`。`_cell()` 把 bytes 先试 UTF-8 解码，失败就返回 `<blob N bytes>`。
- **库大小不能看文件**：`IN_MEMORY=False` 时数据主要在内存，落盘文件可能只有几 KB。
  改用 `PRAGMA page_count × page_size` 算真实占用。
- **`guest_blocklist` 表是懒建的**（`quick_sdk_base._guest_db()` 首次遇到游客才建），
  全新库里不存在，后台会先 `CREATE TABLE IF NOT EXISTS` 再查。
- **未知 `item_id`**：`pb_create.make_item()` 在物品表里找不到时会返回**空 list**
  （`is_all` 分支的返回值），不是抛异常——所以要显式判 `isinstance(detail, list)`，
  否则会 500。
- **删除玩家**会遍历所有含 `player_id` 列的表逐个删；`players` 表有
  `ON DELETE CASCADE`，所以实际删掉的行数会比统计的少，属正常。

### 12.5 顺带修掉的 bug

`POST /api/register` 一直是 500：账号校验从 `server.py` 迁到 `utils/db.py: sdk_account_error()`
时，`_ACCOUNT_RE` 的定义被删了，但 `if not _ACCOUNT_RE.fullmatch(account):` 这行调用还留着。
已删除该行（`sdk_account_error()` 已覆盖长度/控制字符/保留字/UID 冲突全部规则）。

---

## 十三、发放中心（实时 + 自定义 + 自动）

### 13.1 新增文件与改动

| 文件 | 作用 |
|---|---|
| `utils/grant.py` | **新增**：发放中心（实时推送 / 批量发放 / 规则引擎 / 每日调度线程） |
| `utils/db.py` | `init_player()` 末尾调 `grant.run_rules("register", player_id)` |
| `handlers/PlayerMainData.py` | `session.logged_in = True` 之后调 `grant.run_rules("login", ...)` |
| `http_server/admin.py` | `/api/grant/*`（自定义发放 + 规则 CRUD + 试发 + 日志）；`register()` 里起调度线程 |
| `resources/webstatic/admin/index.html` | 新增「发放」页（自定义 / 自动两个标签） |

两个 hook 都用**延迟导入 + try/except**：`utils.grant` 也要用 `utils.db`，顶部 import 会成环；
发放失败不该挡住建档和登录。

### 13.2 实时推送

| 方式 | 写库 | 推送 |
|---|---|---|
| 邮件 | `db.set_mail()` | `ReceiveMailNotice`(1128)，`status=OK` + `mail=MailBriefData` |
| 直接入包 | `item_mgr.grant_single_item(..., pack_notice=pack)` | `PackNotice`(1400) |

- 都用 `packet_id=0`（通知包不带请求号）。
- 找会话用 `server.scene_data.get_verified_sessions()` 按 `player_id` 过滤；
  推送失败只记 warning，不影响写库。
- 直接入包走 `item_mgr` 的**官方发放入口**：可堆叠物品合并数量，武器/映像/防具等实例类
  自动分配 `instance_id` 落库——不能自己拼 `ItemDetail` 覆盖，否则实例类会写坏。
- 离线玩家没有会话，`pushed=0`，数据照样进库，下次登录客户端自己拉。

### 13.3 规则引擎

规则存 `data/auto_grant.json`（数组），`normalize_rule()` 负责补默认值 + 校验：

| 字段 | 取值 |
|---|---|
| `trigger` | `register` / `login` / `daily` |
| `mode` | `mail` / `bag` |
| `dedup` | `once`（永久一次）/ `daily`（每天一次）/ `always`（每次都发） |
| `items` | `[{"item_id":…, "num":…}]`，`num` 必须 > 0 |
| `daily_time` / `target` | 仅 `daily` 用：`HH:MM` 与 `all` / `online` |

去重表 `auto_grant_log(rule_id, player_id, day, created)`：

- `dedup="once"` → `day=""`（永久一次）
- `dedup="daily"` → `day="YYYY-MM-DD"`
- `player_id=0` → **全局标记**，「这条每日规则今天已经跑过」，防止调度线程每分钟重复跑

各触发器默认去重：`register`→`once`，`login`→`daily`，`daily`→`daily`。

### 13.4 每日调度

`start_scheduler()` 起一个 daemon 线程，每 60 秒调 `daily_tick()`：

1. 筛出 `trigger=daily` 且启用的规则；
2. 当前 `HH:MM` 还没到 `daily_time` 就跳过；
3. 查全局标记，今天跑过就跳过；
4. 解析目标（全部玩家 / 仅在线），逐个 `grant_one()` 并写日志；
5. 写全局标记 + `db.save()`。

调度线程在 `admin.register()` 里启动（进程内只起一次，`_scheduler_lock` 保护）。
启动提示用 `print` 而不是 `logger.info`——挂载发生在日志系统配好之前，INFO 会被吞掉。

### 13.5 实测结果

| 验证 | 结果 |
|---|---|
| 实时邮件推送（假会话） | 会话收到 `(1128, packet_id=0, ReceiveMailNotice)` ✓ |
| 注册自动发放 | 新号 uid=1000002 收到规则邮件，附件 `11×500 + 116×3` ✓ |
| 去重 | `run_rules` 第二次返回 0 ✓ |
| 自定义发放 | 指定 UID / 全部玩家 × 邮件 / 入包，均 `ok=1` ✓ |
| 每日调度 | 第 1 次发 2 人、第 2 次 0；`daily_time` 未到不发；`target=online` 无会话发 0 ✓ |
| 规则 CRUD | 建/改/删/试发全部正常；非法 `trigger`、`num=0` 返回 400 ✓ |

> 顺带验证到：调度线程在跑起来的服务里确实生效——把规则文件写进去后，
> 服务端的 scheduler 自己捡起来发了邮件并写了全局标记。

### 13.6 注意事项

- 规则文件 `data/auto_grant.json` 是**全进程共享**的，别在多个进程里各写一份。
- 每日发放用的是**服务器本地时间**；进程重启后，当天没跑过的规则会在下一个整分补跑。
- `dedup="always"` 不查也不写日志，登录触发器用这个会在每次登录都发，注意别刷屏。
- 物品表里没有的 `item_id` 会在 `grant_one()` 抛异常；批量发放时单个失败不影响其它玩家，
  失败明细在返回值的 `failed` 里。
