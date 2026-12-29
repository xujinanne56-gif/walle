# 瓦力语音开发交付 · 2026-12-29

**已完成 FC-01.2 至 FC-02.2，当前在 FC-03。** Pipecat 工作进程已通过 WebRTC 接收中文测试音频，调用真实北京百炼并向对端送回语音。电脑真人连续三轮、浏览器实际出声和中途停止尚未验收。首版未签收。

[桌面截图](screenshots/fc03-desktop.png) · [390 像素窄屏截图](screenshots/fc03-mobile.png) · [验收清单](docs/acceptance.md) · [开发日志](logs/codex-dev-last.md)

## 在这台 Mac 上试用

正式入口 [http://127.0.0.1:8791/](http://127.0.0.1:8791/) 已切到本轮新网关（PID 以 `logs/gateway.pid` 为准），首页返回 HTTP 200，`Permissions-Policy` 允许同源麦克风，链路状态可反映百炼实测与 Pipecat 接入。临时预览口 53194 已关闭。未停止其他项目服务。

打开或刷新 [8791](http://127.0.0.1:8791/) 后，等本机自检完成，选 **Pipecat**，点「开始通话」。首次需要本机配对码（两分钟内有效、仅一次）。在工程目录执行：

```sh
cd /Users/xujinanne/walle-voice
~/.local/bin/python3.11 -B ops/pair.py
```

把终端打印的配对码填入页面，再点开始并允许麦克风。通话会向北京百炼发送语音、必要对话文字及待朗读文字，按账号计费。结束时点「结束通话」。工程默认不保存原声和私人对话。如需重启网关：`~/.local/bin/python3.11 -B ops/run_local.py --slot A --restart`。启动、重载、关停见 [README](README.md)。服务只监听本机回环；语音工作进程按会话创建，不另开业务端口。

## 完成内容和实测边界

|任务|本轮结果|证据与限制|
|---|---|---|
|FC-01.1 复核|Intel CPU 的 Silero、Smart Turn v3.2 和 LiveKit 多语言话轮可运行。独立环境和锁保留。|[9 项离线复核](logs/fc03-verify.json)全部通过。[兼容性](docs/compatibility.md)记录 Intel 限制。仅 A 具备真实媒体。|
|FC-01.2 通过|[探测驱动](probes/bailian.py)和[格式检查](probes/audio_format.py)串联真实中文。ASR 手动提交与云端端点两种探测均匹配。LLM 流式正文和工具参数请求均返回 200。TTS 双写并正常收尾，另测首包后关闭。|[接口矩阵](docs/provider-matrix.md)和[脱敏事件](tests/fixtures/redacted_events/cascade.json)。[新版状态](gateway/status.py)显示最近实测时间及安全原因。刷新不额外调用云端，历史成功不保证当前配额。|
|FC-01.3 通过|A 为 Pipecat 0.0.108，B 为 LiveKit Agents 1.9.7。统一人设、模型、音色和音频边界。|[基线](ops/baseline.json)与[顺序依据](docs/stack-order.md)。本机缺 LiveKit Server，未启动房间或作业，未用 Cloud。|
|FC-02.1 通过|单入口、短效配对、同源校验、全局单会话、心跳、关闭确认和单次交接句柄。用户只记终稿，助手只记确认播完的连续整句，最多十二轮，结束清空。|[协议](docs/protocol-v1.md)、[网关](gateway/app.py)、[历史](shared/history.py)。并发、越权、过期、重复与乱序有负测。交接句柄仅做协议验证。|
|FC-02.2 通过|[共享客户端](shared/providers/)使用 qwen3-asr-flash-realtime、qwen4-35b-a3b 关闭思考、qwen-audio-3.1-tts-flash 和 longanhuan_v3.1。输入 16 kHz，输出 24 kHz，均为单声道 PCM16。实现中文清洗分句、动作解析、取消及本地只读知识查询。|[共享客户端真实短句](tests/fixtures/redacted_events/shared.json)取得 10 次临时稿、匹配终稿、模型 HTTP 200、89,520 个合成样本。首包 563 ms 包含握手，不能当作浏览器首声。|
|FC-03 进行中|[同源信令](gateway/pipecat_signaling.py)启动[独立工作进程](stacks/pipecat/server.py)。[帧管线](stacks/pipecat/pipeline.py)和[处理器](stacks/pipecat/processors.py)执行本机 VAD、话轮、共享识别、生成、合成及音轨回传。|[真实对端结果](logs/fc03-cascade.json)确认媒体往返。电脑麦克风、浏览器回执和外放待测，不能据此通过 FC-03。|

### 真实媒体测试

在隔离的本机测试网关中，WebRTC 对端发送由北京百炼合成的无隐私短句“窗台上有三盆花”。输入只在测试进程内存中使用。页面没有测试音频、模拟字幕或浏览器语音合成路径。首轮在发出播放分段事件时因参数重名[报错](logs/fc03-first-failure.json)，修复后重测通过。成功一轮包含 ICE 完成、静音与解除确认、9 次临时稿、1 次识别终稿、1 次模型正文增量、1 个播放分段、1 次回复完成、104 个非静音回传帧和双端关闭。

**该对端没有使用物理麦克风和扬声器。** 收到音频帧仅证明远端音轨有声，未测真人听感、浏览器首声或多轮记忆。最后一次云测后增加的识别超时、追问缓冲与静音清理等改动做了离线回归和[无声 WebRTC 复测](logs/fc03-final-ice.json)，没有追加付费对话。

### 网页完成度

- [网页适配器](web/adapters/pipecat.js)已接入单麦克风、租约、音频轨、可靠数据通道、静音和结束。[播放出口](web/playout.js)使用 Web Audio 与 AudioWorklet，结合输出时间戳、能量和接收统计判断整句播放。无法确认时保守排除该句，可能造成追问缺失上下文。
- [通话事件](web/events.js)驱动字幕、状态、动作和调试数据。基础打断和清理已接线，真实止声速度、回声、误断、两档效果和四态同步未验。调试区动画预览与通话分离。
- 目前只能在空闲时选择框架。LiveKit 只显示原因，不能发起通话。通话中切换已禁用。提供响应式布局及 manifest。两张截图取自临时入口的 macOS WebKit 离屏渲染，不能作为 iPhone Safari 或主屏幕验收。

## 本次验证命令

下列五组共 **87 个顶层自动化用例通过，0 失败**。嵌套的 JS 和子用例不重复计数。依次见[基础 24](logs/fc03-base.log)、[网关 21](logs/fc03-gateway.log)、[共享 23](logs/fc03-shared.log)、[A 契约 14](logs/fc03-contract.log)、[处理器和 CPU 5](logs/fc03-processors.log)。

```sh
python3.11 -B -m unittest tests.test_provider_probe tests.test_audio_format tests.test_baseline tests.test_gateway tests.test_platform tests.test_cpu_models tests.test_livekit_imports tests.test_media_probe
gateway/.venv/bin/python -B -m pytest -q tests/test_protocol.py tests/test_history.py tests/test_leases.py tests/test_gateway_auth.py
shared/.venv/bin/python -B -m pytest -q tests/test_providers.py tests/test_zh_chunker.py tests/test_motion.py tests/test_tools.py tests/test_import_boundary.py
python3.11 -B tests/run_stack.py --slot A --suite contract
stacks/pipecat/.venv/bin/python -B -m unittest tests.test_processor_controls tests.test_pipecat_cpu tests.test_pipecat_probe
python3.11 -B probes/resolve_stacks.py --verify
stacks/pipecat/.venv/bin/python -B -m tests.peer_check --mdns
node tests/dom.cjs 53194
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8791/
```

[页面交互](logs/fc03-dom.log)与[HTTP 复核](logs/fc03-http.txt)通过。新版未配对的 capabilities 返回 401，首页和 11 项静态资源返回 200。恢复标准入口后将 DOM 命令最后的端口改为 8791。真实付费命令仅用于明确授权的短句复测。

```sh
python3.11 -B probes/bailian.py --live --suite cascade
python3.11 -B probes/bailian.py --live --suite shared
stacks/pipecat/.venv/bin/python -B -m tests.peer_check --live
```

## 唯一下一步

在标准入口完成 [FC-03 电脑真人三轮](tests/manual/desktop.md)。已运行 `python3.11 -B tests/run_stack.py --slot A --live --manual`，它输出[待测步骤](logs/fc03-manual.md)并以非零状态退出。需要真人追问、听完一整句、半途止声、播放受阻、静音、拒绝权限恢复、结束释放麦克风，以及识别终稿、模型首字、合成首包、框架出轨和浏览器首声五处证据。

按串行规则尚未进入 FC-04。之后再处理 LiveKit 本机 Server 和第二套媒体、双向切换、完整打断、受信 HTTPS 与 iPhone Safari。FC-08 未实施。
