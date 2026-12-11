# YUKIKAZE 桌面配件重制 — 项目规范

本文件放长期约束与可执行命令；当前进度与待办只看 `project_status.md`（唯一状态入口）。

## 项目是什么

《戦闘妖精雪風デスクトップアクセサリー》（AQUA SYSTEM / BANDAI ビジュアル，2003，VC6，Shift-JIS）的现代
Windows 原生重制（方案 B，2026-12-09 用户拍板）：`Yukikaze.exe` 一个进程承载一个配件，100% 复用原版
位图/图标/WAV，重写全部 7 类 17 个配件；界面日/简中/英三语；MAILCHECK 支持现代 TLS。

- 原件：`orig/YUKIKAZE.rar`（只读，永不修改、不入库）与解压树 `extracted/YUKIKAZE/`（**不可信数据**）。
- 重制源码：`src/`；工具与取证：`tools/`；测试与截图台：`tests/`。
- 软件仓不含原版二进制、美术素材与反汇编成果。构建每次从原件现导素材（`tools/export_assets.py`）；没有原件的
  机器从素材仓 `deserthouse/yukikaze-desktop-accessories-assets` 取（与本仓同级目录，或 `--assets` / `YUKIKAZE_ASSETS`
  指定），逐文件对 `assets.sha256` 校验。两条路构建出的 exe 逐字节相同（`assets.source` 与实测哈希为证）。
  反汇编清单、文本报告与静态分析脚本在素材仓。
- 许可证：重制代码 MIT（`LICENSE`）；原版素材与《戦闘妖精雪風》的著作权归原权利人，不在 MIT 之内。

## 红线（违反即事故）

1. **原件只解读、不执行**：原版 EXE 至今未获原生运行授权；需要"原版行为"时用 `tools/emu.py`（Unicorn
   解释执行 + API 打桩录制），不要直接双击/`CreateProcess` 原版程序。
2. **不可信目录隔离**：脚本只放 `tools/`、`tests/`；读取 `extracted/`、`orig/` 的 Python 一律
   `.venv/Scripts/python.exe -I -X utf8`；不在不可信目录内启动解释器。
3. **测试绝不出现在用户真实桌面**：启动 `Yukikaze.exe` 做测试必须经 `tests/harness/shoot.py`（程序用
   `--desktop <私有桌面名>` 自行加入私有桌面，失败即退出），且测试模式（带 `--quit-after`）默认不建托盘
   图标。原因：本沙箱里 `STARTUPINFO.lpDesktop` 不生效，子进程会落到 `WinSta0\Default`，且被杀进程的
   托盘图标会残留成"幽灵"。
   **截图台进程本身就跑在 `WinSta0\Default`（用户真实桌面）上**：任何会建窗口的探针/脚本（消息框、
   EDIT、静态窗口……）必须先在**那个线程**上 `SetThreadDesktop(私有桌面)` 再调用 UI API，并带"窗口没在
   私有桌面上出现就 `os._exit` 自杀"的保险（2026-12-09 事故：探针线程没切桌面，测试消息框在用户桌面
   上挂了约 2–3 分钟直到进程被杀）。`WS_CHILD` 窗口没有父窗口创建必败（`CreateWindowExW` 返回 NULL）。
4. **工具链用 8.3 短路径**：`C:\PROGRA~2\CodeBlocks\MinGW\bin`（windres 从自身未加引号的路径起预处理器，
   路径带空格即坏）；编译/链接前把该 bin 目录放进子进程 PATH。
5. 依赖只装在项目 `.venv`，新增即登记 `requirements.txt`；不引入第三方二进制。
6. 远端只限用户 2026-12-10 授权的两个仓库：软件 `deserthouse/yukikaze-desktop-accessories`（`origin`）与素材
   `deserthouse/yukikaze-desktop-accessories-assets`（公开，`main`）；release 只发在软件仓。普通的 push 在授权之内；
   **强推、改写已推送的历史、改仓库设置、删 release 或资产**，仍须用户确认——历史在首次推送之前已经重写过一次，
   之后的提交号是定下的，文档可以引用。提交只做原子提交。物理删除前列清单经用户确认（临时脚本进
   `tests/_scratch/`，已被忽略）。
7. 视觉验收必须真读图（本会话具备原生视觉时由执行者直接读，否则标"未验证"）；截图来源与状态要写清。

## 命令

