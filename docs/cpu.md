# FC-01.1 · Intel Mac 的 Silero VAD 探测

2026-12-29 在 macOS 14.5 x86_64、Python 3.11.15、uv 0.11.17 上验证。使用独立环境 `probes/cpu/.venv`，固定 ONNX Runtime 1.23.2 和 NumPy 2.2.6。已跑通本机模型加载及推理。未采集麦克风，未接入通话，也未测定中文检测准确率或连续音频积压。话轮检测由各框架单独验证。

## 来源与边界

从 [Silero 官方 PyPI 6.3 发行包](https://pypi.org/project/silero-vad/6.3/#files) 取得 `silero_vad-6.3-py3-none-any.whl`，按 PyPI 元数据验证 SHA256，仅提取 `silero_vad/data/silero_vad.onnx` 和 MIT 许可。未安装或导入该包中的 Python 封装。原版模型按[官方输入规范](https://github.com/snakers4/silero-vad/blob/v6.3/src/silero_vad/utils_vad.py)直接交给 ONNX Runtime，每次推理前先核验文件摘要。权重、[许可](../probes/cpu/LICENSE.silero-vad)与锁文件都放在工程的 `probes/cpu/`。

| 文件 | 字节数 | SHA256 |
| --- | ---: | --- |
| PyPI wheel | 7,169,709 | `4ac390372ab796e13051684f3f61bb87e2ee49ed947626285f4d55a19e6a3b90` |
| silero_vad.onnx | 2,204,103 | `f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31` |

## 复测

在工程根目录执行。首次创建环境时使用原系统代理和受信任证书，缓存已就绪时可在 sync 命令加入 `--offline`。

```sh
mkdir -p .runtime/cpu/tmp .runtime/uv-cache
export TMPDIR="$PWD/.runtime/cpu/tmp" UV_CACHE_DIR="$PWD/.runtime/uv-cache"
~/.local/bin/uv sync --no-build --project probes/cpu --python ~/.local/bin/python3.11 --frozen
~/.local/bin/uv pip check --python probes/cpu/.venv/bin/python
probes/cpu/.venv/bin/python -I probes/cpu/probe.py
~/.local/bin/python3.11 -B -m unittest tests.test_cpu_models
```

`uv pip check` 检查 9 个包，依赖一致。已复测离线冻结安装。3 个测试通过，覆盖真实子进程输出、摘要错误时拒绝推理、通过审计钩子禁止 Python socket 操作后重跑。最后一项只验证 Python 层，无需下载模型，未在系统层断网。

## 实测样本

[本次探针结果](../logs/cpu-probe.json)显示唯一执行提供者为 `CPUExecutionProvider`。单线程，每份输入为 16 kHz、512 个样本，前置 64 个全零上下文样本，初始循环状态清零。两组纯数字输入分别为全零数组和从 −0.2 到 0.2 的线性序列，输出为 0.01081970 与 0.10742444。两次推理合计 0.6827 ms。该次探测含加载约 124 ms，进程累计 CPU 时间 163.56 ms，峰值常驻内存 53,043,200 字节。首次安装后冷启动约 7.2 秒，建议异步检查并给首次加载预留 12 秒。以上均不代表真实语音通话时延。

后续需在两套框架中统一权重和采样约定，各会话独立维护上下文及循环状态。跨会话必须重置。切勿将该一次性子进程用作每帧检测服务。
