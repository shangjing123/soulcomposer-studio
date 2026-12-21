# 在手机首页直接哼唱

手机和 Mac 连接同一可信 Wi-Fi，Mac 保持唤醒。双击项目根目录的 `启动手机试听.command`，用手机浏览器打开显示的 HTTPS 主页。扫码先看到首页，旧的 `#humming` 参数也不会自动弹出编辑面板。

## 直接录音

1. 点首页「哼唱旋律」，再点「开始哼唱」。浏览器首次会请求麦克风权限。网页禁止摄像头，打开首页和展开面板均不申请录音权限。
2. 跟随 3 秒倒计时，看到实时音量后开始哼唱。满 8 秒可点「完成录音」，满 15 秒自动结束。倒计时或录音中点「取消」或切到后台会关闭麦克风并丢弃本次录音。
3. 录完会关闭麦克风，自动将录音发送到本机工作台识别音高和节拍。可以回听、重录或移除。点「完成」返回首页。网络失败会在页面内保留选段供重试。

## 可选的文件导入

有现成的录音时可以点「导入录音」，选择 M4A、MP3、WAV 等音频。文件最长 5 分钟，最大 20 MB。在手机上回听并选取 8–15 秒，点「使用这段录音」后才会发送选段。若手机无法解码，只有单独同意后才会发送原文件到工作台电脑，转换前 15 秒供回听。转换接口不保存原始文件。创建项目时才会随项目保存已选录音。

## 从哼唱到试听

1. 选「陈奕迅」和「温柔摇滚」等组合。第一栏的表达歌手决定在哪位歌手的作品里找方向。只填写音色歌手时，就在该歌手的曲目中选择。
2. 录完后点「完成」。下方可见音高走向、参考曲和匹配依据。在「参考作品」下拉框可切换手选和自动选择。没有稳定音高变化时不会自动给出歌名。
3. 点击创作。A 版保留开头的哼唱起伏和相对时值，调整收尾。B 版会加入和声并发展出新尾句。歌手的表达影响连音和换气，音色影响明暗，曲风影响乐器和律动。若使用以前的项目，已有试听不会自动重做，请从首页新建。
4. 演示模式用合成器演奏。在 Gemini 模式中，程序把编曲、发声特征、音名与时值传给音乐生成模型，模型对旋律的遵循程度可能不同。提示词里不添加参考歌手或曲名，原始音频不会发给生成模型。

本地精选库覆盖 9 位歌手的 29 首作品，陈奕迅有《十年》《好久不见》《浮夸》《孤勇者》。它基于手工设置的风格特征，结合哼唱音域跨度、典型音程、首尾音区、音长和可测的速度进行推荐，无法识别原曲或检索完整版权曲库。库中不保存原曲录音或乐谱。编曲参数是创作设定，速度可按半拍或双拍理解。例如《十年》参考了 [SongBPM 的公开速度资料](https://songbpm.com/%40eason-chan/shi-nian-auFhtSbiXH)，将舒缓的创作脉搏设为 62 BPM。

## Mac 上的 HTTPS 配置

手机浏览器的[麦克风接口需要安全上下文](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia)。启动脚本优先使用本机已为当前 Wi-Fi 地址配置的 [Lancert 证书](https://lancert.dev/docs/cli)。域名解析到 Mac 的内网地址，手机无需安装描述文件。测试服务仅供可信局域网使用，不要转发公网端口。若访问异常，检查是否在同一局域网、当前 IP 是否变化，以及 DNS 是否屏蔽指向局域网地址的域名。

首次配置或换到新 IP 时，在项目目录用官方 Lancert CLI 为当前私有地址签发证书。按照 CLI 提示核对并接受签发机构协议。证书及凭据保留在被 Git 忽略的 `.data/lancert/`，不要分享或打包。

```sh
.tools/mobile-preview/lancert --config-dir "$PWD/.data/lancert" "$(ipconfig getifaddr en0)"
```

续签后重新启动预览以载入新证书。仅在签发的 IP 与当前 IP 一致时复用原链接。

```sh
.tools/mobile-preview/lancert --config-dir "$PWD/.data/lancert" renew
```

启动脚本用本机 8001 端口运行演示后端，3001 端口运行前端。HTTPS 可用时，手机访问 `https://<局域网域名>:3443/`。旧二维码的 HTTP 地址在同一网络上自动升级到 HTTPS，明文请求不接收上传。没有配置对应证书时，脚本会明确提示 HTTP 模式仅支持试听、文件导入。不要忽略浏览器证书警告。

## 回归测试

在项目根目录运行，需已安装 Chrome、项目本地的 Playwright CLI 和 Python 依赖。浏览器测试只用合成音频和模拟麦克风，生成流程只在演示模式运行。

```sh
.venv/bin/python -m pytest -q backend/tests/test_humming.py backend/tests/test_mobile_https.py backend/tests/test_music_direction.py
.venv/bin/python scripts/prepare_browser_fixtures.py
LAN_IP=$(ipconfig getifaddr en0)
LAN_HOST=$(.venv/bin/python scripts/mobile_https.py "$LAN_IP" --hostname-only)
export MOBILE_PREVIEW_URL="https://$LAN_HOST:3443/" MIC_PREVIEW_URL="https://$LAN_HOST:3443/"
node --test frontend/scripts/test-mobile-humming.cjs
node --test frontend/scripts/test-humming-flow.cjs
MIC_LIVE=1 node --test frontend/scripts/test-humming-flow.cjs
# 本机安装 Playwright WebKit 后可独立验证
MIC_BROWSER=webkit node --test frontend/scripts/test-mobile-humming.cjs
MIC_BROWSER=webkit MEMO_FILE="$PWD/output/playwright/memo.m4a" node --test frontend/scripts/test-humming-flow.cjs
```

覆盖首页扫码、麦克风直录、自动识别、M4A、MP3 和 WAV，检查本地试听、选段、失败重试、视频拒绝、已有片段保护和双版本试听。模拟浏览器无法代替真机验证文件选择面板和麦克风授权。
