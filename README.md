<p align="center">
  <img src="site/assets/studio.png" alt="声律工坊首页，包含哼唱旋律、参考歌手、曲风情绪、文字故事和副歌编曲入口" width="920">
</p>

<h1 align="center">声律工坊 · SoulComposer Studio</h1>

<p align="center">
  一款在自己电脑上运行的中文歌曲创作与录唱工作台。<br>
  从一段哼唱或几行文字出发，试听两版副歌，选一版写完全曲，再录下自己的声音。
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-306998?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/Node.js-20.9%2B-339933?style=flat-square&amp;logo=node.js&amp;logoColor=white" alt="Node.js 20.9+">
  <img src="https://img.shields.io/badge/local--first-SQLite-168f91?style=flat-square&amp;logo=sqlite&amp;logoColor=white" alt="本地 SQLite">
  <img src="https://img.shields.io/badge/local%20mode-no%20API%20key-5149aa?style=flat-square" alt="本地采样无需 API Key">
  <a href="https://github.com/shangjing123/soulcomposer-studio/actions/workflows/pages.yml"><img src="https://github.com/shangjing123/soulcomposer-studio/actions/workflows/pages.yml/badge.svg" alt="GitHub Pages"></a>
</p>

<p align="center">
  <a href="https://shangjing123.github.io/soulcomposer-studio/"><strong>在线交互试听</strong></a>
  ·
  <a href="#五分钟安装"><strong>五分钟安装</strong></a>
  ·
  <a href="https://github.com/shangjing123/soulcomposer-studio/issues"><strong>反馈问题</strong></a>
</p>

> [!NOTE]
> 在线版可以试听《雨夜末班车》的两种配器、拖动进度并查看工作台截图。两段音频由本地乐器采样预先生成。网页不申请麦克风权限，不收集 API Key，也不连接你的本地项目。要录自己的声音，请安装本地版。

> [!IMPORTANT]
> **实验性版本。** 默认使用本地采样和规则词稿。选用云端服务时，相关素材会发给对应服务商，并可能产生费用。请勿将本地工作台直接开放到公网。导出发行包后仍需自行核对素材授权、署名和歌词时间。

## 什么是声律工坊？

写歌时，有人先想到一句词，有人先哼出一段旋律。声律工坊把这两种起点放进同一个工作台。你可以用手机录一小段哼唱，补上场景或曲风，先听 30 秒，再决定要不要继续做整首歌。

