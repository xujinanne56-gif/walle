# 首版验收跟踪 · 2026-12-29

本轮进入 FC-03，电脑真人三轮仍待测。A 为 Pipecat，B 为 LiveKit。自动用例和真实云请求分别记录。iPhone Safari 两列一律未测，未开放局域网。

|需求|现有证据|未通过项|
|---|---|---|
|R01 Intel 兼容|[隔离锁与本机推理](../logs/fc03-verify.json)，[媒体基线](compatibility.md)|LiveKit 本机 Server、双向房间和作业|
|R02 实时语音|[百炼短句](provider-matrix.md)，[A 真实 WebRTC 对端](../logs/fc03-cascade.json)|电脑真人三轮、真人追问与外放，B 全链|
|R03 开始和结束|[静音、解除、关闭](../logs/fc03-final-ice.json)，[浏览器适配器单测](../logs/fc03-contract.log)|物理麦克风指示、真实权限恢复|
|R04 交接|[单租约、设备与一次性句柄](../tests/test_leases.py)|通话中切换、两个方向的真机竞态|
|R05 打断|[句级历史](../tests/test_history.py)，[播放门槛](../tests/playout.cjs)，[工作端确认](../tests/test_processor_controls.py)|真实输出映射、半句止声、切换后请求上下文|
|R06 话轮|A 已使用 Silero 和 Smart Turn v3.2，两档初值可选|咳嗽、附和、中文停顿、回声与两档对比|
|R07 动画和工具|[标签和分句](../logs/fc03-shared.log)，[本机资料](../shared/knowledge/walle.md)，四态事件与输出图|真机同步、慢查垫话及动作验收|
|R08 可观测性|有脱敏阶段事件、连通诊断及故障提示|首声实测分布、故障矩阵|
|R09 配对与手机|[本机配对、同源与 CSRF](../tests/test_gateway_auth.py)，仅绑定回环|受信 HTTPS、局域网授权、Safari、主屏幕和后台恢复|
|R10 隐私|音频仅在内存处理，无摄像头，关闭正文日志和模型 WAV，结束清空历史|双栈和手机缓存复查，云端留存策略未核实|
|R11 二期|未启动|不计入首版|

先执行[电脑实测](../tests/manual/desktop.md)。FC-03 通过后才能复测 B 的前置条件。两栈都通过以后再用“等一下，我还没说完”及“你刚才说到哪了”检查中断与双向交接。核对播放回执、已播历史与新请求中的上下文，不保存真实对话。