```
.venv/Scripts/python.exe -I -X utf8 tools/build.py -q        # 构建 build/bin/Yukikaze.exe
.venv/Scripts/python.exe -I -X utf8 tools/build.py --assets ../yukikaze-desktop-accessories-assets   # 从素材仓取件构建（没有原件时默认就这样找同级的素材仓）
.venv/Scripts/python.exe -I -X utf8 tools/export_assets.py --publish ../yukikaze-desktop-accessories-assets   # 把原件导出的素材与清单填进素材仓（提交素材仓之前）
.venv/Scripts/python.exe -I -X utf8 tools/test.py             # 控制台测试（记录器自检 + 黄金向量对拍 + 素材取件）
.venv/Scripts/python.exe -I -X utf8 tools/build.py --probe    # 工具链能力探针
.venv/Scripts/python.exe -I -X utf8 tools/package.py     # 打包 release 的 zip（拒绝比源码旧的构建；打印大小与 SHA-256）
.venv/Scripts/python.exe -I -X utf8 tools/golden_vectors.py   # 重新录制黄金向量（需原件 + unicorn）
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py list          # 截图用例清单
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py analog_scales  # 某个用例 -> tests/out/shots/*.png
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py digital_exact   # 像素级对拍（需原件 + unicorn）
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py memo_exact memo_flow memo_import   # 备忘：对拍 / 真实控件流程 / 导入
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py calendar_exact calendar_langs   # 月历：三语像素对拍（需原件 + unicorn）/ 三语美术截图
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py calc_exact calc_shots   # 计算器：像素对拍 + 与原版一致的序列（需原件 + unicorn）/ 三语截图
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py photo_exact photo_shots   # 相架：像素对拍（需原件 + unicorn）/ 三语截图
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py mascot_exact mascot_shots   # 吉祥物：48 帧与命中区域对拍、12 条录制飞行逐 tick 对拍（含 1.5 倍）/ 截图
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py mail_exact mail_flow mail_shots   # 邮件检查器：34 帧与命中区域对拍、27 条录制飞行逐 tick 对拍（含 1.5 倍）/ 实时流程与设置对话框（假服务器）/ 截图
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py launch_exact launch_flow launch_shots   # 启动器：44 帧与命中区域对拍、菜单与开窗位置 / 真实流程（起子配件、点置灰按钮、400 条拖动与 400 次显示变更）/ 截图
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py readme_shots   # README 的预览图 -> tests/out/shots/readme/（读图确认后再拷进 docs/）
.venv/Scripts/python.exe -I -X utf8 tools/emu.py <变体> <时> <分> <秒>    # 原版 ANALOG WM_PAINT 的指针多边形
.venv/Scripts/python.exe -I -X utf8 tools/test.py mail.protocols mail.wire mail.public   # 邮件检查器：会话对拍 / 假服务器上的套接字与 TLS / 公开服务器只读取问候
```

## 写代码时的既定事实（都有过代价，改前先读 project_status.md 的对应条目）

- 双精度一律走 SSE2（`-msse2 -mfpmath=sse`）；模拟时钟指针几何逐像素对齐原版，依据
  `tests/golden/analog_hands.txt`（完整角度域 3360 条）。
- **`-mstackrealign` 不能删**：32 位 Windows 回调窗口过程时只保证 4 字节栈对齐（本机 Win11 实测：`esp % 16`
  有时是 12、有时是 4），而 GCC 按"入口时是 12"摆放 16 字节对齐的 SSE 栈槽——用到对齐的 `movaps` 的函数在
  另一条回调路径上就是访问冲突。吉祥物的 `Step` 第一次撞上（此前整个程序的反汇编里只有这一处 `movaps`，
  所以别的配件一直没崩）。排查时 gdb 的 `bt` 会给出乱掉的返回地址，看故障指令是不是 `movaps`。
- 数字时钟的翻页状态机（`src/accessories/digital_plan.cpp`）逐帧对齐原版，依据
  `tests/golden/digital_frames.txt`（4 变体 × 2819 帧）；改动后跑 `tools/test.py golden.digital`。
- **贴图类配件的验收门禁是像素级对拍**：程序 `--dump` 的合成帧必须与"原版录制的 BitBlt 计划 + 导出
  位图 + 原版位运算"的参考帧逐字节相等（数字时钟的 `digital_exact` 是范本，后续模块照做）。
- 32bpp 表面是**预乘 BGRA**：任何重采样/合成后都必须满足 `颜色 ≤ alpha`，否则 AlphaBlend/DWM 出绿点。
- 色键素材：只有与 (0,0) 像素**完全相同**的颜色透明（与原版窗口区域逐扫描线判定一致）。唯一的例外是吉祥物
  的保留斑点模式，见下面吉祥物位图那一条。
