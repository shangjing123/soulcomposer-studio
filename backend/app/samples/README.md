# 本地副歌试听采样库

这里仅收录单个琴音和鼓击。原始录音采用 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。每个文件的原始下载地址与版本都记录在 [sources.json](sources.json) 中。

| 文件前缀 | 数量 | 来源 |
| --- | ---: | --- |
| acoustic, piano | 15 + 14 | [Meta Open Sound 乐器采样](https://github.com/facebookincubator/Meta-open-sound/tree/514c926efecdb3c7812bf00eedf8e5c8d61dd681/systems/instruments) |
| electric | 17 | [FreePats FSBS Clean](https://github.com/freepats/electric-guitar-FSBS-clean) |
| bass | 12 | [FreePats Electric Bass YR](https://github.com/freepats/electric-bass-YR) |
| kick, snare, stick, hat, open, crash | 12 | [Karoryfer Big Rusty Drums](https://github.com/sfzinstruments/karoryfer.big-rusty-drums) |

本项目将单音转成单声道，裁去起始静音，调整电平与尾音，以 32 kHz Ogg Vorbis 存储。旋律乐器的数字后缀为 MIDI 音高，鼓组后缀为交替演奏的采样编号。播放器按音符移调，在 44.1 kHz 下混合成双声道，试听文件写为 24 位 WAV。

本地的 A、B 两版使用相同的旋律、和声及速度。用户选定的乐器负责伴奏与旋律提示，不合成人声。真实音乐服务只接收编曲文字指令，不上传这些采样。
