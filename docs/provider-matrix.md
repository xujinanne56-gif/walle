# FC-01.2 北京百炼短句验证

2026-12-29，Intel Mac，沿用系统 HTTPS 代理和 TLS 校验。后端注入 Bearer，兼容基址使用 DASHSCOPE_BASE_URL，严格匹配北京业务空间。运行 `python3.11 -B -m unittest tests.test_provider_probe tests.test_audio_format`，再显式运行 `python3.11 -B probes/bailian.py --live --suite cascade`。后者会计费，合成非隐私测试输入并在内存降采样，识别后用真实回复做第二次合成。只保存[脱敏计数及请求号摘要](../tests/fixtures/redacted_events/cascade.json)。网页读取上次结果，不触发云探测。配置缺失、配置文件更新、无效时间或结果损坏均不报告接通。诊断面板显示最近实测时间，历史成功不能保证当前配额和网络。

|环节|实测事件和参数|观测|
|---|---|---|
|qwen3-asr-flash-realtime|WSS /api-ws/v1/realtime，model 查询参数。session.update 后等待 session.updated，中文 pcm 16 kHz，append Base64，turn_detection=null 后 commit。text 加 stash 整条替换，completed.transcript 收口|手动和 server_vad 加 session.finish 两次各 10 次临时稿，均命中“窗台、三、花”。生产只用手动。|
|qwen4-35b-a3b|POST /compatible-mode/v1/chat/completions，stream=true，顶层 enable_thinking=false。SSE delta.content 至 stop 与 DONE，独立测试 delta.tool_calls 参数分片|两次 HTTP 200，普通短答与 lookup_knowledge 参数均有效。此探针未执行工具。|
|qwen-audio-3.1-tts-flash|WSS /api-ws/v1/inference，SpeechSynthesizer，longanhuan_v3.1，pcm 24000。run-task → task-started → 两次 continue-task → finish-task → result-generated 与二进制 → task-finished|按 PCM16LE 单声道处理。逗号主动结束 39600 样本，首包 340 ms。完整回复 53040 样本，首包 480 ms。不同句长，不能归因于标点。另一次首包后直接关闭，无 finish-task。|

首包含握手。未验证字级时间戳、设备实际播放、听感、服务端取消计费或第三方留存。用独立合成任务确定句界。原始异常和正文不对外返回。参数参考[识别客户端事件](https://help.aliyun.com/zh/model-studio/qwen-asr-realtime-client-events)、[识别返回](https://help.aliyun.com/zh/model-studio/qwen-asr-realtime-server-events)、[合成事件](https://help.aliyun.com/en/model-studio/qwen-audio-tts-server-events)。