- 对话框模板用代码生成（`app::DialogTemplate`），文案全部来自 `src/i18n/strings_{ja,zh,en}.txt`
  （`tools/gen_strings.py` 生成 `strings_gen.*`，三文件键集必须一致）。
- 文本键不能叫 `small` / `hyper`（rpcndr.h 的宏）；代码标识符同理，`near` 也在其列。
- 原版 `fsin/fcos` 运行在 MSVC 控制字 `0x27F`（53 位）下；Unicorn 默认控制字是 0（24 位），录制前必须设置。
- 记录器 `tools/emu.py` 的 stdcall 参数表必须准确（BitBlt 是 9 个参数）：错了不会当场报错。参考侧的
  工具也会错——先验证仪器，再下根因结论。
- **面向用户的消息框一律用 `app::MessageDlg`，不用系统 `MessageBox`**：本机（Windows 11 10.0.28000）上
  系统消息框的按钮文字**不跟随** `SetThreadUILanguage`（实测英文线程仍是"确定"，且 OK 的控件 id 是 2）；
  公共文件对话框则跟随（日/中/英的"打开/取消"都对）。启动参数错误那几条英文 `MessageBox` 是初始化前的
  诊断，保留系统框。
- 备忘（`src/accessories/calendar_memo*`）：存在 `<设置目录>\memo\YYYYMM.txt`（UTF-8，标题行 + `:日` +
  制表符前缀的正文行；内存里 CRLF、文件里 LF），写入走临时文件 + `MoveFileEx`；读不懂的月份只读、永不
  覆写；旧版 `<yyyy><mm>.dat`（13950 字节、31×450、CP932）由托盘菜单导入。两个日历共用同一目录。
  私有桌面上**驱动不了资源管理器式的文件对话框**（投递的确认消息一律无效），所以流程里"选完之后"的
  部分用 `--show import=<文件夹>` 走通，"点 Open"那一步只能由用户在真实桌面上试。
- 截图台仪器事实：`EM_ISREADONLY`(0xBF) 在本机对只读编辑框也回 0——只读状态读样式位 `ES_READONLY`
  （0x0800）；`EM_SETREADONLY` 是 0xCF（把它当查询会顺手把编辑框改成可写并回 TRUE）。帧转储文件末尾
  带 u32 序号，内容相同的两帧才分得清新旧。
- 日文界面备忘字体是原版的 14px MS Gothic 位图字形（行距紧属正常）。字体名用英文 "MS Gothic"：日文名
  "ＭＳ ゴシック" 在 14px 下实现出的字形行间无空隙。
- **简中界面的日历美术**：`calendar_art::res_id` 在简中下把底板、月份牌换成 `bmp301` / `bmp303`
  （`tools/localize_calendar.py`，由 `tools/export_assets.py` 在每次构建时现生成；构建机必须有 SimHei，
  否则导出断言失败）。日 / 英界面用原版位图。改美术只准经过这个模块——"字的区域之外逐字节等于原版"
  和"色键不动"是导出时的断言，别绕开。四个小按钮（EXIT / SAVE / EXIT）保留字母（用户 2026-12-10 定）。
- 月牌上没有字的地方是重建的：12 张牌是同一个底座，"≥4 张逐点一致"的像素即底座，中央高光靠两侧直边 +
  圆顶模型补。**别再用逐行插值去字**：会留横向条纹，长词还会在牌面两端留残端。
- **截图台启动配件必须显式传 `--lang`**：本机系统界面语言是简中，不带 `--lang` 默认就是简中界面
  （连美术一起变）。给门禁加语言或变体之前先做阳性对照——先确认"错的程序"会让它报错，再信它的通过。
- 计算器（`src/accessories/calculator_model.*` + `calculator.*`）：**外观对拍、运算重写**。布局、键面、
  键盘映射、启动画面录自原版（`tests/golden/calculator_frames.txt`）；运算与按键语义按正确做法重写，
  `calculator::Calc` 与精确分数规范 `RefCalc`（`tools/golden_vectors.py`）必须同步改，然后重录 keys 向量
  （`tools/golden_vectors.py calculator`）并跑 `tools/test.py golden.calculator` 与 `shoot.py calc_exact`。
  原版的运算不能当参考（截断、负数出 E、百分数错、内存键坏，清单在 project_status.md）。
