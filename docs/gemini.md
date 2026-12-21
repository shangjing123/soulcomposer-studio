# Gemini 蓝图与 Lyria 云端编曲

本机保留两套入口。普通演示默认使用 Mock 和项目根目录的 `.data/`。付费创作使用独立的 `.data/gemini/`、前端构建目录 `.next-gemini` 和本机端口 3002、8002。切换模式后请在对应入口打开原来的项目。Gemini 生成失败不会自动切换到演示素材。

## 在 Mac 启动

1. 在 [Google AI Studio](https://aistudio.google.com/apikey) 准备一个具有音乐和图像生成权限、已设置计费的项目密钥。请勿将密钥写进聊天、前端变量、命令参数或 Git。
2. 本机已装好依赖时，双击根目录的 [启动 Gemini 创作.command](<../启动 Gemini 创作.command>)。按提示粘贴密钥，终端隐藏输入，仅此次运行有效。也可在未跟踪的 `backend/.env` 中设置 `GEMINI_API_KEY`。使用启动器时可保留该文件里的 `MOCK_MODE=true`，启动器只给自己的后端进程开启真实模式。
3. 启动器查询文本模型，检查本地模型，随后打开 [本机工作台](http://127.0.0.1:3002)。查询成功只表示文本模型可访问。音乐、封面和校时权限分别在实际调用时确认。当前端收到 `creation_mode=gemini` 和 `capabilities.cloud_arrangement=true` 时，首页显示「Gemini · Lyria 4」和试听费用。按 Ctrl+C 停止。
4. 首次测试建议先选「城市民谣」并写一段短文，生成两段试听。跟着器乐旋律核对词稿与和弦后，再点「就用这版，展开完整歌曲」。进入工作台听分轨、检查歌词、检查封面，再录唱或导出参考曲。

若在新电脑上安装，需先准备 Python 3.12、Node.js 20.9+ 和 pnpm，再在仓库根目录执行以下命令。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-gemini.txt
pnpm --dir frontend install --frozen-lockfile
.venv/bin/python scripts/gemini_setup.py --prepare
.venv/bin/python scripts/gemini_setup.py --start
```

`--prepare` 首次从 PyTorch 下载约 319 MiB 的 [Hybrid Demucs 权重](https://docs.pytorch.org/audio/stable/tutorials/hybrid_demucs_tutorial.html)，之后可复用本机缓存。已配置密钥时，可用 `.venv/bin/python scripts/gemini_setup.py --check` 单独查询文本模型。普通 Docker 镜像使用基础依赖，未包含分轨模型，当前真实模式按本机启动器验收。

## 用已有词曲单独编曲

对已有本机作品，可直接运行以下命令，替换项目编号后使用。第一条仅离线检查，第二条经终端确认后才会请求编曲。无需重录或再请求一次文字模型。密钥只在本机隐藏输入。

```bash
.venv/bin/python scripts/arrange_saved_chorus.py proj_你的项目编号 --check
.venv/bin/python scripts/arrange_saved_chorus.py proj_你的项目编号
```

工具以只读方式访问本机项目，独立导出到 `output/chorus/Lyria-4/`。每版的 `hook` 是完整器乐试听，`backing` 和 `melody` 是混音前的分轨。LRC 沿用原词稿。原项目保持不变。两版成功结果按项目和请求缓存，可单独重试失败的一版。

在工作台新建项目时，分成 4–6 行、每行最多 18 字、共不超过 66 字的中文词稿会作为定稿保留。提交短文时，文字模型依据意象创作歌词。

## 调用和费用

使用 [Gemini API](https://ai.google.dev/gemini-api/docs/interactions-overview) 的 Interactions 接口。服务端设置 `store: false`，只通过请求头传密钥。以下按 [Google 标准在线价](https://aistudio.google.com/docs/pricing) 估算，实际以项目账单为准。启用云端编曲后，点击「生成两版副歌」即会请求付费音乐生成。

| 操作 | 模型与调用方式 | 估算美元 |
| --- | --- | ---: |
| 音乐人格、曲式、歌词、乐评、手记、封面描述 | 一次 gemini-3.1-flash-lite，按用量 | 文本输入每百万 token 0.25，输出 1.50 |
| 两版器乐试听 | [lyria-4](https://aistudio.google.com/docs/pricing#lyria-4) 各一次，按请求收费 | 2 × 0.10 = 0.20 |
| 选定后生成全曲 | 一次 [lyria-3.5](https://aistudio.google.com/docs/pricing#lyria-3-5) | 0.08 |
| 三版封面 | [gemini-3.1-flash-lite-image](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite-image) 生成一张 1K 图，本地加两种配色 | 0.0336 |
| 改词、可选校时、封面重绘 | 分别按用户主动触发的请求计费 | 另计 |
| 分轨、变调、录音、修音、混音、母带、ZIP | 本机执行 | 无 API 费用 |

**只听两版**约 0.20 美元加蓝图文字费用。**继续生成全曲和封面**再增加约 0.1136 美元。按每项一次成功、无缓存计算，全流程音频和图片输出合计 **0.3136 美元**，另计输入、文字和可选操作。打开已有作品或重新播放不会购买新的编曲。仅有蓝图时，点「生成两版试听」才继续生成。旧版服务或本地演奏不套用 Lyria 4 价格。更换 `GEMINI_TEXT_MODEL` 后按所选型号核算。

已经解码验证的音频和封面按项目与请求内容缓存在数据目录的 `gemini-cache/`，不会通过媒体 URL 公开。封面失败后重试相同请求可复用全曲。网络超时、返回不合格、重新提交素材或重绘都可能再次产生费用。应用不会自动重发失败的计费请求。请勿将无登录保护的付费服务部署到公网或在代理中开放给局域网。

## 音轨和数据

同一创作请求的文本草稿按项目、模型、提示和输出结构缓存在本机 `gemini-cache/`。歌词或音乐参数未通过本地检查时，可用原请求重新校验，不会向 Google 重发同一份已缓存的文本请求。修改输入后新建作品会产生新请求。缓存可能包含歌词和私人创作内容，请勿分享整个数据目录。

如果文字生成成功但 Lyria 报 429，请先检查 [Google AI Studio 项目等级](https://aistudio.google.com/projects) 和 [模型额度](https://ai.dev/rate-limit)。[Lyria 4 仅供付费层使用](https://aistudio.google.com/docs/music-generation#audio-reference)。免费层额度为零时，重复提交无法解决。在本机 Gemini 入口点击「继续上次创作」可查看已保存的词稿和试听。再次提交未完成的编曲或全曲请求可能产生新费用。

- 文字模型收到文字素材、参考偏好和哼唱的音高摘要。原始哼唱保留在本机。生音提示使用曲风、乐器、声部、速度、音高、歌词等信息，并过滤输入的歌手名与内置歌手名。此检查无法替代版权核实。
- **器乐试听**按 [Lyria 4 纯器乐参考要求](https://aistudio.google.com/docs/music-generation#audio-reference)，本机从同一份乐谱演奏主旋律，编码成 24 kHz 单声道 16 位 WAV。两次编曲请求分别携带器乐参考和配器、速度、和弦等说明，不发送用户录音和歌词。返回的伴奏须通过时长、有效信号和本机 Demucs 人声筛查，再与原乐器主旋律混音。筛查可能误判，需试听检查节拍、和声和串音。
- **全曲**另发一次 Lyria 3.5 请求。沿用所选副歌的歌词与配器方向，新作品提供选中乐谱的音高和时值，历史带唱作品仍从人声提取提示。全曲重新生成，旋律、调性、时长及中文咬字需要试听。项目接收 150–210 秒全曲，超出范围会提示用户，避免自动再付一次费用。换词后不会自动重唱。
- 导唱为本机分离结果，伴奏取原混音与导唱的差值，可能有串音。封面本地放大为 3000×3000 RGB JPEG，导出前请目视检查文字和水印。
- 默认录唱和修音只在本机处理。点击「用 Gemini 预填歌词时间」后，才向 Gemini 发送歌词和选中音轨的 16 kHz 单声道 FLAC。选参考母带时发送分离的导唱，选真人母带时发送处理后的人声。两种母带的校时分别保存。预填结果必须试听，真人发行要求逐句确认。
- 六件套 ZIP 的媒体规格由程序校验。AI 参与说明、署名、授权和平台要求应在提交前核实。应用不会向平台代为发布。

## 已有项目和旧数据目录

早期版本未指定 `DATA_DIR` 时，部分项目可能写入仓库上一级的 `.data/`。现在默认在仓库内。已有自定义目录仍可通过 `backend/.env` 的 `DATA_DIR` 指向原来的绝对路径后启动普通演示服务。迁移前请停服并备份整个原目录，保留 SQLite 数据库和相对媒体路径，避免覆盖现有项目。独立 Gemini 启动器始终使用仓库内的 `.data/gemini/`。

## 验收边界

`backend/tests/test_gemini.py` 在 Google HTTP 边界注入测试响应。`frontend/scripts/test-cloud-arrangement.cjs` 离线检查计费提示、编曲来源、收起和回听，以及打开旧蓝图时不自动生成。录音组件测试位于 `frontend/scripts/test-recording-races.cjs`。只有使用已开通权限的真实项目，才能确认对应地区的可用性、实际计费和生成作品质量。
