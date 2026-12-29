# LiveKit Agents 在 Intel Mac 上的验证

验证基线为 2026-12-29，macOS 14.5 x86_64、Python 3.11.15、uv 0.11.17。工程内独立环境位于 `stacks/livekit/.venv`。检查脚本仅使用测试张量及非隐私中文短句，不录音、不连房、不访问百炼。

## 版本与结果

| 检查 | 实测结果 |
| --- | --- |
| 依赖解析 | `uv pip install --dry-run --only-binary :all:` 在本机解析到 92 个第三方包。项目独立锁含自身共 93 项，约束为 macOS x86_64 与 Python 3.11。 |
| 框架 | 锁定 Agents 1.9.7、RTC 1.3.0、Silero 与 turn-detector 插件 1.9.7、ONNX Runtime 1.23.2、PyAV 18.1.1、livekit-local-inference 0.3.2。 |
| 安装与导入 | 已执行 `uv sync --frozen --no-build` 安装 92 个包。下载阶段约 6 分 07 秒。首次无环境时测试按预期失败，安装后 `uv pip check` 通过，AgentSession、RTC、Silero、MultilingualModel 导入测试 1/1 通过，见 `logs/livekit-verify.log`。一次冷导入 Agents 约 59.8 秒，复测全探针约 3.14 秒。不要在每个 HTTP 请求中同步执行。 |
| RTC 单项 | 从已完成下载的包中离线安装 RTC 1.3.0 及其全部 4 个依赖到工程内的独立诊断目录。原生 FFI 重采样通过，16 kHz 单声道 512 样本 → 24 kHz 768 样本，见 `logs/livekit-rtc.log`。没有生成或播放任何语音。 |
| Silero | 已核对插件资源 `resources/silero_vad.onnx`，2,327,524 字节，SHA-256 为 `1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3`。探测使用 16 kHz、512 样本的全零和固定噪声张量，分别重置状态，要求 CPU 提供者、有限且不同的概率。CPUExecutionProvider 实测概率 0.00167 和 0.01654，耗时约 0.95 和 0.37 ms。只验证本地推理，不评价中文准确度。 |
| v1-mini 音频话轮 | `livekit-local-inference` 0.3.2 内置原生模型。显式调用本地 EOT，不经远端网关。模型含 zh 阈值 0.290046。两组 16 kHz 单声道 32,000 样本的全零和固定噪声张量实测返回 0.74409 和 0.23241，耗时约 229 和 193 ms，见 `logs/livekit-mini.log`。证明本机小样运行，真实中文断句未验。 |
| 多语言文本话轮 | 插件 1.9.7 引用 [v0.4.1-intl](https://huggingface.co/livekit/turn-detector/tree/87e35fcb1e60a569bea70346191c4886ea92e281)，`languages.json` 含 zh。量化 ONNX 单文件为 396,316,457 字节。首次下载在 155 秒超时（curl 28），续传到约 236 MiB 时中断（curl 18）。重试后 11 个文件全量核验通过，见 `logs/livekit-verified.log`。ONNX 的 SHA-256 为 `bd2c30776882138a1d95a07faddc13756fe1a35bef6323505f1124fca349bc9c`。禁用远端后运行 CPUExecutionProvider，中文未完句与完整句结束概率分别为 0.01044、0.17245，约 25.13 和 20.42 ms，见 `logs/livekit-turn-verified.log`。两值都高于发布包的中文阈值 0.0066，未完句仍可能被判定结束，需结合真实语音验证。该文本插件在 1.9.7 已标记废弃。 |
| 本地媒体服务 | 本机 PATH 中没有 `livekit-server` 和 Go。[官方 v1.14.1 Release](https://github.com/livekit/livekit/releases/tag/v1.14.1) 仅有 Linux 和 Windows 包。[Homebrew 元数据](https://formulae.brew.sh/api/formula/livekit.json) 当次返回的同版预编译包无 Intel macOS。尚未原生编译、签名入房、发布订阅、启动 Agent 或测媒体。不使用 Cloud。 |

## 复测入口

在项目根目录运行以下命令。主命令会沿用现有代理和 TLS 校验，以工程内缓存复用下载。任意步骤失败都返回非零状态。

```sh
sh stacks/livekit/verify.sh
```

单独复测 RTC 与内置音频话轮可运行以下命令。

```sh
stacks/livekit/.venv/bin/python -B probes/livekit_rtc.py
stacks/livekit/.venv/bin/python -B probes/livekit_mini.py
```

主命令中的 `uv pip check` 核对已安装依赖，`stacks/livekit/.venv/bin/python -B probes/livekit_imports.py` 单独报告原生导入、VAD 和话轮资源在位状态。只读取固定版本的本地资源，禁用 Hugging Face 网络与远端话轮推理。完整的多语言模型另用下列两步验证。

```sh
~/.local/bin/python3.11 -B probes/livekit_weights.py
stacks/livekit/.venv/bin/python -B probes/livekit_turn.py
```

下载器使用公开模型和固定提交，限制总大小，按上游 LFS SHA-256 或 Git blob ID 核查，全部文件通过后才建立修订指针。缓存位于 `.runtime/livekit/hf/hub/models--livekit--turn-detector/`。未完成的 `.part` 文件不会被模型加载。离线脚本只输出两条中文测试句的概率及耗时，不记录文本。后续需安装兼容的 Go 工具链并验证固定版 Server 的原生构建和回环房间，再做真实媒体验收。