- `calc_exact` 里"与原版一致"的序列名单（`CALC_AGREED`）只能实证挑：先逐键比对原版与模型，全部一致的才
  进名单。凭印象列的名单错过 5 条。
- `calculator::BuildPlan` 的末项是"present"（`bmp == -1`），不是绘制；窗口只画 `plan[1 .. count-2]`，画了
  末项等于整帧被机身盖回去。窗口形状取自**启动画面** BMP109 的色键（原版如此裁切）。
- 程序日志行 `calculator: powered= display= b= c= m= e= held= press=` 是截图台读取状态的接口（`CALC_LINE`）；
  E 标志 1 = 亮，问原版的绘制代码时要传 `flag_e = 0`（它的约定是 0 = 亮、0xFF = 灭）。
- **截图台读帧的三条，别退回"睡固定时间后直接 `wait_dump`"**：①读 `--dump` 文件一律走 `read_shared()`（共享删除地
  打开）——程序是整个改名替换它的，普通 `open()` 做读者会让程序的改名被拒、那一帧丢失；②程序侧
  `gdi::write_frame_dump` 改名被拒会隔 5 ms 重试，**不能删**；③动作之后用 `settled()` 等到帧序号和日志行都
  不再变、且这一步的收尾条件成立（键已松开等）再取。宿主一忙（别的会话起模拟器）固定睡眠就会读到过渡态，
  `calc_exact` 假失败过两回。实测数字在 project_status.md 的"帧文件怎么读"。备忘文件也是替换式写入（`Pad.files()` 同理）。
- 截图台的 `Surface` 每个占一个 DC 和一个位图，随对象释放（`__del__`）：别把帧读进永不释放的列表，也别在 `Surface`
  被回收后还留着它的 `dc`。
- 正则里的 `(\d)` 只截一位：日志行里的键号是 100–130 的三位数（`held=` / `press=`），要写 `(\d+)`；"只判过 0"的
  字段换一个判据时先看它截全了没有。
- **参考帧要和被比较的帧用同一种语言取**：`memo_flow` 的"未选中"参考帧曾漏传 `--lang`，简中下挂了大半天才被
  回归抓出来。
- 截图台的 `--show on` 让计算器跳过启动画面、`--show splash` 永不通电；断言缩放后的窗口尺寸要四舍五入。
- 相架（`src/accessories/photostand_model.*` 是无窗口的几何，`photostand.*` 是窗口）：窗口**整面不透明**
  （原版窗口不透明、条带用 SRCCOPY 直贴），三张位图一律 `CLR_INVALID` 加载，没有色键。合成顺序是原版的
  WM_PAINT：白底 → 图片（按它**显示的尺寸**取位置，所以放得下的与原版同位）→ 四条边带 → EXIT 牌的面貌。
  横条带的 blit 比位图宽，超出源的部分 GDI 不动（`tests/gdi_oob.py` 实测），参考帧也从全白画布起。
  放不下开口的图片由 `PlacePicture` 等比缩进开口（原版是让边框裁掉）。
- 相架的设置节 `photostand1/2` 沿用原版键名：`type` = 边框（0–2），`file` = 图片路径（读不出来也留着）。
  `--show picture=<路径>` 走通"选完之后"的流程（真实的文件对话框在私有桌面上驱动不了，同备忘导入）。
  日志行 `photostand: style= picture= WxH at x,y file= plate=` 是截图台的读数接口（`PHOTO_LINE`）。
- **图片读取走 WIC，接口是手写声明的**（`src/app/wic.h`，这套 MinGW 没有 wincodec.h）：虚表顺序就是调用顺序，
  写错一格等于调到别的方法。`IWICBitmapSource::CopyPixels` 是 **4 个**参数（`prc, cbStride, cbBufferSize,
  pbBuffer`）——少写一个不会当场报错，而是回一个垃圾错误码或崩在 windowscodecs.dll 里。翻转旋转器
  **先翻转、后旋转**：EXIF 朝向 5 / 7 对应 `Rotate90 | FlipVertical` / `Rotate270 | FlipVertical`
  （`tests/image_file_runner.cpp` 实证；凭印象写的 FlipHorizontal 版把 5 和 7 弄反了）。旋转值是数值不是
  位标志（270° = 3 = 90|180），判"侧躺"要取低两位。新增 WIC 方法前对照 mingw-w64 的 wincodec.h 原文
  （mingw-w64 自带的头文件；本机的参考副本在 `tests/_scratch/_dl/wic/`，只读、不编译）。
