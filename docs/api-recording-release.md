# 录唱与发行 API

API 默认运行于 `http://127.0.0.1:8000`。安装后执行 `bash scripts/dev.sh`，在 `http://localhost:8000/docs` 查看交互式定义。也可单独启动 API：

```bash
DATA_DIR="$PWD/.data" MOCK_MODE=true .venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

前端在构建时将同源的 `/api/v1` 和 `/media` 转发到 `API_INTERNAL_URL`。端口有冲突时，调整 API 监听端口和前端构建变量。开发默认使用一个本地服务进程和 SQLite。

## 录音伴奏与时窗

`GET /api/v1/projects/{project_id}` 在全曲扩展后返回 `editor_revision`、`recording_backing` 和 `recording_window`。副歌可能不具备完整 30 秒时窗；此时只能选择整曲。时窗的 `start_sec` 是全曲中的秒数，`duration_sec` 是本次干声与混音目标长度。

`POST /api/v1/studio/prepare-recording` 请求 JSON 包含 `project_id`、`expected_revision` 和整数 `pitch_semitones`（−6 至 +6）。收到 202 后轮询任务，再读取项目。新 `recording_backing` 含真正可播放的移调 WAV 和目标 `key`，同一 URL 用于录音监听、匹配人声和输出伴奏。原曲与原始伴奏保持可访问。

## 提交干声与恢复任务

`POST /api/v1/studio/mix-vocal` 接收 multipart 表单。

| 字段 | 含义 |
| --- | --- |
| `project_id`、`version_id`、`expected_revision` | 与当前项目、已扩展版本和编辑版本相同 |
| `request_id` | 客户端生成的 UUID；仅在新的提交中更换 |
| `raw_vocal_audio` | 64 MiB 以内的 WAV，1–2 声道，8–192 kHz |
| `record_mode` | `chorus_30s` 或 `full_song`，默认整曲 |
| `pitch_semitones` | 当前已准备伴奏的半音偏移，默认 0 |
| `latency_offset_ms` | 服务端实际应用的整数毫秒（−5000 至 +5000），正值裁剪与使用尾部，负值补前置静音，默认 0 |
| `calibration_offset_ms`、`calibration_source` | 登记的偏移与来源。来源为 `loopback`、`manual` 或 `uncalibrated`，默认未校准 0 ms |
| `is_bluetooth_warning_bypassed` | 用户是否显式接受蓝牙标签风险，默认 false |
| `pitch_correction_strength`、`reverb_preset` | 修音范围 0–0.8，默认 0.35；混响为 `intimate_room`（默认）、`warm_plate`、`concert_hall` |

直接调用者若提交未对齐干声，应传入需要应用的 `latency_offset_ms`。正值裁剪后的实际干声只允许比目标短最多 250 ms。例如，30 秒副歌使用 +5000 ms 时，30 秒原始干声会被拒绝，35 秒可用，34.75 秒处于允许边界。原始文件最多比目标多 6 秒。网页在拼接补录段之前完成对齐，因此提交 `latency_offset_ms=0`，实测或手动值另记入 `calibration_offset_ms`。

状态码 202 返回 `task_id`。使用 `GET /api/v1/tasks/{task_id}` 获取进度和终态。完成后再读取项目详情。结果包含实际输出 URL 和处理数据。副歌产生 30 秒成品与独立 HTML 分享卡，保留已有全曲母带。完整单曲更新 `human_recording`，并要求重新核对时间。Gemini 模式下录唱 DSP 仍在本机运行。

网络中断后重发同一 UUID、WAV 和表单字段，可取回原任务。普通 409 可能表示当前忙、版本不符或 UUID 冲突，保留干声和请求以便恢复。如果 API 返回 `code: "unreserved_superseded_revision"`，服务端已在事务内确认该请求从未预约且所指版本已过时，客户端可刷新作品后用适用的干声发起新请求。422 表示当前参数或录音不合规，413 表示文件太大。DSP 阶段发现静音或缺少可辨认的人声时，任务为 FAILED。

## 校时与发行 ZIP

仅在 Gemini 模式下，可由用户主动调用 `POST /api/v1/studio/suggest-timing`。提交 `project_id`、`expected_revision` 和 `track`。选择 `human` 会将处理后的整曲人声、选择 `guide` 会将本机分离的导唱，与歌词一并发给 Gemini。音频使用 16 kHz 单声道 FLAC。成功响应只含 `timings` 数组，拒绝错行数、倒序、越界和过时项目，不修改确认状态。

`POST /api/v1/studio/lyric-timing` 接收 `project_id`、`expected_revision`、`track`、`confirmed` 和 `timings`。新客户端应显式指定 `human` 或 `guide`，旧客户端省略时优先匹配现有的真人母带。参考曲的时间轴、确认状态和来源分别见 `guide_timeline`、`guide_timing_confirmed` 和 `guide_timing_source`。同一作品可独立核对和导出两种母带。按当前歌词顺序为每个 `line_id` 提交唯一的 `start_sec`。以毫秒为分辨率、严格递增且位于全曲时长内。客户端应播放当前完整录唱母带，确认后传 `confirmed: true`。初始时间为估算，可作为手动编辑起点。新录唱需重新确认，估算不代表强制对齐。

`POST /api/v1/release/export-bundle` 使用 JSON。真人发行提交 `use_human_vocal_master: true`、当前 `project_id`、`expected_revision`、`selected_cover_url` 和署名字段 `final_song_title`、`artist_name`、`lyricist_name`、`composer_credit`。真人母带、已确认时间与选定封面必须匹配同一份当前项目状态。`use_human_vocal_master: false` 导出原调参考曲，发行文档会记录其合成来源和歌词时间状态。

成功响应含 `checklist_verified: true` 和 `bundle_download_url`。下载包含母带 WAV、伴奏 WAV、UTF-8 LRC、JPEG 封面、填报指南与置顶乐评制作手记的 ZIP。母带和伴奏为 44.1 kHz / 24 bit / 立体声，长度差小于 50 ms；母带为 −14 LUFS（±0.2 LU）且四倍过采样估计真峰值不高于 −1 dBTP。封面为解码验证通过的 3000×3000 RGB JPEG。平台提交、素材授权与署名由用户核实。
