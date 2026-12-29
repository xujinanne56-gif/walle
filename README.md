# 瓦力语音

Intel Mac 上运行的单页语音原型。Pipecat 处理浏览器 WebRTC 与语音帧，Silero 和 Smart Turn 在 CPU 上判断人声与话轮。北京百炼处理语音识别、必要对话文字与待朗读文本，按账号计费。默认不保存原声。LiveKit 仍缺本机 Server。进度与端口实况见 [DELIVERY.md](DELIVERY.md)。

## 本机启动与配对

在 Mac 终端运行以下命令。使用已验证的 uv Python 3.11.15。

```sh
cd /Users/xujinanne/walle-voice
~/.local/bin/python3.11 -B ops/run_local.py --slot A
```

启动器只会替换经 PID、工程目录、地址和端口核对的旧网关。若当前网关已是新版则复用，显式重载用 `--restart`。请在没有活动通话时重启。终端直接显示一次性配对码，切勿重定向、复制到聊天或日志。

1. 打开[本机页面](http://127.0.0.1:8791/)，等待链路自检完毕，选择 Pipecat。点击「开始通话」，按提示输入本机配对码，再点击开始并允许麦克风。配对码两分钟失效，可用 `~/.local/bin/python3.11 -B ops/pair.py` 重新取得。浏览器会话有效期一小时。
2. 说完一句中文后稍停。转写与生成文字会先显示，只有播放出口确认的整段才能进入后续助手历史。若显示「播放进度未确认」，对话可能不记得刚才未确认的回复。当前首声指标为浏览器收到话轮结束事件至实测输出的间隔。
3. 点「结束通话」释放设备。切后台会结束当前会话。通话中锁定框架，不支持跨栈切换。终端运行 `~/.local/bin/python3.11 -B ops/stop.py` 停止标准入口。

## 诊断

- [状态 API](http://127.0.0.1:8791/api/status) 与页面刷新只读取最近的脱敏结果、执行本机诊断，不产生云调用。启动后 CPU 检测、首次创建进程均需要时间。刷新后仍显示旧版提示时，在本机终端执行上述启动命令。
- 后端从工程根目录的私有配置加载 [变量清单](ops/config.example)，环境已有变量优先。只使用北京兼容接口和两个 WSS 接口。缺配置禁止通话。变更配置后需重启并显式重测。不要通过命令参数传密钥。
- 页面只对本机回环开放。手机上的 127.0.0.1 指向手机自己。未开放外网、局域网或 Cloud。浏览器需支持 WebRTC、可靠数据通道、Web Audio 和 AudioWorklet。输出时间戳或丢包统计不足时，已播历史保守降级。
- 如果麦克风被拒绝，请检查当前浏览器的网站授权与 macOS 隐私设置。播放受阻时请在前台点击开始。点按打断和 VAD 抢占尚需耳听校准。
- 只有当前会话接受媒体。每五秒心跳，十五秒未续租则清理。关闭未确认前不能抢占。正常结束清空内存历史。

## 环境及测试

从根目录执行。保留两个框架各自的锁。已有环境无需重装。

```sh
export UV_CACHE_DIR="$PWD/.runtime/uv-cache" TMPDIR="$PWD/.runtime/tmp"
for p in shared gateway stacks/pipecat stacks/livekit; do
  ~/.local/bin/uv sync --project "$p" --frozen --inexact --python ~/.local/bin/python3.11
done
python3.11 -B probes/resolve_stacks.py --verify
python3.11 -B tests/run_stack.py --slot A --suite contract
stacks/pipecat/.venv/bin/python -B -m tests.peer_check --mdns
node tests/dom.cjs 8791
```

最后两个命令需要当前配置与本机探测状态。对端默认使用无声输入且禁用工作端外部网络。DOM 测试使用工程 .runtime/dom 里的 jsdom。截图可用 `node tests/browser.mjs 8791` 或 [WebKit 离屏渲染测试](tests/snapshot.m)。完整测试命令见 [交付](DELIVERY.md)。

### 以下命令会消费北京百炼额度

不用真实私人内容。第一条覆盖双模式识别、工具参数和取消。第二条重测共享客户端。第三条单独启动临时网关并用合成短句验证 WebRTC。无需每次启动都跑。

```sh
python3.11 -B probes/bailian.py --live --suite cascade
python3.11 -B probes/bailian.py --live --suite shared
stacks/pipecat/.venv/bin/python -B -m tests.peer_check --live
```

[真人三轮验收](tests/manual/desktop.md) 需要实际设备。运行 `python3.11 -B tests/run_stack.py --slot A --live --manual` 仅输出步骤，待人工确认会以非零退出。未配置 LiveKit Server 时 B 保持不可用。