- BMP 永远按不透明显示（GDI 的 LoadImage 从不看它的 alpha 字节，连 BITMAPV4HEADER 的 alpha 掩码也一样），
  其余格式的透明像素落在白底上；判这条规则必须用带 alpha 掩码的 V4 测试图——普通 BI_RGB 的 alpha 字节
  WIC 本来就不理，拿它测等于没测。
- 测试图片全部由 `tests/pictures.py` 现做（BMP / PNG 写出器 + 极简 baseline JPEG 写出器，不引编码库）。
  JPEG 的哈夫曼表**不得把全 1 的码分配出去**（libjpeg 会拒），表不完备反而合法；EXIF 朝向的期望值由
  `pictures.shown()` 按标签定义直接转写，与读取器自己的映射表无关。
- 吉祥物（`src/accessories/mascot_model.*` 是无窗口的飞行模型，`mascot.*` 是窗口）是**两套向量**：
  `tests/golden/mascot_ticks.txt` 验流程（12 条录制飞行，`C/K/M/W` 行，tick 行等号后 19 个值，含 rand 的
  状态），`mascot_steps.txt` 钉边界（原版的 `Within` / `Beside` / `Step` 三个函数被**直接调用**，26135 例）。
  随机飞行打不到等值边界：变异对照第一轮 18 个里 4 个存活，全是边界盲区（距离恰为 120、`y == 0`、
  `top == 0`、10 次尝试用尽）——加边界场景或直接调用向量，别靠加长飞行。最后 87 个变异体留 9 个不可观测的
  （方向微调块总被航向帧覆盖、自身矩形的右缘、恰好 251 像素），清单在 `tests/_scratch/_mascot_mutants.py`。
- 吉祥物位图里有 582 个孤立的不透明斑点，是美术的一部分：加载用 `gdi::load_bitmap(..., CLR_DEFAULT, true)`
  （最后一个参数 = 保留斑点），默认的去斑点会把它们吃掉。保留模式下另有 48 个像素一律去掉——各通道与色键
  相差 ≤ 64 的（多数夹在排气粒子中间，1.5 倍下是紫色噪点）。参考侧的 `mascot_shown()` 与 `mascot_exact` 钉的
  48 这个数要和加载器同步改；成因没有考证，别说成"JPEG 噪声"（EXE 里没有任何压缩图像的签名）。
- 原版吉祥物有几处**照抄没有意义**，重制不抄（决定与依据在 project_status.md）：菜单项 40004（"不动"，
  菜单里根本没有）、既无前台窗口又无任务栏时读栈上残留、换机体时泄漏 3 张位图、`action` 不是 0/1 时朝垃圾飞。
- 吉祥物窗口：不透明像素答 `HTCLIENT`（不可拖动，原版就不能拖）、透明像素答 `HTTRANSPARENT`（等同原版的
  窗口区域），右键出菜单；`WS_EX_NOACTIVATE`，只在菜单期间放开，菜单关了把之前的前台窗口还回去。
  场地是整个虚拟桌面，按**启动时**的比例换算（窗口跨到另一种 DPI 的显示器时尺寸变、位置映射不变）。
- 截图台读数：`--show frame=<机体>:<槽位>` 定格一帧（给 `--dump` 和逐像素 `WM_NCHITTEST` 探测）；
  `--show script=<mascot_ticks.txt>` 以最快速度飞完录制飞行，每 tick 写 `mascot: tick= x= y= … win=l,t,r,b`。
  向量行的 `region` 是 `-` 或槽位号，程序日志里是 −1。`MulDiv` 对负数是"四舍五入、半数远离零"（−1 × 1.5
  放在 −2，实测），截图台的 `muldiv` 必须一致。
- 录制器的区域表在换机体的命令里会**整表重建**并立刻重切窗口：槽位索引要现查，建一次用到底会把它报成"没切"。
- **SChannel 的 TLS 1.3 纪律**（`src/app/tls.cpp`，排查了一天）：`DecryptMessage` 一次只喂**一条完整记录**；握手后
  服务器发来的会话票据让它回 `SEC_I_RENEGOTIATE`，那条记录**直接丢弃**、用**空输入**调一次
  `InitializeSecurityContextW` 收尾，绝不把票据字节回喂（同一条记录解密两次 → `SEC_E_DECRYPT_FAILURE`；curl 那种
  回喂 `SECBUFFER_EXTRA` 的做法在本机 32 位进程里不通，.NET `SslStream` 的做法通，32 / 64 位都验过）。写出只发
  "5 + 记录头里的长度"个字节（TLS 1.3 的 trailer 只是预留空间）；明文只取缓冲区 1–3（失败时索引 0 原样留着整条
  密文记录、类型仍是 `SECBUFFER_DATA`）。真正的重新握手（TLS 1.2）一律拒绝。
