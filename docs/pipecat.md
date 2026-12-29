# Pipecat 在 Intel macOS 上的兼容验证

2026-12-29，macOS 14.5 x86_64，CPython 3.11.15，uv 0.11.17。仅验证本机安装与离线探针。浏览器是否能通话仍需分别核实工作进程、WebRTC 连接和百炼服务。

## 版本与依据

- 对照项目指定的只读快照和 [PyPI 1.19.0 元数据](https://pypi.org/pypi/pipecat-ai/1.19.0/json)，1.19.0 核心需要 `onnxruntime>=1.24.3`，`local-smart-turn` 还需 `torch>=2.5`。1.18.0 也需要前者。查询 [ONNX Runtime](https://pypi.org/pypi/onnxruntime/json) 和 [Torch](https://pypi.org/pypi/torch/json) 的发布文件，Intel Mac 对应的 CPython 3.11 兼容 wheel 分别最高为 1.23.2 和 2.2.2。
- 面向该系统限制求解范围，保留 WebRTC extra 和全部必需依赖。uv 解析出 [Pipecat 0.0.108](https://pypi.org/pypi/pipecat-ai/0.0.108/json)、aiortc 1.18.0、PyAV 18.1.1、ONNX Runtime 1.23.2。锁文件在 `stacks/pipecat/uv.lock`。没有强制覆盖版本或跳过依赖校验。
- 此版话轮使用随包提供的 Smart Turn v3.2 CPU ONNX，依赖 WhisperFeatureExtractor 提取特征。音频以 16 kHz 送入，保留末尾 8 秒，短输入左补零，归一化后算 log-Mel。输出概率超过 0.5 判为完整。探针关闭调试 WAV，关闭 Hugging Face 联网，仅处理内存中的全零与固定种子的噪声数组。Silero 每个输入使用首个 512 样本，清空状态后单独推理。探测不能证明中文话轮准确率或音频通话已经实现。

## 复现

从工程根目录执行。首次同步需要在原代理设置下下载 PyPI 依赖。首轮将超时设为 18 秒，下载 safetensors 失败，见 `logs/pipecat-sync.log`。第二轮调整为 100 秒和 6 个并发下载，见 `logs/pipecat-retry.log`。

```sh
mkdir -p .runtime/pipecat .runtime/uv-cache
export UV_CACHE_DIR="$PWD/.runtime/uv-cache" TMPDIR="$PWD/.runtime/pipecat"
export UV_PYTHON_DOWNLOADS=never UV_HTTP_TIMEOUT=100 UV_CONCURRENT_DOWNLOADS=6
export PYTHONDONTWRITEBYTECODE=1
~/.local/bin/uv lock --project stacks/pipecat --check --no-build --no-config --python ~/.local/bin/python3.11
~/.local/bin/uv sync --project stacks/pipecat --frozen --no-build --no-config --python ~/.local/bin/python3.11
~/.local/bin/uv pip check --python stacks/pipecat/.venv/bin/python
stacks/pipecat/.venv/bin/python -B probes/pipecat_check.py
stacks/pipecat/.venv/bin/python -B probes/pipecat_cpu.py
stacks/pipecat/.venv/bin/python -B -m unittest discover -s tests -p 'test_pipecat*.py' -v
```

## 权重来源

通过 uv 校验的 `pipecat_ai-0.0.108-py3-none-any.whl` 内置两份权重。CPU 探针在独立解释器中禁止 Python socket 连接、域名解析与 UDP 发送，不开麦或向外部服务请求推理。

| 文件 | 字节 | SHA-256 |
| --- | ---: | --- |
| `silero_vad.onnx` | 2,327,524 | `597d30b3ec076608d059477bb14cfeffdf951bf5cae370d38f65d33bbfe82004` |
| `smart-turn-v3.2-cpu.onnx` | 8,679,182 | `2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f` |

Pipecat 0.0.108 的 `utils/string.py` 在导入时可能尝试下载英文分句数据。为保持离线，探针在自身进程禁用了 NLTK 的下载函数，未替换任何模型、推理接口与传输实现。分句能力不在验证范围内。

## 本机实测

`uv lock --check --offline` 与 `uv sync --frozen` 均通过。85 个依赖装入独立环境，`uv pip check` 全部兼容。初次导入耗时受多个原生模块加载影响，应由后台执行。未安装 PyTorch，Transformers 在 stderr 中给出提示，实际用到的是它的特征提取功能。模型通过 ONNX Runtime 执行。

`logs/pipecat-cpu.json` 保存本次两组诊断输入的实测数据，含特征处理，不含 Python 启动与模型加载。两份模型都只使用 CPUExecutionProvider。

| 输入 | Silero 人声概率 | 单帧耗时 | Smart Turn 完整概率 | 单次耗时 |
| --- | ---: | ---: | ---: | ---: |
| 全零 | 0.023829 | 0.715 ms | 0.988007 | 101.173 ms |
| 噪声，随机种子 42 | 0.027306 | 0.273 ms | 0.972992 | 96.237 ms |

这两个样本仅用于验证运算、输入形状和输出范围，不代表语义效果、端到端通话延迟或性能分位数。Smart Turn 只应在 VAD 触发有效人声后参与轮次判断。

`logs/pipecat-import.json` 确认 Pipeline、SmallWebRTCTransport、SmallWebRTCConnection、aiortc 和 PyAV 原生导入成功。预热后独立导入实测耗时 3.400 秒。导入结果中的 providers 代表运行时支持的执行器，CPU 模型实际执行器以推理探针输出为准。`logs/pipecat-tests.log` 记录预热后的复测，2 项通过，0 项失败，耗时 8.192 秒。后续仍须在真实后端中接入这些组件，另验浏览器收发、中文话轮与百炼服务。
