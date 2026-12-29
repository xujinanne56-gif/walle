# Intel 兼容矩阵

|组件|锁定与结果|复测及已知限制|
|---|---|---|
|Pipecat|[0.0.108，ONNX 1.23.2](pipecat.md)，[SmallWebRTC 回环通过](media.md)|`python3.11 -B -m unittest tests.test_media_probe tests.test_pipecat_cpu`。高版本依赖超过 Intel 上限。|
|LiveKit|[Agents 1.9.7 本地话轮可推理](livekit.md)|`python3.11 -B -m unittest tests.test_livekit_imports`。本机查找 livekit-server 和 go 均未命中，房间/作业阻塞。|
|Silero|[CPU 验证](cpu.md)|`python3.11 -B -m unittest tests.test_cpu_models`。栈 A 使用随包 CPU 权重，B 需对齐。|
|北京百炼|[短句三项通过](provider-matrix.md)|双栈均按[冻结表](stack-order.md)执行。|