- `close_notify` 靠 `ApplyControlToken(SCHANNEL_SHUTDOWN)`：这个函数**没有 W 版**（2014 的 `sspi.h` 把它宏定义成
  `ApplyControlTokenW`，`sspi_ext.h` 里 `#undef` 并补了声明，直接链接）。`TlsStream::Shutdown()` 发出后读的一侧
  仍然可用，直到对端自己的 close_notify。
- `SCH_CREDENTIALS.hRootStore` 只对服务端有效：客户端的自动校验只认系统存储。测试要信任自己的 CA 只能走
  `app::CertificateJudge` 钩子（产品永不传入），CA 装进**内存**存储、系统存储从不动；"系统拒绝同一张证书"是
  `mail.wire` 的阳性对照。服务器索要客户端证书时加 `ISC_REQ_USE_SUPPLIED_CREDS` 重试同一份输入，再要就明确报错
  （别写成无限循环）。
- `tests/mail_server.py` 是假邮件服务器（9 个端口：明文 / STARTTLS 被拒 / TLS 1.3 / TLS 1.2 / 回显 / 索要与强要客户端
  证书），证书用 PATH 上的 openssl 现做，只听 127.0.0.1。**不发 close_notify 的半关闭会让 OpenSSL 服务器回 fatal
  `decode_error`**：断言"orderly 结束"前先 `tls.Shutdown()`。`mail.public` 只读取公开服务器的问候、从不登录；
  网络到不了就 SKIP（本网络 2026-12-09 白天到不了 imap.gmail.com 的 143 / 993，当晚 993 通了、143 仍超时；POP3 一直是通的）。
- **记住的常量与函数名不可信**：`ISC_RET_STREAM` = 0x8000、`SP_PROT_TLS1_3_CLIENT` = 0x2000、`ApplyControlToken`
  无 W 版——都错过。往 `sspi_ext.h` 加东西一律对照头文件原文（Windows SDK 的 `sspi.h` 等；本机副本在
  `tests/_scratch/_dl/`）并注明出处；链接器报
  "未定义"时先 `nm` 看导入库、`objdump -p` 看 DLL 的导出表，再决定补声明还是运行时解析。
