# AppCaptureStudio 本机 Codex 交接指令

请直接接手当前工作站的开发和本机实测，完成从源码、规划、构建、实拍、选片到回归验证的闭环。按下面的范围自主执行，不要只给我计划。你可以使用本机工具链、专用测试模拟器和已授权的模型渠道。不要重启之前的云端实验。

## 1. 目标与交付边界

- 仓库为 [jiahaoyin/AppCaptureStudio](https://github.com/jiahaoyin/AppCaptureStudio/tree/feature/scene-first-capture)。只在 `feature/scene-first-capture` 上工作和推送。上次已推送并回读的交接提交为 `2008611c5e11a0da0dd9a6fb09eed921d4eb9187`。禁止合并或推送到 `main`，禁止强推。
- 固定 Flutter **3.44.8**，使用本机 Android 模拟器真实运行 **Navero、Homixa 各 3 轮，共 6 个独立任务**。每轮顺序为 Navero → Homixa，设备操作串行。每次重新进入应用、重新实拍、重新选片。首轮从工作站空缓存开始，后两轮允许正常复用分析和 APK，记录实际命中情况。
- 每次目标是自动选出 4～5 张有展示价值、内容不同、可用于上架的真实业务截图。尽量做到 6/6 无人工介入。失败必须保留，禁止凑图、改分母或挑最好的一轮汇报。
- 对失败、慢步骤、无效重试、多余模型调用做归因和通用优化。任何改动影响规划、构建、采集、选片或统计后，用最终同一版代码再完整连续跑 3 轮。保留初始结果和修复前后证据。
- 只允许操作可丢弃的测试 AVD，禁止使用实体机、生产模拟器和生产任务队列。禁止生产入库、覆盖现有素材、发送通知、自动批准审核或修改正式应用仓库。允许在隔离测试目录保存原图和推荐集。

## 2. 先接续已有代码

先读 `AGENTS.md`、`README.md` 和 `tests/benchmark_android.py`，检查 `git status -sb`、远端 URL、当前分支和已有改动。仅获取目标分支，确认交接提交在当前历史中。远端有后续提交时保留并基于最新兼容版本继续，避免回退到旧提交。存在本机无关改动时保护现场，必要时使用独立 worktree。确认没有其他任务占用同一台 AVD 或并发改同一工作树。

| 提交 | 当前已经完成的改造 |
| --- | --- |
| `9fb321c` | 引入独立场景采集、有效检查点、选片和交付流程，移除工作站的「应用对话」入口，保留执行记录和诊断。 |
| `3b2c874` | 去掉把当前 Codex 会话五小时额度套到工程 API 任务的等待逻辑。保留真实网络、网关和设备故障的有限恢复。 |
| `e512c9f` | 增加视觉复核、备用场景、定向补拍、模型回修及经过验证的导航回退。 |
| `535882c` | 从固定提交提取 Flutter 页面、构造器、状态依赖和数据结构，生成临时场景入口、参数和演示记录，保留原导航。 |
| `2008611` | 补充 ConvexAppBar 与 IndexedStack 关联识别、主题 API 兼容、模型计划纠偏、仅修改场景数据的回修、慢 AVD 等待、探针回读和多轮基准统计。最后增加的首帧等待还需本机验证。 |

### 现有执行逻辑需要保留

1. 自动识别应用结构，不要求我手动区分简单、复杂应用。已有可信计划可复用。明确且合适的业务 Tab 足够时走确定性直达。两款样本均识别到三个根 Tab，不足四张时允许模型补齐详情、结果、编辑态等场景。不要把设置、权限、协议页算入业务图。
2. 在隔离的固定 Git 快照里构建带探针的完整 Debug APK，保留原应用入口、主题、业务逻辑和真实 UI。支持可验证的 Flutter 构造器、原生导航回调、已有状态和数据上下文。构造失败时退回原导航、控件定位和必要的 ADB 操作。失去回执先验证实际页面，避免重复点击。仅允许向确认归属的测试安装写入必要演示数据。捕获结束核对注入还原。
3. 独立场景可单独恢复，依赖前置操作的场景共享必要状态。一个入口失败，继续其他可达场景。模型允许按需多次调用，优先利用已知证据，避免重复读取同一批源码或重造整套计划。
4. 先本地验图，再用模型复核候选集合。先从已有合格图替换，再尝试备用场景、定向补拍、修订路径或演示数据。只重验受变更影响的场景，保住已有合格图。无实质变化的修订不得触发重建或补拍。模型不可用时清楚标明本地降级。
5. 核心实现集中在 `studio/planning.py`、`analysis_model.py`、`analysis_evidence.py`、`scene_*.py`、`scenes.py`、`build.py`、`capture.py`、`capture_entry.dart`、`scene_host.dart`、`avd.py`、`workflow.py`、`quality.py`、`recovery.py`、`fusion.py` 和 `fusion_runtime.py`。行为或状态含义变更时同步检查 `web/` 和 README，保持界面简洁。

## 3. 已知证据和仍然未知的部分

以下均来自已停止的云端隔离实验。云端没有 KVM，Android 11 x86_64 使用纯软件模拟，分辨率 540×960。不要把这些耗时作为本机性能基线，也不要将以下记录纳入本机六次正式统计。

| 历史运行 | 已证实的现象 | 仍需验证 |
| --- | --- | --- |
| Navero 首次冷任务 | 457.828 秒，分析 139.601 秒、构建 253.220 秒、设备 64.939 秒，分析网关请求 10 次。Gradle 下载超时后自动重试，成功生成 Debug APK。读取设备 APK 摘要途中模拟器退出，无合格图。 | 重启后读取 SHA-256 花 34.76 秒，与构建产物完全一致。检查掉线、读超时、真实哈希不符能否分别处理。 |
| Navero 后续诊断 | 确实完成安装和应用启动。Android 窗口获得焦点时仍是白屏。系统记录首次绘制耗时 149.012 秒。原工作站等待过短，会在第一帧前反复重启。另有 Google Fonts 下载失败日志。 | 验证 `mFocusedApp`、`mCurrentFocus`、`firstWindowDrawn` 和 Flutter 实际控件是否依次就绪。检查字体、首屏、首启引导、各 Tab 和详情内容。不能把白屏或系统启动画面计为成功。 |
| Homixa 首次冷任务 | 187.350 秒，分析 141.906 秒、构建 45.380 秒，分析网关请求 9 次。方案通过校验，构建缺 Android Platform 35。复用分析后又因缺 34 在 29.234 秒失败，该次模型调用 0 次。 | 后续已查明 12 个插件涉及 SDK 34、35、36。云端补齐后未完成打包复测。需从构建、安装到数据读取和选片全程验证。 |

- 早期单独诊断中，Navero 收尾遇到过 HTTP 503 和模型继续请求工具。验证流式响应、断点恢复和最终 JSON 提交是否复用已读证据。Homixa 曾把 `core_targets` 放错层级，造成额外纠偏。检查可确定的结构偏差是否自动归一化，禁止放开任意目标字段修改权限。回修只改变 `injection.scene_context` 时应识别真实变化。
- 云端阶段性回归曾通过 406 项 Python 测试和 6 项 Flutter 场景检查，后面还修改过启动和诊断逻辑。最终提交尚无完整六次设备结果，也没有可信的整批成功率。
- 下列业务路径仅用于事后核对覆盖度，不要写成预设脚本、固定配方或通过条件。Navero 曾规划模板选择、运行中流程、批次库、批次详情。Homixa 曾规划房间列表、房间详情、调色地图、归档，并生成房间与色卡演示数据。要核对数据确实读入、关联一致且画面有内容。

## 4. 在本机找到源码和工具链

优先查本机已有项目、工作站绑定信息和 LogoGen 路径。原仓库为

- Navero — https://codeup.aliyun.com/6366640f0cd435624679b545/linlin/Navero-Flutter.git
- Homixa — https://codeup.aliyun.com/6366640f0cd435624679b545/linlin/Homixa-Flutter.git

原附件对应 Navero `d2e100b44b7324276b80c94e590d02cd1b5a36d4`、Homixa `21d5d3ff5b1d05fe2d0af8f93c66fbc125699ed6`。优先采用可复现的相同版本。若本机有更完整 Android 工程或其他提交，注明差异和实际 SHA，整个对比期间保持不变。找出含 `pubspec.yaml`、`lib/main.dart`、资源及本地依赖的 Flutter 根目录。源码 ZIP 缺 Git 历史时在独立副本建立只用于测试的本地快照，确保所需文件均被 Git 跟踪。不要把私有源码、密钥或正式签名文件提交到工作站。

**Homixa 特别说明**　此前上传包有 Flutter 和 iOS 源码，缺少 `android/`。优先找已有 Android 分支。仍缺失时，使用固定版 Flutter 在临时空目录按实际项目名生成标准 Android 宿主，仅将必要宿主文件放入隔离副本，原始工程保持原样。把该宿主标为测试生成，单独记录包名和版本差异。该处理仅限测试准备，不得写成针对 Homixa 的工作站规则。云端使用过 `com.example.homixa`，Navero 当时是 `com.navero.android`，二者都须重新核实实际 Debug 包名及 flavor 后缀。

- 工作站使用 Python 3.11+、仓库自己的 `.venv` 和 `requirements.txt`。确认 Git、JDK、Gradle Wrapper、ADB、SDK Build Tools、Flutter pub 依赖、NDK 和 CMake。按插件要求准备 Android Platform 34、35、36。云端兼容组合曾用 JDK 21、Gradle 8.14.5、AGP 8.13.2、Kotlin 2.2.20、NDK 28.2.13676358、CMake 3.22.1，供排错参考。尊重本机和项目已可用配置，不要直接改正式工程或全局工具链。
- 用 `APPCAPTURE_FLUTTER_SDK` 指向 Flutter 3.44.8 根目录，确保 PATH 首选其 `bin`。核对 `flutter --version --machine`、`flutter doctor -v`、工作站实际解析路径和每轮 `bundle/build_attestation.json`。禁止静默回退到默认 3.29.3。云端 Flutter revision 为 `058e0af2c2`，Dart 3.12.2。
- 复用本机授权的 LogoGen-Fusion 路径、虚拟环境与 `STYLE_ANALYZER` 生效渠道，必要时仅在当前进程配置 `APPCAPTURE_FUSION_ROOT`。云端曾用 `deepseek-v4.1-flash`，本机按实际生效配置记录。用无敏感内容的独立预检确认文本、图片识别都可用，预检单列。不能把文本通道成功当视觉通过。禁止复用聊天旧密钥或把密钥写入文件、命令记录、报告和 Git。正式批次默认启用模型。`--local-only` 只能用于单独诊断。
- 选择或创建支持硬件加速的专用空白 AVD，确认 Owner 用户、唯一实例、序列号和启动就绪。优先固定 1080×1920 竖屏，记录 API、ABI、DPI、语言、字体缩放、亮暗模式及动画设置。确认没有预装同包名应用。如果存在未知安装，换新的专用 AVD，不得卸载、清数据或绕过归属保护。系统弹窗、缺字、首帧未完成要记录原因，禁止人工代点业务页面。
- 仅当查遍本机仍缺必要源码位置、授权或环境权限时，再一次性向我索取最少信息。不要让我预先给应用划分复杂度，也不要让我手工指定页面和路线。

## 5. 执行正式三轮

已有 `tests/benchmark_android.py`。优先使用它，先核对当前分支的 `--help`。它会使用独立数据根、模型统计和指定模拟器保护，逐个新建任务并写 `results.json`。不要同时启动占用同一设备的工作站 worker。

在 Windows PowerShell 中，先把下列示例变量替换成本机核实值。`$Avd` 只指向本次测试专用且已启动的 AVD。`$Out` 必须是尚不存在的新路径。

```powershell
$Py = ".\.venv\Scripts\python.exe"
$env:APPCAPTURE_FLUTTER_SDK = "<核实后的 Flutter 3.44.8 根目录>"
$env:APPCAPTURE_FUSION_ROOT = "<核实后的 LogoGen-Fusion 根目录>"
$env:Path = "$env:APPCAPTURE_FLUTTER_SDK\bin;$env:Path"
$Avd = "<已确认的专用 AVD 名称>"
$Out = Join-Path $env:LOCALAPPDATA ("AppCaptureBench\run-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
& $Py tests\benchmark_android.py --apps Navero Homixa --avd $Avd --flutter-version 3.44.8 --rounds 3 --output $Out
$BenchExit = $LASTEXITCODE
```

若平台目录不能唯一解析、实际源码路径不对，或测试宿主包名与平台记录不同，改用本地清单。**两种入口选一个执行正式批次**。创建 UTF-8 JSON 数组，以下内容只展示字段。路径可以是绝对路径或相对清单目录的路径，`document` 可省略。下方 PowerShell 命令沿用前面已设置的环境变量、`$Py`、`$Avd` 和未创建的 `$Out`。按实际 SDK 和仓库版本选择对应的 `功能文档.md`。

```json
[
  {"name":"Navero","source":"D:/Lab/Navero","package_name":"com.navero.android","document":"D:/Lab/Navero/功能文档.md"},
  {"name":"Homixa","source":"D:/Lab/Homixa","package_name":"com.example.homixa","document":"D:/Lab/Homixa/功能文档.md"}
]
```

```powershell
$ManifestPath = "<核实后的本地清单绝对路径>"
& $Py tests\benchmark_android.py --manifest $ManifestPath --avd $Avd --flutter-version 3.44.8 --rounds 3 --output $Out
$BenchExit = $LASTEXITCODE
```

清单只解决本地源码上下文，模型仍需可用的已授权渠道。若平台已完成绑定但读不到目录，先查 `studio/fusion.py` 和 `studio/fusion_runtime.py`，不要在工程里硬编码接口或凭据。

- 默认三轮属于一次连续运行，允许正常的缓存收益。若要研究每次从头分析构建的波动，额外新建批次加 `--rebuild`，单列表格，不能混入正式三轮。Gradle 和 pub 全局缓存仍可能命中。
- 当脚本退出码非零时先检查 `results.json`。脚本只要有一项未通过即可返回非零。中断或缺测要记为未完成，保留已写结果和未完成 job 的证据，不要把同一任务重试算成新一轮。复测须使用新输出目录，先确认上一进程已退出。新的基准进程不会自动继承前次安装的归属，优先换干净的同配置专用测试 AVD。
- 连续运行中除非遇到安全或基础设施阻塞，先完整收集六个任务的表现，再统一修复。必须提前中止时保存部分记录，修复后从新的正式批次起跑。不能在同一组对比中途修改代码或模型配置。

## 6. 如何判定成功和统计数据

**主指标按应用任务计算。** 一次成功需要任务到达 `review`，实际 Flutter 版本、源码 SHA、设备序列号、Debug 探针和当前视觉复核身份一致，工作站能从本轮有效候选推荐 4～5 张图片，目标和文件 SHA-256 均去重。有核心候选组时至少覆盖一项。依照 `verdict`、`quality.current`、`quality.recommend`、`scenes.valid_selection` 核验。进入待审核即可结束测试，不执行真实归档或平台发布。

再直接打开每一轮推荐 PNG，检查内容价值、视觉近重复、空白、骨架、无数据、错误、遮挡、系统弹窗、键盘、调试标记、溢出、缺字及错误页面。文件哈希不同仍可能是同一张图只变了时间。脚本通过但画面不合格时单列为误通过，并给出人工可用性复核结果，不修改原始统计。纯本地通过和真实模型复核通过分开报告。

### 逐轮记录表

| 轮次 | 应用 | 任务 ID | 状态与通过 | 计划/缓存 | 有效候选/推荐 | 总秒数 | 分析/构建/设备/采集/复核/等待秒数 | 分析/视觉/素材逻辑调用 | 实际网关请求 | 恢复/补拍 | 缺陷与证据 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Navero | | | | | | | | | | |
| 1 | Homixa | | | | | | | | | | |
| 2 | Navero | | | | | | | | | | |
| 2 | Homixa | | | | | | | | | | |
| 3 | Navero | | | | | | | | | | |
| 3 | Homixa | | | | | | | | | | |

- 逐应用报告成功数 / 3 和总体成功数 / 6，同时给出首次无需恢复通过、自动恢复后通过、人工介入、失败及未完成数。另报有效场景数 / 本轮实际尝试的不同场景数，未尝试或被跳过的依赖场景单列。推荐数不等于成功率。六次仅代表本样本，不外推为全平台成功率。
- `seconds` 为单任务墙钟耗时，含等待和恢复。用 `stage_seconds`、事件时间戳补充拆分，无法拆出的标为未单独记录。记录整组墙钟耗时、每款应用均值、中位数、最慢一轮和成功任务中位数，分开比较首轮和复用轮。AVD 冷启动、环境安装与预检分列。`cache_hit` 主要表示 APK 构建缓存，分析缓存另查事件和分析文件。
- `attempts` 是任务执行尝试。`model_calls` 是按 `analyze`、`rank_scenes`、`illustration` 分类的逻辑调用，`model_errors` 为逻辑调用错误，`model_seconds` 为累计调用耗时。`gateway_attempts` 是分析和视觉渠道实际 HTTP 尝试，包含传输重试或流式降级。两种口径不能相加。素材请求如无底层计数须说明。工具读取、设置查询、供应商内部重试和实际计费量分开处理。用事件区分初次规划、计划修订和视觉补救，无法核实就标为未知。
- 可从 `<输出目录>/studio/runs/<项目键>/<job>/` 核对 `analysis.json`、`build.log`、`bundle/build_attestation.json`、`bundle/injection_plan.json`、`device.json`、`clean-startup.json`、`scene-report.json`、`candidates.json`、`visual-review.json` 和原图。按实际存在文件取证，结合隔离数据目录的 `studio.sqlite3` 事件和脱敏 logcat。不要上传原始源码、模型上下文、配置和密钥。

## 7. 修复原则与收尾

按实际证据优先解决下面的问题，不预设它们一定在本机重现。

- 构建失败时区分 SDK 缺失、插件版本、Dart API 兼容、依赖网络、注入编译错误。保留临时适配和自动回退，检查还原后的字节一致性。
- 设备慢时按系统、Activity、Flutter 第一帧、探针新鲜回执和业务内容分层核对。重点检查 `Device.wait_for_foreground`、`_waiting_first_frame`、`flutter_labels`、`wait_startup_stage`。处理完焦点仍可能只有空壳，需要核对业务内容。避免所有设备无条件长 sleep、盲点、重复重装和无限重试。
- 导航优先使用证据充分的 Tab 和场景入口。验证真实回调、当前容器、选中态和目标内容。允许路径失败回到原有操作，避免一个失败牵连其他场景。必要时补上与两款样本无关的四 Tab 合成用例，验证简单应用不必调用模型做初始规划。最终视觉复核调用另计。
- 视觉失败时保留已合格图片，再按缺口走替换、补拍、模型修订、重验。检查问题来自路径、等待、数据、字体、重复或误判。允许有新证据的多次模型调用，杜绝同输入反复重试。稳定产出和画面质量优先，其次优化耗时和成本。
- **禁止**在工作站逻辑、提示词、规则或测试捷径里写死应用名、包名、混淆类名、页面文案、坐标、专属资源或预制结果。样本名只用于输入清单和实测报告。禁止关闭必要校验、跳过真实模型步骤冒充成功、复用旧图冒充新图。每个修复都要能解释适用的通用条件、可能副作用和回退行为，并补最小可复现回归测试。
- 如工作时间或当前会话额度中断，保留本地检查点、已完成 job、分支状态和下一步。恢复前检查已有进程，不并发抢设备，不创建重复自动化，不在工程里新增五小时等待。

按仓库约定执行适用检查，记录通过、失败、跳过和原因。可以在工作站仓库根目录执行以下命令。

```powershell
git diff --check
& $Py -m compileall -q studio tests
& $Py -m unittest discover -s tests -v
& $Py tests\flutter_scene_smoke.py --state
node --check web/app.js
npm run build
```

Flutter 依赖缓存完整时可给 smoke 加 `--offline`。UI 变更要实际验证任务详情、复查、补拍、选片和模型降级状态。单测和 Flutter smoke 单列，不能替代六个真实任务。只暂存本任务明确文件，核对暂存差异和敏感信息。完成验证后只将通用修复、回归测试及必要说明提交到 `feature/scene-first-capture`，回读远端 SHA。若没有代码修改，无需空提交。

最后用中文交付六行结果表、两款应用及总体统计、首轮与复用轮对比、失败根因与通用修改、优化前后差异、未解决风险、分支及提交 SHA。给我可以在本机直接打开的报告目录，包含原始 `results.json`、脱敏汇总 CSV 和 Markdown、逐轮推荐原图与预览、必要失败证据。明确哪些结果由模型复核、哪些由本地降级、哪些仍待验证。遇到实际阻塞时说明最后完成的位置和最小恢复条件，不得把部分完成写成全部通过。
