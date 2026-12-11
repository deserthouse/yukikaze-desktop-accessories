<div align="center">

[简体中文](README.md) · [English](README.en.md)

<img src="docs/img/logo.png" width="150" alt="YUKIKAZE"/>

# YUKIKAZE 桌面配件重制

[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-green.svg)](#-安装使用)
[![Release](https://img.shields.io/github/v/release/deserthouse/yukikaze-desktop-accessories?include_prereleases&color=yellow)](https://github.com/deserthouse/yukikaze-desktop-accessories/releases)

<sub>七类十七个配件 · 原版美术与音效 · 日 / 简中 / 英 · 现代 TLS</sub>

</div>

<br/>

> **YUKIKAZE 桌面配件重制**是 2003 年《戦闘妖精雪風デスクトップアクセサリー》的非官方原生重制：一个 `Yukikaze.exe` 承载全部七类十七个配件，100% 复用原版的位图、图标与音效，界面有日文、简体中文、英文，邮件检查器支持现代 TLS。
>
> 🧩 原版的美术、音效与反汇编清单在配套的 [yukikaze-desktop-accessories-assets](https://github.com/deserthouse/yukikaze-desktop-accessories-assets)。本仓库只有重制的代码——构建时从那里（或从你自己的原版软件）取素材。

## ✨ 项目特性

| 配件 | 数量 | 一句话 |
|---|---|---|
| 启动器 | 1 | 150×58 的面板，十个按钮一按就起对应的配件；在时钟 / 日历 / 计算器 / 相架的按钮上右键选款式 |
| 指针时钟 | 4 | 特大 / 大 / 中 / 小四种，指针角度与原版逐像素一致；有闹铃与"始终置顶"的设置 |
| 数字时钟 | 4 | 四种尺寸，翻页动画与原版逐帧一致 |
| 月历 | 2 | 2000–2099 年，日本法定节假日按当年法律；简中界面是汉字的底板与月牌 |
| 备忘便笺 | 随月历 | 点日期写备忘，存成 UTF-8 文本；旧版便笺文件可从托盘菜单导入 |
| 计算器 | 2 | 两种尺寸；外观与原版逐像素一致，运算按正确做法重写 |
| 相架 | 2 | 两种尺寸、三种边框；BMP / JPEG / PNG / GIF / TIFF，大图等比缩进开口，按 EXIF 转正 |
| 吉祥物 | 1 | 超级西尔芙或梅芙在桌面上飞，飞行与原版逐 tick 一致 |
| 邮件检查器 | 1 | POP3 / IMAP，SSL/TLS 直连与 STARTTLS（TLS 1.3 / 1.2）；有新邮件时飞机掠过；密码存在 Windows 凭据管理器 |

- **三语界面**：日文 / 简体中文 / 英文，默认取系统首选语言，也可以指定
- **现代 Windows**：高 DPI（按显示器缩放）、TLS 1.3、现代图片格式
- **修掉了原版的一批毛病**：数字时钟的设置存不进自己的文件、便笺换月丢内容、计算器的运算错误、月历在 2011 年以后的年份直接销毁窗口、吉祥物换机体泄漏位图
- **外观与行为有对拍基准**：时钟的指针、数字的翻页、月历的格子、计算器的键面、相架的边框、吉祥物与邮件检查器的飞行，都拿原版程序录下来的行为逐像素 / 逐 tick 比对过（见[给开发者](#-给开发者)）

## 📸 效果预览

八个时钟（指针：特大 / 大 / 中 / 小；数字：四种尺寸；150% 缩放）：

<img src="docs/screenshots/clocks.png" width="880" alt="四个指针时钟与四个数字时钟"/>

其余九个配件，简体中文界面：

<img src="docs/screenshots/desk_zh.png" width="880" alt="两个月历与备忘便笺、两个计算器、启动器、两个相架、吉祥物与邮件检查器（简体中文界面）"/>

<details>
<summary>日本語 / English 界面的截图</summary>

<img src="docs/screenshots/desk_ja.png" width="880" alt="The nine accessories with the Japanese interface"/>

<img src="docs/screenshots/desk_en.png" width="880" alt="The nine accessories with the English interface"/>

</details>

三种语言的月历与时钟、邮件检查器的设置对话框（上：日本語，中：简体中文，下：English）：

<img src="docs/screenshots/languages.png" width="440" alt="三种语言的月历与设置对话框"/>

## 🚀 安装使用

**[📥 前往 Releases 下载最新版本](https://github.com/deserthouse/yukikaze-desktop-accessories/releases)**

1. 下载 `Yukikaze-Desktop-Accessories-v2.0.0.zip` 并解压到任意文件夹
2. 运行 `Yukikaze.exe`——这就是启动器，点按钮起各个配件；也可以直接起某一个，例如 `Yukikaze.exe analog2`
3. 不需要安装；删掉文件夹即可。设置在 `%APPDATA%\YukikazeDesktop\`（exe 同目录下放一个 `yukikaze.ini` 则变成便携模式）

> 发行包是一个 32 位、静态链接的 `Yukikaze.exe`，除系统自带的库以外没有运行时依赖，原版美术已内嵌其中。
> 程序没有数字签名，第一次运行时 Windows 可能提示"未知发布者"。

### 使用

- **一个配件一个进程**。同一个配件再启动一次，只会把已经开着的那个提到前面。
- 按住配件的图案拖动就能挪位置；每个配件在通知区有自己的图标，右键出菜单（设置、退出等）。
- **界面语言**：默认取系统首选语言列表里第一个日文 / 中文 / 英文；也可以用 `--lang ja|zh|en` 指定，或在设置文件里写
  `[general] lang=zh`。应用内暂时没有切换语言的菜单。
- **配件名**：`launcher`、`analog0`–`analog3`、`digital0`–`digital3`、`calendar1` / `calendar2`、
  `calculator1` / `calculator2`、`photostand1` / `photostand2`、`mascot`、`mailcheck`。

| 命令行选项 | 作用 |
|---|---|
| `--accessory 名字`（或直接写名字） | 起哪一个配件，默认 `launcher` |
| `--lang ja\|zh\|en` | 界面语言 |
| `--scale N/D` | 固定缩放比例（如 `3/2`）；默认跟随显示器的 DPI |
| `--settings-dir 文件夹` | 设置文件放在哪里 |
| `--time 2026-12-09T12:34:56` | 让时钟 / 月历显示指定的时刻（做测试用） |
| `--log` | 在设置目录里写 `log-<配件>.txt` |
| `--help` | 简要帮助 |

**设置与数据**：设置文件 `yukikaze.ini` 的位置，按顺序取第一个可用的——`--settings-dir` 指定的文件夹 → exe 同目录下已有的
`yukikaze.ini` → `%APPDATA%\YukikazeDesktop\`。月历的备忘在 `<设置目录>\memo\YYYYMM.txt`（UTF-8）。邮件检查器的密码
不在设置文件里，在 Windows 凭据管理器。

## ❓ 常见问题

**启动器右下角的三个按钮是灰的？**
那是原版的"壁纸设置""滑块拼图""旋转拼图"。这三个配件不在发行包里（安装清单里有记录，但文件只在当年的原版 CD 上），
没有重制，所以按钮置灰、点了没有反应。

**邮件检查器连不上 Gmail / Outlook？**
它们不再接受普通密码登录，要在账号设置里生成"应用专用密码"填进去。不支持 OAuth2，也不走代理。

**年份范围？**
月历与年份牌覆盖 2000–2099 年（原版只到 2010 年，之后的年份会直接关掉窗口）。

**旧版的便笺、邮件检查器的旧数据能带过来吗？**
能。旧版 `<yyyy><mm>.dat` 便笺、`mailsave.dat` 都从托盘菜单里的"导入"读取，原文件不改不删。

**和原版哪些地方不一样？**
[更新日志](CHANGELOG.md)列了全部：修掉的毛病、新增的能力，以及有意不抄的原版行为。

## 🔧 给开发者

### 技术细节

| 层 | 说明 |
|---|---|
| 程序 | 一个 `Yukikaze.exe`（Win32 C/C++，`-mwindows`），`--accessory <名字>` 一进程一配件 |
| 工具链 | MinGW GCC 4.9.2（32 位），静态链接；`tools/build.py` 一条命令构建 |
| 素材 | 构建时导出并内嵌为资源；没有原版时从配套素材仓取，逐文件校验 SHA-256 |
| 界面 | 分层窗口（逐像素 alpha），按显示器 DPI 缩放；对话框模板由代码生成，文案在三语字符串表 |
| 邮件 | SChannel（TLS 1.3 / 1.2）、POP3 / IMAP / STARTTLS 会话自写，凭据走 Windows 凭据管理器 |
| 验证 | 原版程序由 Unicorn 解释执行、API 打桩，录下它的绘制与行为作为基准；模型与窗口拿基准逐项对拍 |

### 从源码构建

```
git clone https://github.com/deserthouse/yukikaze-desktop-accessories.git
cd yukikaze-desktop-accessories
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -I -X utf8 tools/build.py        # -> build/bin/Yukikaze.exe
```

需要 **MinGW GCC（32 位）**：本项目用 CodeBlocks 自带的 GCC 4.9.2 构建，别的版本没有试过；装在别处时用环境变量
`YUKIKAZE_MINGW` 指向那个 MinGW 的根目录。

素材有两条来路，构建脚本自己找：

1. **原版软件**解到 `extracted/YUKIKAZE/`（保持目录结构：`LAUNCHER.EXE`、`CLOCK/`、`CALENDAR/`……）。这些文件在整个
   流程里**只被解析，从不执行**。简中界面的月历美术会在构建时用黑体（SimHei）现画，构建机要装这个字体。
2. 或者把配套的素材仓 clone 到与本仓库同级：`git clone https://github.com/deserthouse/yukikaze-desktop-accessories-assets.git`。
   构建逐文件校验它的 `assets.sha256`，不需要原版软件，也不需要黑体。

两条路构建出的 exe 逐字节相同。

### 测试

```
.venv/Scripts/python.exe -I -X utf8 tools/test.py                       # 控制台：记录器自检 + 各模型对录制向量
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py list         # 截图台用例清单
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py calc_exact   # 例：像素级对拍
```

测试需要原版文件和 `unicorn`（已在 `requirements.txt` 里）：对拍基准是用模拟器从原版程序录下来的，原版程序本身不直接
运行。截图台把程序启动在私有桌面上，窗口不会出现在你正在用的桌面上。README 的预览图由 `shoot.py readme_shots` 生成。

### 已知局限

- 没有做过逐项的人工验收：维护者自己试过（2026-12-12），结论是"功能基本正常"；通知区图标与菜单、真实弹出的小提示、声音、导入对话框里点"打开"这几样，自动化只在私有桌面上验到日志一层
- 只在 Windows 11（10.0.28000）上运行过；Windows 10 与多显示器没有实机验证
- 应用内没有切换语言的菜单

详细的取舍、依据与每个配件的要点见 [`project_status.md`](project_status.md)。

<a name="-ai-使用声明"></a>

## 🤖 AI 使用声明

本项目不含任何人类成分。代码、测试与文档的大部分工作由 AI（ZCode / GLM）完成，维护者负责提出需求、确定方案与验收。
凡是"与原版一致"的地方，依据的都是用模拟器从原版程序录下来的行为，不是印象。

## 📄 版权声明

- 原版的位图、图标、音效与字形：《戦闘妖精雪風デスクトップアクセサリー》版权归其权利人（AQUA SYSTEM / BANDAI ビジュアル，
  及《戦闘妖精雪風》的版权方）所有；页面截图系文档目的的引用
- 重制的代码按 MIT 许可发布，全文见 [LICENSE](LICENSE)；**原版素材不在 MIT 之内**
- 本项目为非商业粉丝项目，仅供已拥有原版的用户个人使用
- 《戦闘妖精雪風》及相关名称归其各自所有者所有，本仓库与官方无任何关联
- 如权利方认为本仓库内容侵犯权益，请联系删除

## ⚠️ 免责声明

- 本软件按"现状"（AS IS）提供，不作任何明示或暗示的保证
- 邮件检查器会按你的设置连接邮件服务器，请只在自己的账号上使用
- 因使用本软件导致的任何直接或间接损失，维护者不承担责任
- 使用本软件即表示你已阅读并同意上述条款