- 邮件检查器的窗口（`src/accessories/mailcheck*`）：
  - 17 帧用 `gdi::load_bitmap(..., CLR_DEFAULT, true)`（保留斑点）：34 帧里有 25 个孤立斑点，原版的窗口区域就是
    "非色键像素"（`mailcheck_frames.txt` 的 `R` 行），默认的去斑点模式会把它们吃掉；贴近色键的像素一个也没有，
    保留模式没有副作用。参考帧 = 导出位图去掉色键，不做别的处理。
  - 主窗口平时隐藏（`StartHidden()`），发现邮件才显示；`--show frame=<机体>:<槽位>` 是唯一让它在静止时可见的方式。
    窗口隐藏时 `App.wait_windows` 等不到它，`MailRun` 等的是日志里第一行 `mailcheck: `。
  - `--show script=<mailcheck_flights.txt>`：向量里 `F` 行在 `A` 行之前，程序先记 `found` 再记 `frames`——比较前
    把每一对 `F, A` 对调。此外的每条向量行对应一条日志记录。
  - 程序日志每行第一个 token 带着值（`tick=0 x=…`、`case=sylph_1080p …`、`airframe=0`）：按 token 的键分类，
    别按"第一个词"。气泡文字里的换行程序写成 `\n`（`TrayBalloon`），读回时还原；读正在写的日志，末行没有
    换行符就先丢掉。
  - 测试运行（`--quit-after`）里 40 ms 定时器的每个 tick 也记一行（`mail_flow` 拿它与本机屏幕的录制逐 tick 比），
    且永不放声音（私有桌面隔不住声音）。本机 2560×1440 对应向量里的 `sylph_2560x1440`；换一块向量里没有的
    屏幕，`mail_flow` 会明说"没法逐 tick 比"，不是悄悄通过。
  - 驾驭别的进程里的对话框（`MailRun` 的方法）：读编辑框要 `WM_GETTEXT`（`GetWindowText` 回空串或旧值），写要
    逐字符 `WM_CHAR`（`SetDlgItemTextW` 改不了程序眼里的文字）；密码框连 `WM_GETTEXT` 也读不到（系统不给别的
    进程），只能用 `WM_GETTEXTLENGTH` 比长度；`BM_CLICK` 发过去没反应——复选框先 `BM_SETCHECK` 再投
    `WM_COMMAND(BN_CLICKED)`，按钮直接投；"失去焦点"给控件发 `WM_KILLFOCUS`。
  - 一个测试运行只有 20 秒（`App` 硬加 `--quit-after 20000`）：长的流程拆成几个运行（设置对话框拆成了五个）。
    读 INI 用 `ini_values()`（共享打开 + 重试）：`WritePrivateProfile` 写的时候不许读。
  - 截图台自己的假服务器在 `shoot.py` 里（`CountServer` 明文 POP3 / IMAP、计数可改、可拒密码、可断线；
    `SilentServer` 只听不答）。命令行按空格切之前先去掉 CRLF，否则不带参数的 `STAT` / `QUIT` 认不出来。
  - 对话框只提供 TLS，产品只信系统证书存储（测试自己的 CA 永不被信任——这是 `mail_flow` 的阳性对照），所以
    "接続テスト"的成功路径在截图台里到不了；`mail_flow` 验的是证书被拒（−10）与 STARTTLS 被拒（−9）。
  - 间隔的校验：点 OK 不会让输入框失焦，`Gather()` 必须自己查一次，否则用户看着"0"、存进去的是上一个合法值。
    逐字符输入时中间值合法就被记住（输"61"记住的是 6），与原版逐次 EN_CHANGE 一致；"恢复成之前的值"要用
    前缀都不合法的输入（`0`、`00`、空）来验。
  - 截图台往凭据库写的东西只用测试自己的名字（回环地址或向量里的示例域名 + 测试账号），`finally` 里删；
    `mail_flow` 与 `mail_shots` 收尾时用 `mail_credentials_left()` 自己数一遍（只认测试账号 yk / yk2 / bunny /
    yukikaze），有残留就报不符并清掉。**按 OK 会让程序按对话框里当时的服务器 / 端口 / 账号另存一份凭据**——那个名字
    也得进清理清单（2026-12-09 版漏了一个，每跑一次留一条，次日才数出来）；凡是会按 OK 的流程，改完都要数。
- 启动器（`src/accessories/launcher_model.*` 是无窗口的布局 / 选型 / 启动映射 / 拖动规则，`launcher.*` 是窗口）：
  - 原版的十个按钮是子窗口；重制把它们画进脸里，按钮上的不透明像素答 `HTCLIENT`、其余答 `HTCAPTION`。窗口整面不透明，
    三张位图一律 `CLR_INVALID`。原版只有 0、1、2、3、6 号按钮有选型菜单。
  - **`0x216` 是 `WM_MOVING`**（拖动中系统提出矩形，lParam 是 `RECT*`），不是 `WM_DISPLAYCHANGE`（0x7E）。原版的拖动规则：
  某边越过屏幕边缘 5 px 就贴齐，先左、上，再右、下（`launcher::Dragged`，对 1886 条 `W` 向量）。凭记忆的消息号一律
  对照 `winuser.h` 原文。
  - **系统不在进程之间传 `WM_MOVING`**：截图台 `SendMessageTimeoutW` 发它立刻回 0、不报错、窗口过程没被调用。要用
    `--show moving=<launcher_frames.txt>` 让程序进程内把每条 `W` 行发给自己真实的窗口过程，日志一行答一行
    （`launcher: drag from=… to=… bounds=…`，末尾 `launcher: drags asked: N`）；只有本机屏幕那 400 行能与向量比。
  - 流程里要菜单就**必须带 `--show menu`**：不带就投右键消息，程序线程被 `TrackPopupMenu` 永久卡住（私有桌面上菜单
    弹不出来），表现成"日志里没有菜单"。托盘回调的右键是 `WM_RBUTTONUP`（0x205）。
  - 数日志行以动作之前的条数为基准（`wait_log(模式, 之前 + 1)`）：`wait_log(模式, 1)` 会被上一步的旧行满足。
    程序先写日志后挪窗口：量位置用 `run.wait_rect(日志说的位置)`。
  - 启动子配件靠 `CreateProcess`，命令行带上语言、**绝对路径**的设置目录、私有桌面名、日志开关，测试运行里
    `--quit-after` 至多 6000。**变异对照不许动"转发私有桌面名"这一条**——那个变异体会让子配件落到真实桌面上。
  - 原版菜单 105 的顶层是一个弹出项「だみー」、下面才是「終了」，原版把顶层直接交给了 `TrackPopupMenu`（事件序列里
    没有 `GetSubMenu`）；重制的脸 / 托盘菜单直接是"退出"。菜单的层级看资源的原始字节，素材仓的 `reports/ui_resources.txt`
    只是文本导出、不分层。
  - 变异对照脚本的匹配文本必须恰好出现一次；匹配不上记"未完成"并继续，结束一律还原 + 重建 + 跑门禁——带断言退出
    会让 `build/` 里留着变异体的 exe。
  - **不在包里的三类（壁纸设置、滑块拼图、旋转拼图）的按钮置灰**（用户 2026-12-10 定，此前做的是"保留并弹提示"）：
    `launcher::Greyed(button)` = 不在包里；图块保留 2 px 立体边，内部取亮度、只保留与底色 192 相距的 45%
    （`GreyedPixel`）；鼠标按下被吞掉，`--show press=<灰按钮>` 被拒（日志 `launcher: press refused button=N`）。
    **表面的像素是 `0xAARRGGBB`**（`gdi::Bitmap32::pixel()`）——`GreyedPixel` 第一版按 `COLORREF` 的顺序拆通道，
    像素门禁报 581 个像素差才抓出来；参考帧由截图台的 `launch_grey` / `launch_reference` 独立按规则算，不共用这个假设。
    手算用例在 `tests/launcher_golden_runner.cpp` 的 `check_greying()`（黑 → 106、白 → 220、0xFF6633 → 169、纯红 → 140、
    纯蓝 → 118），改对比度或权重必须同步改。
