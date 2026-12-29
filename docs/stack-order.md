# FC-01.3 冻结基线

[A/B 配置](../ops/baseline.json)只表示开发顺序。两栈采用[相同北京百炼配置](provider-matrix.md)、同一中文人设、默认陪伴和可选快速问答、同一台 Intel Mac、相同 PCM16LE 单声道边界。iPhone Safari 尚未测。不能以不同媒体拓扑的首声差给框架排名。

A 选 Pipecat 0.0.108。已有 CPU 与 SmallWebRTC 本机回环证据，ICE completed，可靠通道确认，管线 10 帧，返回 3 帧，双端释放。B 为 LiveKit Agents 1.9.7。本机缺 Server，未使用 Cloud。FC-04 前须复查官方 Darwin amd64 包或固定版 Go 构建，实测签名入房、唯一作业、双向音轨、数据通道与离房。不能用 RTC 重采样通过代替入房。

`python3.11 -B -m unittest tests.test_baseline` 核对锁、模型与短句证据。技术门槛按第 8 节单栈先行。
