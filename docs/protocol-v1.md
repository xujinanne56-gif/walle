# 会话协议 v1 · 回环开发

业务请求仅同源。GET /api/status 只返回脱敏诊断，无授权、无模型调用。Mac 终端运行 `python3.11 -B ops/pair.py` 生成两分钟一次性口令。POST /api/v1/pair 仅收 code，限速后核销，签发一小时 HttpOnly、SameSite=Strict 的设备 Cookie 及 CSRF。GET /api/v1/capabilities 可恢复 CSRF。所有写入核对精确 Origin，除首次配对外必须有 X-CSRF-Token。局域网未开启。

所有下列路径相对 /api/v1。POST sessions 传 framework、preset、muted、request_id，可选 handoff_id。201 原子占位，重复同请求返回原租约，竞争返回 409。工作端缺失 503。POST sessions/{sid}/offer 只收 type 和 sdp。每五秒 POST heartbeat 传 request_id 与 last_event_seq。十五秒不续租双端清理。POST close 传 reason、request_id 和可选 last_playback_ack（turn_id 与 payload）。202 继续 GET status，未确认子进程退出不解锁。仅 switch 产生同设备 60 秒单次交接。会话门锁使用内核文件锁，工作进程继承，重启后残存子进程继续排他。LiveKit 令牌尚不可签发。

可靠通道包见 [protocol.py](../shared/protocol.py)。每方向序号从一开始。丢包停止本连接，不凭缺失数据补历史。工作端仅通过继承的 Unix socketpair 提交 user、segment、ack、cancel、clear，history 按请求号返回权威快照。前端不能直接写终稿、助手文字或样本上限。仅保留最近十二轮有效用户终稿和连续已播完整句，unknown、未播尾句、工具和动作不写入。结束清空。
