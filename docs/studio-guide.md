# 声律工坊使用手册

面向民谣驻唱与翻唱爱好者的词曲创作、录唱与发行工作台。默认使用免费的本地采样。新副歌提供两版器乐试听和同步词稿。可选择[本机 ACE-Step](chorus-research.md) 或 [Gemini 和 Lyria 云端编曲](gemini.md)，选定版本后再展开全曲。

## 已实现与阶段边界

| 能力 | 当前状态 |
| --- | --- |
| 至少两个灵感维度验证、人格蓝图 | Mock 使用规则。Gemini 模式一次生成音乐人格、结构化词作、配器、封面提示和发行故事 |
| 两个 30 秒版本 → 选一版生成全曲 | 纯 Mock 使用采样。ACE-Step 可在本机编曲并保留选段扩写。云端由 Lyria 4 编曲，选定后由 Lyria 3.5 生成全曲 |
| 纯伴奏、参考导唱、全混音 | Mock 合成旋律和伴奏。ACE-Step 或 Gemini 生成整曲后在本机用 Hybrid Demucs 分轨 |
| 三张专辑封面 | Mock 使用程序绘图。Gemini 生成一张方图，另配两种本地色调，导出 3000×3000 RGB JPEG |
| 六件套 ZIP | 可下载；严格校验真实媒体；Mock 时间轴有明确标识 |
| Web 界面 | 四选二采集、3 个示例、8–15 秒哼唱录制/上传、人格与双版本选择、恢复任务、Wavesurfer 双轨试听、±6 半音实时移调、歌词替换与封面编辑 |
| 录唱／修音混音 | 支持 30 秒副歌、完整单曲和单段补录，录音或上传的干声经真实 DSP 处理 |
| 远程生成 | Gemini API 的文本、音乐、图像与可选音频校时已接入。缺少密钥时拒绝生成，失败不会回退到演示素材 |
| 防倒字 | 逐字词典声调、字数及尾韵校验已实现；并非旋律级防倒字证明 |

## 副歌编曲与试听

点封面上的哼唱、歌手、曲风、故事或编曲卡片可以直接编辑，也可以点「开始创作」查看全部设置。首页可以直接播放三段样曲。点「试试示例」可以沿用样曲的创作设置，也可以自己从四张图片卡中任选两到三项。点「副歌编曲」调整两版的乐器、录音空间和情绪曲线，再点「完成」回到首页。生成后可拖动波形，在同一时间点切换 A、B。进入全曲后，手机顶部可跳转到双轨、歌词、封面和发行。「我的作品」在当前浏览器保留最近八个项目的入口。