默认模式使用本机的单音采样库和 SQLite。编曲、双轨试听、录唱和导出都可以在本地进行。桌面版无需注册账号，也可以选择 [ACE-Step 本机模型](docs/chorus-research.md) 或[云端生成](#api-keys)。

## 五个组成部分

| 组件 | 日常用途 | 产出 |
| --- | --- | --- |
| [灵感采集](frontend/src/components/inspiration/InspirationGrid.tsx) | 从歌手、曲风情绪、文字故事、哼唱中任选两项 | 创作设定与旋律轮廓 |
| [副歌编曲](frontend/src/components/inspiration/BandPanel.tsx) | 设置调性、速度、乐器、空间和情绪变化 | 两版 30 秒器乐试听 |
| [词曲工作台](frontend/src/components/studio/StudioWorkspace.tsx) | 选版扩写、逐句听词、切换导唱和伴奏、挑选封面 | 全曲音轨、词稿和封面 |
| [录音室](frontend/src/components/studio/RecordingRoom.tsx) | 跟伴奏录唱、上传干声、单段补录或调整修音强度 | 副歌试听卡或完整录唱 |
| [发行准备](frontend/src/components/studio/ReleasePanel.tsx) | 核对歌词时间、母带、封面与署名 | 包含六个文件的 ZIP |

本地工作台会保存任务进度。可从「我的作品」回到最近打开的项目。导出不会自动向音乐平台投稿。

## 在线演示与本地安装

| 功能 | GitHub Pages 在线演示 | 本地安装 |
| --- | --- | --- |
| 听两种编曲 | 固定样曲，可在同一时间点切换 A / B | 根据自己的素材生成两版 |
| 调整乐器与空间 | 查看设置截图 | 分别编辑 A 版和 B 版 |
| 录音、导入与编辑 | 无需麦克风或上传文件 | 支持哼唱、录唱、改词与补录 |
| 混音与导出 | 查看双轨工作台 | 可下载音频、歌词、封面和发行包 |
| 数据与密钥 | 播放状态随页面刷新重置 | 保存到本机，使用云端服务时按需配置密钥 |

## 环境要求

- Python 3.12、Node.js 20.9 或更高版本、pnpm 和 Git。
- 支持 Web Audio 的现代浏览器。录音请使用本机 localhost 或受信任的 HTTPS 连接。
- 默认启动方式使用本地任务队列，无需 Redis、Docker、显卡或 API Key。

| 组件 | 项目版本 |
| --- | --- |
| Python / FastAPI | `3.12` / `0.115.12` |
| Next.js / React | `14.2.35` / `18.3.1` |
| pnpm | `10.20.0`，见 [package.json](frontend/package.json) |
| 音频处理 | [Python 依赖清单](backend/requirements.txt) |

已安装 Node.js 和 npm 的用户可用下列命令准备 pnpm。

```sh
npm install --global pnpm@10.20.0
pnpm --version
```

## 五分钟安装

在 macOS 或 Linux 上打开终端。首次下载依赖所需时间取决于网络速度。

```sh
git clone https://github.com/shangjing123/soulcomposer-studio.git
cd soulcomposer-studio
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
pnpm --dir frontend install --frozen-lockfile
bash scripts/dev.sh
```

### 打开声律工坊图形界面

打开 [本地工作台](http://localhost:3000)，点「样曲库」，选「雨夜末班车」，使用示例后点「生成两版副歌」。首次体验可以跳过麦克风授权。

- **灵感创作** 可以编辑素材，或录下 8–15 秒的原创旋律。
- **编曲室** 可以把一版的配器复制到另一版，再单独修改一种乐器。
- **样曲库** 提供三组起点。使用示例会替换当前灵感和配器。
- **我的作品** 可以恢复当前浏览器最近访问的作品。

按 Ctrl+C 停止服务。手机录音的局域网和证书设置见[手机录音指南](docs/mobile-recording.md)。

### 从命令行使用声律工坊

保持工作台运行，在项目根目录另开一个终端。

```sh
curl -fsS http://127.0.0.1:8000/api/v1/health
.venv/bin/python scripts/demo.py
```

默认健康检查应显示 `creation_mode` 为 `mock`。示例脚本会生成两段试听，选 A 版扩展成 180 秒参考曲，然后检查并下载 `output/demo/SoulComposer_Phase1_Demo.zip`。接口参数见[本地 API 文档](http://127.0.0.1:8000/docs)。

<a id="api-keys"></a>

### 填写 API Key（可选）

复制[配置模板](backend/.env.example)后，只编辑本机的 `backend/.env`。下面的命令会保留已有配置。

```sh
(umask 077 && cp -n backend/.env.example backend/.env)
```

```dotenv
GEMINI_API_KEY=
KILO_API_KEY=
```

| 变量 | 对应入口 | 怎样启用 |
| --- | --- | --- |
| `GEMINI_API_KEY` | Gemini 文本、Lyria 编曲与封面生成 | 在 [Google AI Studio](https://aistudio.google.com/apikey) 获取密钥，按下列命令启动 |
| `KILO_API_KEY` | 手机创作的 Kilo 网关 | 配好局域网 HTTPS 和相应模型后，在 Mac 上运行 [启动手机创作.command](启动手机创作.command) |

两个密钥相互独立。只填需要的那一个，保存后重启对应服务。默认的 `bash scripts/dev.sh` 仍使用本地采样。不要把密钥填入示例文件、前端源码、GitHub Pages 或 Issue。

```sh
.venv/bin/python -m pip install -r backend/requirements-gemini.txt
.venv/bin/python scripts/gemini_setup.py --start
```

Gemini 启动器也支持临时隐藏输入。独立工作台使用 [127.0.0.1:3002](http://127.0.0.1:3002)。模型权限、费用与数据流见 [Gemini 指南](docs/gemini.md)。

## 如何使用各个组件

### 从一段故事开始

选「城市民谣」，在「文字故事」写下一件具体的小事。可以试试这两句。

```text
末班车刚拐出车站，车窗就起了雾。
我在玻璃上写下你的名字，到站前又擦掉了。
```

如果已经有旋律，可以录一段清晰的哼唱。保留自然换气，尽量避开背景音乐。工作台会分析音高和节奏，器乐试听里不会混入原始哼唱。

### 试听和选择编曲

在「副歌编曲」里让 A 版只用木吉他，再给 B 版加上贝斯和架子鼓。播放到第一句收尾时切换版本，听听鼓点有没有挤掉换气的位置。选定喜欢的版本后再展开全曲。

### 录下自己的声音

进入双轨工作台，点一句歌词定位到需要练习的地方。先听完整导唱，再换成弱导唱或纯伴奏。需要换调时，在录音室内先准备对应调性的伴奏。戴耳机录一遍，唱错的段落可以单独补录。

### 导出发行包

录完整曲后，选择真人录唱母带，逐句核对歌词时间，填写署名并确认封面。下载的 ZIP 包含母带、纯伴奏、LRC 歌词、3000 × 3000 封面、填报指南与制作手记。更多操作见[使用手册](docs/studio-guide.md)和[录唱与发行 API](docs/api-recording-release.md)。

## 本地数据与输出

| 内容 | 默认位置 |
| --- | --- |
| 项目与任务记录 | `.data/state.sqlite3` |
| 音轨、封面和导出素材 | `.data/media/` |
| Gemini 独立工作台 | `.data/gemini/` |
| 手机创作与录唱 | `.data/phone-studio/` |
| 命令行示例 | `output/demo/` |
| 云端密钥 | `backend/.env`，仅本机 |

这些路径已加入 [.gitignore](.gitignore)。备份项目时注意保留数据库和对应媒体。分享导出文件前，请检查其中的录音、歌词、署名与制作手记。

## 许可与第三方素材

本仓库暂未为原创代码指定许可协议。乐器采样的来源与 CC0 说明见[采样库](backend/app/samples/README.md)。字体授权见 [Instrument Serif](frontend/public/studio/InstrumentSerif-OFL.txt) 和 [马善政](frontend/public/studio/MaShanZheng-OFL.txt)。音频处理器的许可证由[前端准备脚本](frontend/scripts/prepare-audio.cjs)随依赖复制。

## 参与贡献

欢迎通过 [Issues](https://github.com/shangjing123/soulcomposer-studio/issues) 提交复现步骤、系统版本和脱敏后的错误信息。请用合成音频复现录音问题，避免附上真实密钥、私人链接或未公开的作品。

```sh
(cd backend && ../.venv/bin/python -m pytest -q)
pnpm --dir frontend test:unit
pnpm --dir frontend typecheck
pnpm --dir frontend build
```
