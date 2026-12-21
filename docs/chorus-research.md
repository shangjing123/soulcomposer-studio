# 副歌为什么听起来像练习曲

## 早期手机入口的追踪

手机预览脚本原来强制开启演示模式。选好配器后，服务端经 `get_providers` 进入 `MockMusicProvider` 和 `room_player.render_band`。乐器采样可以发出逼真的拨弦声，但它不知道一句歌词有几个字，哪里要换气，哪一个字是主角。

实际检查的一次输入，速度为 93 BPM，提取得到 19 个音、19 拍。计入循环间的 0.25 拍停顿，演奏一轮约 12.42 秒，30 秒内出现两次完整循环和一截开头。A、B 使用同一套音高与拍长，少数音做了变化。音高跟踪中还出现了相邻音相差 11 个半音的跳进。把识别误差、滑音和装饰音都当成必须演奏的主旋律，容易听到机械的上下跳动。

另一个问题在上游。原有本地词稿只取前三个片段，给每句加相同尾词，可能正好丢掉最值得记住的结尾。最后的乐器渲染器也没有用到这些词。手机上这次试听并未调用 Google 的歌曲模型。单独的 Gemini 入口原有 [Lyria 3 Clip](https://ai.google.dev/gemini-api/docs/music-generation) 才是 30 秒音频生成路径。

## Suno 公开了什么

- [Song Maker](https://suno.com/tools/song-maker) 把词和风格分开，风格描述可以包括速度、乐器、嗓音。每次出两份结果供比较。
- [Audio Uploads](https://help.suno.com/en/articles/6141569) 允许用短录音起步，通过 Cover 或 Extend 延伸创作。[录音示例](https://help.suno.com/en/articles/2477633) 展示了如何选择从哪个位置继续。
- [Song Editor](https://help.suno.com/en/articles/6141505) 可以为新段落设拍数，按拍数写词，试听两版后保留或重做。对我们的启发是以完整乐句为编辑单位，保留用户已经喜欢的部分。

这些资料可以验证交互流程。无法据此判断 Suno 内部网络、采样次数、是否先写 MIDI、是否有固定的副歌打分公式。

## 哪些开源路线值得用

| 资料 | 具体机制 | 对驻唱创作的意义 |
| --- | --- | --- |
| [TeleMelody · EMNLP](https://aclanthology.org/2022.emnlp-main.364/) | 由歌词推导调性、和弦、节奏和终止式，再生成旋律 | 做到某个重音、句尾停顿可修改，需要有乐句层的可编辑表示 |
| [ROC · IJCAI](https://www.ijcai.org/proceedings/2024/853) | 用生成的旋律片段建库，依据歌词结构和和弦检索、筛选、重排，考虑重复句共用旋律 | 短乐句可以复用，起承转合和上下句的关联决定它听起来像一首歌还是循环伴奏 |
| [YuE2](https://github.com/multimodal-art-projection/YuE) | 先把旋律与和弦显式写出来，允许在渲染前修改 | 如果要求锁定某四小节或逐音编辑，这是更合适的研究路线。本次未跑其权重 |
| [ACE-Step 1.5 论文](https://arxiv.org/abs/2602.00744) · [推理文档](https://github.com/ACE-Music/ACE-Step-1.5/blob/main/docs/en/INFERENCE.md) | 语言模型规划音乐，扩散 Transformer 生成音频表示，解码成人声与乐器混合的波形。可以提供歌词、描述、速度、调性和参考音频 | 可做本机演唱、重新编曲和局部扩写。音频语义码不是逐音可编辑的乐谱 |
| [LeVo](https://arxiv.org/abs/2506.07520) | 同时建模人声与伴奏的混合表示和分轨表示，并用偏好对齐优化音乐性与指令遵循 | 长期可对比原生双轨和现有的生成后分离。当前导唱分离仍可能串音 |
| [HeartMuLa 推理代码](https://github.com/HeartMuLa/heartlib/blob/main/src/heartlib/pipelines/music_generation.py) | 所查管线支持标签和歌词，该版本传入 ref_audio 时会抛未实现异常 | 可作为有词演唱的比较对象，不适合直接承诺支持哼唱参考 |

## 先按乐句写，再听声音

以 4/4、93 BPM 为例，30 秒只有 46.5 拍。8 小节约 20.65 秒，12 小节约 30.97 秒。把 12 小节硬塞进去会有截断尾字的风险。可以先按 8 小节的主干加 3 小节应答来试写，余下约 1.61 秒留给拾音或尾响。以下为制作思路，生成模型不会逐拍执行。

| 乐句 | 拟写法 | 听什么 |
| --- | --- | --- |
| 1–2 小节 | 接近说话的低音区，唱出一件事 | 能否听清人称和动作 |
| 3–4 小节 | 用更短的回答句收束，末字延长 | 第一遍能不能记住这几个字 |
| 5–6 小节 | 乐器接一句，下一句换音区，交代动作或矛盾 | 有没有呼吸，鼓和吉他是否抢走字头 |
| 7–8 小节 | 回来唱同一个关键词，保留辨识度，改变力度 | 第二遍能不能预判唱到哪里 |
| 9–11 小节 | 最后一次转折，旋律落稳，给尾音空间 | 故事是否多了一层意思，尾字有没有被剪掉 |

中文复核需要分两步。先看字数、词组边界、韵母和口语重音，再听实际演唱的音高与断句。替换歌词时保持字典声调轮廓只能降低一部分风险，变调、多音字、一字多音和演唱咬字仍需试听。

## 这次工作台的取舍

本机部署 [acestep.cpp](https://github.com/ServeurpersoCom/acestep.cpp/blob/dea01b490beb0a58dfd6d4b8d37bfb8392236176/docs/ARCHITECTURE.md)。旧作品保留原音频和来源。制作一首新歌时，只将歌手偏好翻译为音域、音色、发声、句法和动态。参考曲目基于手工风格标签，未接入完整歌手曲库，也没有向模型传送明星姓名或原唱录音。

- 两版共用副歌词稿。本地词稿可填 4–6 行，每行最多 18 字、合计最多 66 字。短文由本地规则分句，没有文字时用示例词稿。点「改词再编」可重新填词。
- `phrase_score.compose_hook` 从分段音高、拍长、调式、中文声调、重复句和尾韵构造乐句，按强拍和长音选择和弦。哼唱不转写，滑音和装饰音可能被量化。
- 默认纯 Mock 使用 `LOCAL_MUSIC_ENGINE=sample`，由 `instrumental_hook.play_score` 读取单音乐器和鼓组采样。A 优先参考哼唱，B 可改变切分、音区与落音。
- 模型编曲使用 `locked_score`。两版共用主旋律、歌词起点和和弦。如果能把哼唱音高摘要与蓝图中的音符对上，乐谱还会参考每个音的发声长度和停顿。锁定的是本机演奏的主旋律，生成的伴奏仍可能偏离原定节拍或和声。
- 手机启动器检测到 `.data/ace/ready` 后，默认采用 `LOCAL_MUSIC_ENGINE=acestep` 和 `ACE_INSTRUMENTAL=true`。两版分别用本机乐队伴奏草稿、调性、速度、和弦和演奏偏好驱动 `cover-nofsq`。模型在本机生成伴奏，设备推理串行执行。若显式设置 `ACE_INSTRUMENTAL=false`，试听使用采样，ACE-Step 仍可扩写全曲。
- 云端由 Gemini 生成蓝图。按 [Lyria 4 的器乐参考规范](https://aistudio.google.com/docs/music-generation#audio-reference)，A、B 分别上传本机演奏的纯器乐主旋律和编曲说明。用户哼唱原声与词稿不进入这两个音频请求。每版 0.10 美元，详见[费用表](gemini.md)。
- 两条模型路径均用 `arrangement_mix` 检查伴奏。本机 Demucs 估计人声成分，用于拦截可疑片段。通过后，从伴奏中消除可识别的同步参考音副本，平衡两轨响度。主旋律出现时稍微压低伴奏中央的中频，给吉他或钢琴的起音留出位置。最后与本机乐器主旋律混音。校验不能替代听音。
- 播放器按乐谱逐字标记，和弦每四拍更新，点句可跳转。模型路径中任一版先完成即可试听，两版都完成后按 A、B 顺序保存。旧带唱作品保留原音频。对比时先锁定调性和速度，切换到同一时间点，听句尾是否有空间、乐器是否抢主旋律。
- 选定后才展开全曲。ACE-Step 在前后扩写，将选定副歌的乐器主旋律放入导唱轨，可静音。云端将乐谱和歌词作为提示交给 Lyria 3.5 重新生成。实际录唱时间轴需要逐行核对。

## 在另一台 Apple Silicon Mac 复现

本地模型和二进制文件不提交到 Git。项目本身需先完成 Python 3.12、前端和本机分轨依赖安装。以下命令使用固定的 [C++ 实现](https://github.com/ServeurpersoCom/acestep.cpp/tree/dea01b490beb0a58dfd6d4b8d37bfb8392236176) 与 [GGUF 权重](https://huggingface.co/Serveurperso/ACE-Step-1.5-GGUF/tree/666ac70204440867d8c01ba4b119cc79c95b370a)。在项目根目录执行。模型文件总计约 5.65 GB。

```bash
set -e
mkdir -p .tools/ace .data/ace/models
git clone https://github.com/ServeurpersoCom/acestep.cpp.git .tools/ace/source
git -C .tools/ace/source checkout dea01b490beb0a58dfd6d4b8d37bfb8392236176
git -C .tools/ace/source submodule update --init --recursive
.venv/bin/python -m venv .tools/ace/build-env
.tools/ace/build-env/bin/pip install 'cmake>=3.30,<4' ninja
export PATH="$PWD/.tools/ace/build-env/bin:$PATH"
cmake -S .tools/ace/source -B .tools/ace/build -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON -DBUILD_SHARED_LIBS=OFF
cmake --build .tools/ace/build --target ace-synth ace-lm -j4
base=https://huggingface.co/Serveurperso/ACE-Step-1.5-GGUF/resolve/666ac70204440867d8c01ba4b119cc79c95b370a
for model in vae-BF16.gguf Qwen3-Embedding-0.6B-Q8_0.gguf acestep-v15-turbo-Q8_0.gguf acestep-5Hz-lm-1.7B-Q8_0.gguf
do
  curl -fL --retry 4 -C - "$base/$model" -o ".data/ace/models/$model"
done
.venv/bin/python -m pip install -r backend/requirements-acestep.txt
curl -fL --retry 4 -C - https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small-q5_1.bin -o .data/ace/whisper-small.bin
.venv/bin/python scripts/verify_acestep.py
bash 启动手机试听.command
```

脚本校验四个音乐权重及本地语音识别权重的 SHA-256。通过后写入 `.data/ace/ready`，手机服务下次启动采用本地模型。建议仅使用单个本地后端进程，内存有限时两版顺序生成。健康检查的 `creation_mode` 应为 `acestep`。兼容字段 `mock_mode=true` 表示该入口禁用云端收费服务，具体编曲来源以每版的 `arrangement_source` 为准，取值为 `ace-step`、`lyria-4` 或 `sample`。原有样本工程不自动重算，收起试听窗口不会取消后台任务。


## 旧版带唱实验记录

以下数据只对应旧版带唱管线。当前器乐试听须单独测量，不能沿用这组耗时或听感结论。

早期基线测试机为 8 GB 统一内存的 M2。经由手机 HTTPS 服务，在 iPhone 13 视口中恢复作品、改为六句副歌、沿用哼唱与原配器再创作。实测第 109 秒 A 版已可以播放，B 版仍在生成，第 156 秒两版都可播放。生成期间也有测试进程运行。这是一组带哼唱的实测值，不能当作每次的固定等待上限。A 版通过后通过任务接口发布，B 若失败，同一蓝图下重试会检查 A 的路径、规格、指纹与文件校验值再复用。

| 实测文件 | 时长 | 集成响度 | 真峰值估计 |
| --- | ---: | ---: | ---: |
| 六句 A | 30 秒 | -14.00 LUFS | -3.11 dBTP |
| 六句 B | 30 秒 | -14.00 LUFS | -1.61 dBTP |
| 前一轮四句 B 扩写 | 150 秒 | -14.00 LUFS | -2.65 dBTP |

以上为 44.1 kHz、24 位立体声 WAV 的测量。手机快速试听另编码为 AAC。全曲、导唱和伴奏各 150 秒。抽听六句 B 时，电吉他与贝斯衔接清楚，最后一次回唱落在最后两秒。六句 A 的第三句有咬字不清。语音识别只用于辅助筛选，不应据此承诺唱准所有歌词、完全复现哼唱或精准遵守每件乐器。静音、漏唱整段、尾词缺失、唱词被错认都可能导致重试。