首页与空间配图由 ImageGen 生成，三首样曲用本地乐器采样演奏。首页题字使用 [Instrument Serif](https://fonts.google.com/specimen/Instrument+Serif) 的正体和斜体，授权见 [OFL](../frontend/public/studio/InstrumentSerif-OFL.txt)。

调性和速度默认自动匹配，可手动指定 24 种大小调以及 40–200 BPM。桌面并排显示 A、B 两版，手机可点标签切换。每版可独立切换轻奏或现场，点亮木吉他、电吉他、钢琴、贝斯、架子鼓。每版至少保留一件吉他或钢琴。切换曲风可更新推荐配器，点「恢复推荐」可重置调性、速度和两版乐器。

先点「复制 A 到 B」同步配器与演奏设置，再只改一项，就能比较它对声音的影响。下列选项分别作用于 A、B 两版。

| 维度 | 本地采样的演奏设计，模型编曲会参考这些偏好 |
| --- | --- |
| 演奏质感 | 琴弦摩擦只在选中吉他时可用，换把时偶尔出现轻微擦弦声。呼吸留白收短旋律句尾。节拍微移轻微改变起音时间，不改变 BPM。三个开关互相独立。 |
| 录音空间 | 干声录音棚保留直达声，小酒馆现场加入温暖短混响，街头弹唱模拟户外两侧墙面的稀疏反射。 |
| 情绪推进 | 克制叙事保持精简，逐渐铺开逐步增加演奏力度与音符密度，副歌爆发在试听约 12 秒后的首个小节起增强，扩展全曲后按歌词的副歌段落增强。 |

本机按词稿、调性、哼唱的音高和节奏排谱。调外音会向音阶靠拢，滑音和装饰音可能被简化。参考作品来自预设风格描述。哼唱不转写成文字，也不直接混入试听。播放器按乐谱标记当前字和和弦，点一句可跳转。

| 试听卡上的来源 | A/B 怎样生成 |
| --- | --- |
| 本地采样 · `sample` | 默认纯 Mock。用[单音采样库](../backend/app/samples/README.md)演奏，B 可改变旋律和节奏，无需模型或密钥 |
| 本机模型 · ACE-Step | 手机启动器检测到 `.data/ace/ready` 时默认设置 `ACE_INSTRUMENTAL=true`。本机通过 `cover-nofsq` 为两版各自编配伴奏 |
| 云端编曲 · Lyria 4 | Gemini 生成蓝图，服务端将本机演奏的纯器乐参考和各版编曲要求分别交给 `lyria-4`，不上传哼唱原声 |

后两种模型编曲模式共用一份主旋律与和弦谱。伴奏通过本机 Demucs 人声筛查后，再与本机演奏的主旋律混音。可先听第一版通过检查的结果，两版完成后才能选择。实际来源以各版的 `arrangement_source` 为准。旧项目保留已有音频，缺少来源记录时不推断模型。

### 双版本试听

生成后直接点「试听 A」或「试听 B」。再次点击暂停，切版时从相同位置继续。在「选版与编辑」中可看词、调整编曲或展开全曲。单独试听地址为 `/listen/<项目编号>`，仅使用当前工作台保存的器乐音频，打开页面不会触发生成。该链接包含项目编号，仅供可信设备使用。

## 在 Mac 上用 Gemini 创作

首次准备依赖见下节，另需 `.venv/bin/python -m pip install -r backend/requirements-gemini.txt`。双击 [启动 Gemini 创作.command](<../启动 Gemini 创作.command>)，按提示隐藏输入 [Gemini API Key](https://aistudio.google.com/apikey)。启动器会先检查文本模型，再打开本机 3002 端口。音乐和图片需要项目具备相应权限与计费额度。

启用云端编曲后，Lyria 4 [每次请求 0.10 美元](https://aistudio.google.com/docs/music-generation#audio-reference)，两版试听共 0.20 美元。再生成一次全曲和一张封面，音频与图片输出合计约 **0.3136 美元**，另计文字、输入、重试与可选操作。详见[启动、费用、数据流与限制](gemini.md)。

### 本机全曲扩写

手机预览在模型校验完成后使用 `acestep`。选定后，ACE-Step 参考器乐副歌向前后扩写。在 45–75 秒保留所选副歌，把其乐器主旋律放入导唱轨，单独听伴奏即可自行录唱。其余段落依赖模型生成与分轨，发行前应校准实际唱词与时间。安装与调研见[副歌调研](chorus-research.md)。

## 本地启动：无需付费 Key 或 Redis

要求 Python **3.11+**、Node.js **20.9+**、pnpm。开发验证使用 Python 3.12。Next.js 使用规格要求的 14.2 分支补丁版本；本项目当前仅面向本机开发，公开部署前另行评估支持周期及安全更新。

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
pnpm --dir frontend install --frozen-lockfile
bash scripts/dev.sh
```

打开 [试听页](http://localhost:3000) 和 [交互接口文档](http://localhost:8000/docs)。也可在另一个终端运行完整 HTTP 示例。

```bash
.venv/bin/python scripts/demo.py
```

这会调用蓝图、30 秒盲盒、完整扩展与发行接口，并下载 `output/demo/SoulComposer_Phase1_Demo.zip`。默认生成 180 秒全曲；API 和媒体存储于 `.data/`。该目录未纳入 Git；SQLite 元数据不通过 `/media` 暴露。

`backend/.env.example` 提供配置项，可复制为 `backend/.env`。`MOCK_MODE=true`、`TASK_BACKEND=local` 是默认值。`DATA_DIR` 覆盖值请使用绝对路径。Local 模式只启动一个 API 进程，不能加多个 Uvicorn workers；启动时会把未完成的本地任务标为 FAILED，以便重试。多进程任务使用 Celery 模式。

## Docker / Celery 模式

```bash
docker compose up --build
```

包括 Redis、API、Celery worker 和 Next.js。API 和 worker 共享数据卷，前端构建时配置反向代理到 backend。主机端口仅绑定 127.0.0.1。当前不包含用户认证、租户隔离、速率计费和运维任务回收机制，不应直接暴露到公网。

Docker 在本次环境中不可用，因此 Compose 文件提供但尚未运行验收；已验证本地线程池路径。任务有默认 660 秒租约，轮询、读取项目或提交新任务时会把过期任务标记失败并解锁；迟到的 worker 不能覆盖新任务。领取任务、提交资产与任务完成使用 SQLite 事务。独立 Redis/Celery 的进程硬杀场景仍需在部署环境实测。

## 测试与契约生成

```bash
cd backend
../.venv/bin/python -m pytest -q
cd ..
.venv/bin/python scripts/export_contracts.py
pnpm --dir frontend test:unit
pnpm --dir frontend typecheck
pnpm --dir frontend build
```

Pydantic 是数据类型的唯一来源：生成 `frontend/src/types/studio.ts`、`shared/studio.schema.json` 与 `shared/openapi.json`。修改模型后需重新生成；不要手改生成文件。

## API 简表

| 接口 | 行为 |
| --- | --- |
| `POST /api/v1/inspiration/decode-audio` | 浏览器解码失败且用户同意后，由工作台电脑转换音频并返回开头至多 15 秒单声道 WAV |
| `POST /api/v1/inspiration/reference-options` | 按歌手限定候选集，用曲风和哼唱特征在本地排序 |
| `POST /api/v1/inspiration/synthesize` | 重新分析录音，可带手选的 `reference_title`，返回包含编曲方向的 PersonaBlueprint |
| `POST /api/v1/studio/generate-hook-demos` | 返回 202/task_id，生成两段 30s WAV |
| `POST /api/v1/studio/expand-full-song` | 选择已有版本，生成全曲及三张封面 |
| `GET /api/v1/tasks/{task_id}` | PENDING/RUNNING/COMPLETED/FAILED、进度和结果 |
| `GET /api/v1/projects/{project_id}` | 项目蓝图与资产，可恢复刷新后的状态 |
| `POST /api/v1/studio/lyric-alternatives` / `replace-lyric` | 获取经校验的替选句／按版本保存歌词 |
| `POST /api/v1/studio/select-cover` / `redraw-cover` | 保存封面／异步重绘，保留原音轨 |
| `POST /api/v1/studio/prepare-recording` | 按作品版本准备所选调性的整曲录音伴奏，返回任务 |
| `POST /api/v1/studio/mix-vocal` | 接收 WAV 干声，异步制作 30 秒副歌或完整单曲 |
| `POST /api/v1/studio/suggest-timing` | 仅用户主动请求时分析指定音轨，返回建议时间，不保存或确认 |
| `POST /api/v1/studio/lyric-timing` | 保存逐句毫秒时间，人工确认绑定试听的母带 |
| `POST /api/v1/release/export-bundle` | 校验并生成六文件 ZIP；真人发行要求当前完整录唱和已确认时间 |

录唱接口的请求字段、幂等重试和错误恢复见 [录唱与发行 API](api-recording-release.md)。

可不传可选的 prompt/lyrics 字段，使用服务端蓝图。若传入，必须与已生成的项目内容一致，防止未经转译的歌手姓名绕过 Provider 边界。改词、选封面和重绘已经接入版本冲突校验。哼唱接口接受 8–15 秒非静音 WAV/FLAC；前端将浏览器支持的 MP3/M4A/WebM 等解码为单声道 WAV。后端实测波形、F0 和保守的节拍估计；无法确定 BPM 时返回空值，不声称检测出调性。本地合成器使用哼唱的音高和时值生成器乐引导旋律，按曲风编配。参考曲目来自人工整理的基调库，详见[手机录音与基调匹配](mobile-recording.md)。这里的“至少两项”允许三项或四项，按 PRD 的 `≥2` 判定。

## 音频、歌词与发行说明

- 母带与伴奏：44100 Hz、PCM_24、双声道；以采样帧数验证 `<50ms`，边界 50ms 拦截。
- 母带：pyloudnorm 测量至 -14 LUFS（容差 0.2 LU），4× 重采样估计真峰值 ≤ -1 dBTP。该估计不替代认证硬件计量。
- 封面：严格验证 JPEG/RGB/3000×3000。程序绘图无文字层；没有宣称图像 OCR 能证明任意外来图完全无字。
- LRC：`[mm:ss.mmm]` 三位小数为毫秒。参考曲初始化为估算时间，真人发行要求用户对照当前母带逐句确认。
- 导出文字如实记录 Mock/AI 参与与待核对署名，不保证平台通过、不替用户声明未经核实的权利。

实现参考：[Next.js 14.2 安全补丁说明](https://nextjs.org/blog/security-update-2025-12-11)、[pyloudnorm](https://github.com/csteinmetz1/pyloudnorm)、[SciPy resample_poly](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.resample_poly.html)。发行时请核对 [网易云音乐人](https://musician.163.com/) 当前提交要求。

## 三栏工作台试听

全曲扩展后进入 `/studio/{project_id}`。歌词定位与两条波形共享当前作品时间轴，导唱和伴奏共享 Web Audio 时钟。工作台的三种监听模式分别为 100%/100%、0%/100%、20%/100%。该播放器用本地 SoundTouch AudioWorklet 实时调整 ±6 半音，原始素材下载保持原调。录音室的调性另行选择，会生成等长伴奏，并用于录音监听、人声处理与真人发行。

`predev` / `prebuild` 从锁定依赖复制同源音频处理器和 MPL-2.0 许可证到 `frontend/public/audio/`；无需 CDN。实时移调需要支持 AudioWorklet 的本机或 HTTPS 环境。在局域网 HTTP 预览仍可播放原调双轨、切换监听和跳转。前端在取消加载、重试和离开工作台时释放音频资源。Mock 替选句为规则生成；任意原文不保证凑足三句。包含数字、外文或无法识别的汉字读音时拒绝认证，而非跳过验证。

## 录唱与真人发行

1. 从工作台进入录音室，选择「30 秒副歌」或「完整单曲」。需要换调时，在录音室选择半音并准备伴奏。新伴奏会替换旧调性的录唱结果，录音室按精确的选定片段播放，整曲可按 30 秒一段补录。
2. 在 HTTPS 或本机 localhost 使用麦克风。浏览器在授权前后都检查设备标签，可能识别出蓝牙通话风险。未命名设备显示为未知，网页无法确定 HFP 或实际麦克风采样率。同一局域网的 HTTP 预览可上传手机另录的干声。录音或上传应使用页面所示调性与范围，干声避免混入伴奏。
3. 延迟可用三次回环实测、手动输入或选择未校准。正偏移裁除开头的延迟并需要补足尾部，负偏移在开头补静音。浏览器把对齐后的 WAV 提交给 DSP，并随同登记偏移来源。本浏览器可恢复整曲草稿，缺少片段时无法提交。导入整曲后可首次接入麦克风补录一段，取消或采集失败会保留旧段，成功后只替换选中的段。
4. 点击「制作录唱成品」。处理使用轻度降噪、针对稳定音高的轻修音和 Pedalboard 人声效果链。修音默认 0.35，可调 0–0.8。它不分析演唱咬字或自动校对歌词。副歌成品可播放，也可下载含音频、封面和滚动歌词的离线 HTML 分享卡。
5. 整曲完成后打开「发行准备」。对照当前录唱母带逐句核对时间，填写署名，确认当前封面和「真人录唱母带」，生成并下载六件套 ZIP。重开项目可从「上次已校验发行包」下载原 ZIP。更改署名、母带选择或歌词时间后，先前的链接会隐藏。新整曲录唱需要重新确认时间并打包。ZIP 由用户自行提交至平台。

`MOCK_MODE=true` 禁用云端计费。默认 `LOCAL_MUSIC_ENGINE=sample`，安装本地模型后也可使用 ACE-Step。录唱 DSP 处理实际提交的干声。参考母带单独标注。Gemini 模式可手动发起逐句校时，仍需对照所选母带确认。平台提交由用户完成。

手机预览请双击 `启动手机试听.command`，在同一可信 Wi-Fi 下打开显示的 HTTPS 首页。点「哼唱旋律」→「开始哼唱」才会请求麦克风，录满 8 秒可以结束，15 秒自动结束并识别。保留音频文件导入，确认后才发送选段。手机直录需要受信任的 HTTPS，证书配置和网络变更请参阅[手机录音指南](mobile-recording.md)。