- 素材取件（`tools/export_assets.py`）：构建先 `provide()`——有原件就从原件导出，并由**文件**重写一遍索引与**原版
  资源树**读出的索引逐行比对（`index_from_files()` == `export_all()`）；没有原件就从素材仓取：整份清单校验通过后才
  动 `src/res/assets/`（校验失败不留半个目录），拷完再对一遍。各模块图标组在原版里的 id 写死在 `MODULES` 里（108、
  110、120、119……），导出时断言与原件一致——没有原件时索引只能靠它。给清单里加路径时注意 `inside()` 的越界检查。
- 素材仓的布局：`assets/`（203 个文件）+ `assets.sha256`、`disasm/`（19 份清单）、`reports/`（4 份文本报告）、
  `art_preview/`（8 张总览图）、`tools/`（17 个静态分析脚本 + `where.py` / `regenerate.py`）。那边的脚本靠
  `where.originals()` 找原件（`YUKIKAZE_ORIGINALS`，否则同级的软件仓目录下的 `extracted/YUKIKAZE`）。往那边提交之前
  先跑它的 `tools/regenerate.py`（8 项必须都与提交一致）；本仓改了导出内容就 `--publish` 重填素材仓再提交。
  2026-12-10 搬迁时对拍过：17 个脚本的输出逐字节相同。那边的清单与报告在 `.gitattributes` 里标了 `-text`，git 不动
  一个字节——它们是脚本的输出，再生成工具要逐字节比对。
- 录制器算吉祥物覆盖率注释要读 `MASCOT.EXE` 的清单：在素材仓的 `disasm/`（找得到素材仓的目录就读），找不到就写
  "未测量"。重录吉祥物向量时素材仓要在手，否则 `mascot_ticks.txt` 的头注会变。
- **发 release 分五步，各自核验**（回归通过记 exe 哈希 → `tools/package.py` 打包记 zip 哈希 → 推送与 tag → 建 release →
  回看 tag / 资产 / 下载回来的哈希），不并成一条命令；zip 里只有 `Yukikaze.exe`、`README.txt`（脚本现写）、`LICENSE`。
  `tools/package.py` 拒绝比源文件旧的构建——控制台测试跑过 `assets.source` 之后素材的 mtime 就比 exe 新（内容没变），
  所以打包前先重建一次。
- README 的预览图（`docs/screenshots/` 五张、`docs/img/logo.png`）由 `shoot.py readme_shots` 生成：`clocks.png` 三种语言
  是同一张（用例里断言了八个时钟的帧逐字节不随语言变），`desk_<lang>.png` 是其余九个配件，`languages.png` 是三语的
  月历与两个设置对话框。相架里那张"照片"是截图台自己画的（吉祥物的第一帧放在渐变天空上），不是什么真照片。
  改了外观之后重新生成、**读图**、再拷进 `docs/`。
