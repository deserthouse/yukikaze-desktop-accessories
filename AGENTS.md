# YUKIKAZE 桌面配件重制 — 项目规范

本文件放长期约束与可执行命令；当前进度与待办只看 `project_status.md`（唯一状态入口）。

## 项目是什么

《戦闘妖精雪風デスクトップアクセサリー》（AQUA SYSTEM / BANDAI ビジュアル，2003，VC6，Shift-JIS）的现代
Windows 原生重制（方案 B，2026-12-09 用户拍板）：`Yukikaze.exe` 一个进程承载一个配件，100% 复用原版
位图/图标/WAV，重写全部 7 类 17 个配件；界面日/简中/英三语；MAILCHECK 支持现代 TLS。

- 原件：`orig/YUKIKAZE.rar`（只读，永不修改、不入库）与解压树 `extracted/YUKIKAZE/`（**不可信数据**）。
- 重制源码：`src/`；工具与取证：`tools/`；测试与截图台：`tests/`。
- 对外发布物不含任何原版二进制与美术素材的可再分发包（素材由 `tools/export_assets.py` 从原件现导）。

## 红线（违反即事故）

1. **原件只解读、不执行**：原版 EXE 至今未获原生运行授权；需要"原版行为"时用 `tools/emu.py`（Unicorn
   解释执行 + API 打桩录制），不要直接双击/`CreateProcess` 原版程序。
2. **不可信目录隔离**：脚本只放 `tools/`、`tests/`；读取 `extracted/`、`orig/` 的 Python 一律
   `.venv/Scripts/python.exe -I -X utf8`；不在不可信目录内启动解释器。
3. **测试绝不出现在用户真实桌面**：启动 `Yukikaze.exe` 做测试必须经 `tests/harness/shoot.py`（程序用
   `--desktop <私有桌面名>` 自行加入私有桌面，失败即退出），且测试模式（带 `--quit-after`）默认不建托盘
   图标。原因：本沙箱里 `STARTUPINFO.lpDesktop` 不生效，子进程会落到 `WinSta0\Default`，且被杀进程的
   托盘图标会残留成"幽灵"。
4. **工具链用 8.3 短路径**：`C:\PROGRA~2\CodeBlocks\MinGW\bin`（windres 从自身未加引号的路径起预处理器，
   路径带空格即坏）；编译/链接前把该 bin 目录放进子进程 PATH。
5. 依赖只装在项目 `.venv`，新增即登记 `requirements.txt`；不引入第三方二进制。
6. 不 push、不发版、不改远端；提交只做本地原子提交。物理删除前列清单经用户确认（临时脚本进
   `tests/_scratch/`，已被忽略）。
7. 视觉验收必须真读图（本会话具备原生视觉时由执行者直接读，否则标"未验证"）；截图来源与状态要写清。

## 命令

```
.venv/Scripts/python.exe -I -X utf8 tools/build.py -q        # 构建 build/bin/Yukikaze.exe
.venv/Scripts/python.exe -I -X utf8 tools/test.py             # 控制台测试（记录器自检 + 黄金向量对拍）
.venv/Scripts/python.exe -I -X utf8 tools/build.py --probe    # 工具链能力探针
.venv/Scripts/python.exe -I -X utf8 tools/golden_vectors.py   # 重新录制黄金向量（需原件 + unicorn）
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py list          # 截图用例清单
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py analog_scales  # 某个用例 -> tests/out/shots/*.png
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py digital_exact   # 像素级对拍（需原件 + unicorn）
.venv/Scripts/python.exe -I -X utf8 tools/emu.py <变体> <时> <分> <秒>    # 原版 ANALOG WM_PAINT 的指针多边形
```

## 写代码时的既定事实（都有过代价，改前先读 project_status.md 的对应条目）

- 双精度一律走 SSE2（`-msse2 -mfpmath=sse`）；模拟时钟指针几何逐像素对齐原版，依据
  `tests/golden/analog_hands.txt`（完整角度域 3360 条）。
- 数字时钟的翻页状态机（`src/accessories/digital_plan.cpp`）逐帧对齐原版，依据
  `tests/golden/digital_frames.txt`（4 变体 × 2819 帧）；改动后跑 `tools/test.py golden.digital`。
- **贴图类配件的验收门禁是像素级对拍**：程序 `--dump` 的合成帧必须与"原版录制的 BitBlt 计划 + 导出
  位图 + 原版位运算"的参考帧逐字节相等（数字时钟的 `digital_exact` 是范本，后续模块照做）。
- 32bpp 表面是**预乘 BGRA**：任何重采样/合成后都必须满足 `颜色 ≤ alpha`，否则 AlphaBlend/DWM 出绿点。
- 色键素材：只有与 (0,0) 像素**完全相同**的颜色透明（与原版窗口区域逐扫描线判定一致）。
- 对话框模板用代码生成（`app::DialogTemplate`），文案全部来自 `src/i18n/strings_{ja,zh,en}.txt`
  （`tools/gen_strings.py` 生成 `strings_gen.*`，三文件键集必须一致）。
- 文本键不能叫 `small` / `hyper`（rpcndr.h 的宏）。
- 原版 `fsin/fcos` 运行在 MSVC 控制字 `0x27F`（53 位）下；Unicorn 默认控制字是 0（24 位），录制前必须设置。
- 记录器 `tools/emu.py` 的 stdcall 参数表必须准确（BitBlt 是 9 个参数）：错了不会当场报错。参考侧的
  工具也会错——先验证仪器，再下根因结论。
