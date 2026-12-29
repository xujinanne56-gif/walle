# FC-01.1 · Pipecat 本机媒体验证

在已按 `stacks/pipecat/uv.lock` 安装的工程根目录运行下列命令。

```sh
stacks/pipecat/.venv/bin/python -B probes/local_media.py --stack pipecat
~/.local/bin/python3.11 -B -m unittest tests.test_media_probe
```

探针只启用本机临时 UDP 回环，关闭外部 ICE 服务器。独立进程将 aioice 的网卡候选收集限制为 127.0.0.1，额外核对双方 SDP 仅含回环主机候选。Python 审计钩子拒绝非回环网络连接。Pipecat 0.0.108 在导入时可能尝试下载 NLTK 分句数据，探针显式拒绝该下载。未使用文本分句。标准输出只报告阶段、状态和计数，不写 SDP、候选明细、音频或凭证。

1. aiortc 创建音频轨道和有序可靠数据通道，与 Pipecat SmallWebRTCConnection 在内存中交换 SDP。
2. 通过数据通道发出一个序号，收到框架应用事件返回的同序号确认。
3. 仅在内存中传递 16 kHz 单声道、每帧 20 毫秒的 1 kHz 数字信号。Pipecat 的 SmallWebRTCTransport、PipelineTask 和自定义 FrameProcessor 处理真实输入帧，校验频谱后把数据送回输出轨。
4. 对端解码至少三个匹配频谱、时间戳递增的回传帧。停止管线，确认两端连接均关闭。出错或超时返回非零退出码。

这个探针验证两端协议和媒体传输，不访问麦克风、摄像头和扬声器。它无法验证 Safari 或 Chrome 实际播放、播放回执、AI 对话、模型质量、打断、远端网络或 LiveKit。耗时包含框架导入，不能代表用户听到首声的时延。

## 2026-12-29 实测

[本次报告](../logs/media-pipecat.json)显示在 Intel macOS 14.5 使用 Pipecat 0.0.108 与 aiortc 1.18.0 时，双方 SDP 各含两个回环候选，ICE 达到 `completed`，有序数据通道收到确认，管线识别了 10 个测试帧，客户端确认了 3 个回传帧，双端均已关闭。两项测试均通过，共 5.085 秒。最初把冷启动导入计入统一超时，导致在发出 offer 前到期。改为分别限制数据通道建立、确认和回传帧等待时间后实测成功，包含首次原生库加载的一次运行共 75.16 秒。
