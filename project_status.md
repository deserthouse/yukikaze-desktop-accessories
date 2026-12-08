# YUKIKAZE 桌面配件重制 — 当前状态

唯一状态入口；原地更新，历史看 git。最近更新：2026-12-09。

## 一句话

《戦闘妖精雪風デスクトップアクセサリー》(2003) 的方案 B 原生重制：框架、构建、测试台与第一个模块
（模拟时钟 ×4）已打通并验收；其余 6 类 13 个配件待做。

## 已拍板的决定

| 决定 | 内容 | 依据 |
|---|---|---|
| 路线 | 方案 B：Win32 C/C++ 全量重写，素材 100% 复用原版 | 用户 2026-12-09 拍板 |
| 多语言 | 日 / 简中 / 英，单 EXE，文案进生成的 UTF-16 表（无 .mui） | 用户要求"至少中英" |
| MAILCHECK | SChannel：POP3S 995 / IMAPS 993 / STARTTLS，凭据走凭据库，非阻塞线程 | 用户要求"现代 TLS" |
| 工具链 | 仅用本机现有 CodeBlocks MinGW GCC 4.9.2 (32 位)，经 8.3 短路径 | `tools/build.py --probe` 45 项通过 |
| 原版行为 | 不原生运行原版；用 Unicorn 解释执行 + API 打桩录制（`tools/emu.py`） | 原生运行未获授权 |

## 架构

```
Yukikaze.exe  (src/main.cpp)  --accessory <name>  一进程一配件，单实例互斥 Local\Yukikaze.Desktop.<name>
 ├─ src/app/        框架：命令行/缩放/时钟(app)、i18n、settings(UTF-16 INI)、gdi(预乘表面+重采样+GDI 画布)、
 │                  dialog(内存 DLGTEMPLATEEX)、tray、sprite_window(分层精灵窗口：拖动/DPI/托盘/菜单位置)
 ├─ src/accessories/ 配件：accessories(注册表) · analog + analog_hands + clock_settings(已) · 其余待做
 ├─ src/i18n/       strings_{ja,zh,en}.txt -> gen_strings.py -> strings_gen.*（不入库）
 └─ src/res/        manifest(PerMonitorV2, comctl32 v6) · yukikaze.rc · 导出素材(不入库，构建时现导)
```

设置：`--settings-dir` > EXE 同目录已有 `yukikaze.ini`（便携）> `%APPDATA%\YukikazeDesktop\`。

## 模块进度

| 配件 | 原版文件 | 实现 | 控制台/数据验证 | 私有桌面截图 | 真实桌面 |
|---|---|---|---|---|---|
| 指针时钟 ×4 | CLOCK/ANALOG0–3.EXE | ✅ | ✅ 完整角度域 3360 条 0 不符 | ✅ 3 缩放 / 12 时刻 / 对话框与菜单三语 | ⏸ 未做 |
| 数字时钟 ×4 | CLOCK/DIGITAL0–3.EXE | ⏳ | | | |
| 日历 ×2 | CALENDAR/CALENDAR1–2.EXE | ⏳ | | | |
| 计算器 ×2 | CALCULATOR/CALCULATOR1–2.EXE | ⏳ | | | |
| 相架 ×2 | PHOTOSTAND/PHOTOSTAND1–2.EXE | ⏳ | | | |
| 吉祥物 | MASCOT/MASCOT.EXE | ⏳ | | | |
| 邮件检查器 | MAILCHECK/MAILCHECK.EXE | ⏳ | | | |
| 启动器 | LAUNCHER.EXE | ⏳ | | | |

图例：✅ 完成并验证 ⏳ 未开始 ⏸ 待办。

## 用户问题的答复（LAUNCHER 缺失按钮）

压缩包内**没有**壁纸设置、滑块拼图、旋转拼图三个按钮对应的程序与素材。它们只在安装清单
`DATA1.HDR` 里有记录：`wallpaper\wallpaper.exe`、`puzzle\slide.exe`、`puzzle\round.exe`、
`puzzle\wave\*.wav`，以及壁纸 129 个文件（壁紙01–32，640/800/1024/1280 四种分辨率）等，共 161 个文件约
308 MiB；`DATA1.CAB` 只有 InstallShield 引擎，`DATA2.CAB` 是 512 字节空包头，`PROTECT\*` 是均匀随机填充
（CD 体积校验用）。即这些内容当年只在原版 CD 上。处理方式待定：保留按钮但禁用并提示"未安装"，或由用户
提供图片后重建壁纸/拼图。证据脚本：`tools/audit_missing_and_inx.py`。

## 测试与验证边界

- **控制台**：`tools/test.py` → `emu.selftest`（记录器阳性对照 15 项：控制字 0x27F、原版 `__ftol`、
  stdcall 栈平衡、翻译块缓存、指针几何对独立转写）、`golden.analog_hands`（C++ 对原版录制向量）。
- **截图**：`tests/harness/shoot.py` 在私有桌面启动程序，取程序 `--dump` 的合成帧（含 alpha）与
  PrintWindow 抓的对话框；菜单在私有桌面无法弹出，改由 `--show menu` 导出条目。**这不等于 DWM 最终
  呈现**，交付前必须做一次真实桌面抽检（尚未做）。
- **未验证**：真实桌面外观、拖动/托盘/置顶/响铃等交互、原版程序动态基线（未获授权）。

## 踩过的坑（改相关代码前必读）

- Unicorn 起始 FPU 控制字是 0（24 位精度），不改成 MSVC 的 `0x27F` 则所有乘积被舍成单精度。
- Unicorn 按地址缓存翻译块：覆盖同地址代码后必须 `ctl_remove_cache`，否则跑旧块。
- 重采样：负的过冲值经 `uint32_t` 钳位变 255（品红/绿边）；预乘像素必须 `颜色 ≤ alpha`。
- `STARTUPINFO.lpDesktop` 在本沙箱不生效；`WM_PRINTCLIENT` 跨进程传 HDC 无效（GDI 句柄按进程隔离），
  截图只能 PrintWindow 或程序自 dump；私有桌面开菜单要 `DESKTOP_CREATEMENU`。
- 这台 2014 版 MinGW 头缺：`WM_DPICHANGED`、`NIF_SHOWTIP`、`NIN_SELECT`、`MUI_LANGUAGE_NAME`、
  `GetTickCount64`、`GetUserPreferredUILanguages`、`SetThreadUILanguage`（已在 `src/win_compat.*` 补齐）。
- `SSPI InitializeSecurityContextW` 的 `pfContextAttr` 传 NULL 在本机 sspicli 内访问违例，必须给非空指针。

## 遗留物（需用户确认后清理）

- 通知区"幽灵"空图标：调试早期多次让程序落到真实桌面并被结束，约 7 个，鼠标划过即消失。
- `tests/_scratch/`：一次性调试脚本（已忽略）；`build/`、`tests/out/`：构建与截图输出（已忽略）。

## 待办（按序）

1. 数字时钟 ×4（共用 `clock_settings`）→ 日历 ×2 → 计算器 ×2 → 相架 ×2 → 吉祥物 → 邮件检查器(TLS) → 启动器。
2. 每个模块：原版行为录制 → 实现 → 控制台对拍 → 私有桌面截图三语 → 原子提交。
3. 真实桌面抽检；README / CHANGELOG / 许可与 AI 使用声明；版本 2.0.0。
