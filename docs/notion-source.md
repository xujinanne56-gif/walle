# 实时语音交互网页仿真模拟器完整开发方案（LiveKit Agents & Pipecat 双栈版 · Qwen4 焕新底座）

- 来源：https://app.notion.com/p/LiveKit-Agents-Pipecat-Qwen4-444341819c7d800a9eccc920be52a130
- 所属：语音机器人技术架构调研
- Notion 最后编辑：2026-12-28 11:28（UTC+8）

---

## 一、 项目背景与核心需求定义

### 1.1 项目背景与三大工程痛点

本项目面向**具身情感陪伴与智能交互机器人**（以桌面“瓦力 WALL-E”形态为原型，配备双 OLED 动态微表情屏、颈部俯仰/偏航多自由度舵机、麦克风阵列与摄像头，并可扩展至展厅导购等开放声场服务机器人）。在物理样机硬件投产与端云架构定型前，研发团队面临三大核心痛点：

1. **物理样机软硬耦合重、联调排障周期过长**：在硬件结构件、板载前端声学 DSP 与下位机舵机驱动尚未完全定型前，若直接依赖实体样机调试大模型语音链路与表情动作协同，任何声学回声、网络抖动或动作失步都会拉长排障链条，试错成本极高。
2. **大模型语音架构面临“交互体感—响应延迟—算力成本”不可能三角**：
   - **原生全双工路线（如 GPT-Live / Moshi）**：打断延迟极低（\~200ms）、能感知叹气等副语言信号，但连续音频 Token 算力开销高昂，且外部知识库检索（RAG）、复杂工具调用（Function Calling）与内容合规护栏难以精确控制；
   - **双流音视解耦路线（如 Qwen3-Omni Thinker-Talker）**：原生融合语音与摄像头画面理解并直接流式吐出语音，但需实测长会话稳定性与工具编排灵活性；
   - **流式级联路线（Streaming ASR → LLM → Streaming TTS）**：算力成本最低、文本中间层透明可控、RAG 与工具调用最成熟，但传统级联极易暴露“等待冷场”或“句中换气被抢话”的回合制机械感。
3. **主流实时语音开源框架缺乏同基线实测选型依据**：工业界最成熟的两套框架——**LiveKit Agents**（托管式会话引擎 + 独立 WebRTC SFU 媒体服务器）与 **Pipecat**（无中间件点对点直连 + 细粒度 Frame 帧管道）在弱网抗丢包、打断后上下文已播字数对齐精度以及自定义硬件控制帧二开效率上各有所长，亟需在同一硬件与模型底座下完成实测对标。

### 1.2 系统定位：我们要做一个什么产品？

依托团队现有的 **单机 4 × NVIDIA H800（320GB HBM3）GPU 开发服务器**，在浏览器网页端搭建一套 **“硬件在环前置（Pre-HIL）的实时语音交互与瓦力具身仿真双栈工作台”**。

该系统在底层构建一套 **100% 私有化常驻的共享 GPU 模型推理池**，在中层通过端口隔离并行运行 **LiveKit Agents（环境 A）** 与 **Pipecat（环境 B）** 两套编排后端，在顶层提供统一的 **WebRTC 实时音视频与虚拟瓦力交互网页**——让算法、软件与产品团队无需等待物理硬件就绪，打开浏览器即可免耳机直接与虚拟“瓦力”进行类 GPT-Live 的实时语音对话、打断压测、表情舵机联调与多架构 A/B 评测。

### 1.3 五大核心业务与技术需求

1. **需求一：实现类 GPT-Live 的全双工自然语音体感**
   - **极速响应**：通过本地 `Qwen4-35B-A3B` 极速推理与中文“首短后长”渐进首句微切分，将级联链路端到端首包发声延迟（TTFA）压缩至 **`285ms–340ms`** 的人类自然对话区间；遇到慢速外部工具调用时，在 `300ms` 内自动播报过渡垫话（Filler Speech）消灭死寂冷场。
   - **随时真打断与防自激**：支持笔记本扬声器免耳机外放测试，用户有效插话时机器人在 **`<= 50ms`** 内干脆闭嘴，不产生自身回声死循环，并严格按**用户耳朵实际听到的字数**截断多轮上下文记忆。
   - **社交分寸感（不乱断、不抢话）**：机器人播报期间自动过滤轻咳、桌面碰撞声及用户的“嗯、对”单字附和词（假打断可在 `1.2s` 内自动平滑续播）；用户说话中途思考换气或分段报号码时稳定保持倾听（Hold），绝不生硬抢话。
2. **需求二：LiveKit Agents 与 Pipecat 双框架同台控制变量对标**
   - 同一台服务器并行暴露环境 A（`:8443` LiveKit 栈）与环境 B（`:8444` Pipecat 栈），底层共用同一组推理端口，支持研发人员浏览器双开 Tab、用同一副麦克风公平对比两套框架的打断手感、工程稳定性与代码扩展体验，输出最终生产框架选型结论。
3. **需求三：三大语音模型架构一键热切换验证**
   - 支持在网页控制台免重启切换 **路线 1（****`Qwen4-35B-A3B`**** 极速流式级联）**、**路线 2（****`Qwen3-Omni-30B-A3B`**** 16kHz 音频 + 1fps 摄像头画面音视协同）** 与 **路线 3（****`Moshi / PersonaPlex`**** 原生全双工）**，量化验证极速级联架构能否以极低算力成本逼近原生全双工的交互上限。
4. **需求四：“瓦力”虚拟具身替身与音画动作同帧联动**
   - 在网页中央渲染虚拟瓦力双 OLED 眼睛微表情屏与颈部俯仰（Pitch）/ 偏航（Yaw）姿态舞台，结合 WebRTC 媒体轨与 Data Channel 控制轨，实现\*\*四态视觉反馈（专注倾听 / 150ms 歪头眨眼掩护思考等待 / 说话频谱包络律动 / 打断微愣收声）\*\*与语音首包的同帧同步，提前定型具身控制协议。
5. **需求五：恶劣声学工况压测与全链路量化遥测闭环**
   - 网页左栏提供**本地噪声混音器**（一键向麦克风流混入舵机齿轮电机自噪或客厅/展厅背景人声）以及**话轮策略三旋钮在线调参台**（一键切换“干脆问答档”与“情感倾诉陪伴档”）；右栏实时绘制每轮 `VAD→EoT`、`LLM TTFT`、`TTS TTFB`、`总 TTFA` 耗时瀑布图并支持导出 JSONL 评测报告。

### 1.4 仿真验证向物理真机量产的迁移路径

- **服务端编排与推理池 100% 复用**：仿真阶段验证定型的后端编排流水线与 GPU 推理池可直接用于量产环境；物理真机接入时，仅需将网页端 WebRTC 客户端替换为机器人嵌入式板卡上的原生 WebRTC SDK（对接板载麦克风阵列硬件 3A DSP）。
- **具身动作协议零成本平移**：网页 Data Channel 联调成熟的 `walle_motion` JSON 指令契约与时间戳对齐逻辑，可直接桥接至物理真机的下位机串口协议或 ROS 2 运动控制节点。

---

## 二、 开发机硬件要求与 4×H800 资源规划

### 2.1 宿主机非 GPU 硬件基线与单路并发开销

**核心原则**：LiveKit Agents 与 Pipecat 编排进程（含 WebRTC 收发、Opus 编解码、Silero VAD、Smart Turn v3 / Turn Detector `v1-mini`）**全部运行在 CPU 上，占用 ****`0 MB`**** 显存**；4 张 H800 显存 100% 归属底层共享模型池。

- **单路并发语音会话开销**：仅消耗 `0.2–0.5 核 CPU` + `150MB–300MB 内存` + `0 MB 显存`。
- **宿主机推荐配置基线**：
  - **CPU**：`>= 16 核`（同时运行 LiveKit SFU + 双框架 Worker + 双前端，日常占用小于 10 核）。
  - **系统内存（RAM）**：`>= 64GB`（推荐 `128GB+`，用于大模型权重加载时的页缓存及 `Qwen4` 可选的 Engram 查表内存卸载）。
  - **磁盘存储**：预留 `350GB–500GB NVMe SSD`（四组新一代模型权重 + Docker 容器镜像 + 压测音频语料约占 220GB–280GB）。

### 2.2 4 × H800（320GB VRAM）共享推理池物理隔离方案

严禁为两套框架重复启动两套相同模型。底层统一暴露标准 HTTP/WebSocket 推理微服务，供环境 A 与环境 B 同时调用，彻底消除算力抢占引起的尾延迟抖动：

| 物理 GPU / 端口 | 部署模型与推理引擎（2026.12 栈） | 职责与显存预算（单卡 80GB） |
| --- | --- | --- |
| **GPU 0** (`:8002` `:8005` `:8006`) | `SenseVoiceSmall / Qwen3-ASR` + `CosyVoice 3.0 / Qwen3-TTS` + `BGE-M3` | **级联语音与检索专卡**：流式富文本 ASR（\~4GB）+ 流式 TTS（一期 HTTP `24kHz PCM` / 二期双向 WS，首帧 50–60ms，\~10GB）+ 向量检索重排（\~4GB），余 \~60GB |
| **GPU 1** (`:8003`) | `Qwen3-Omni-30B-A3B-Instruct` | **双流音视专卡**：MoE Thinker-Talker 架构（35B 总参 / 3B 激活 + 6.2GB Talker），原生支持 16kHz 语音 + 1fps 摄像头抽帧与 Audio Function Call（BF16 占 \~65GB） |
| **GPU 2** (`:8004`) | `Moshi / PersonaPlex` (7B + Mimi Codec) | **原生全双工专卡**：独占单卡保障每 80ms 严格吐出双通道音频 Token，校准 160–200ms 极致打断天花板（BF16 占 \~22GB） |
| **GPU 3** (`:8001`) | **`Qwen4-35B-A3B-FP8`** (`vllm:qwen4` / `SGLang`) | **级联主力大脑专卡**：35B MoE（仅 3.3B 激活）+ 20.5B Engram + 2B MTP + 75% 线性注意力层；关闭思考链后 TTFT `~35ms`、解码 `230+ tok/s`（整包占 \~60GB；Engram 卸载后仅 \~38GB） |

> **弹性越级拓扑（可选）**：若需压测两千亿级旗舰推理上限，可将 `GPU 2` 的 `Moshi` 迁入 `GPU 0` 合住（合计仅占 \~40GB），腾出 **`GPU 2 + GPU 3`**** 组成 ****`TP=2`****（160GB 显存池）** 部署 `Qwen3.6-235B-A22B (AWQ-INT4)`（权重约 124GB，双卡 NVLink 下 TTFT 约 80ms）。

### 2.3 远程机房部署的两大网络红线与穿透方案

1. **解锁浏览器麦克风 HTTPS 安全锁（Secure Context）**：
   - Chrome 严禁非 `localhost` 的明文 `http://远程IP` 调用 `navigator.mediaDevices.getUserMedia`。
   - **单人开发最快解法（SSH 本地端口转发）**：在笔记本执行 `ssh -L 3000:127.0.0.1:3000 -L 3001:127.0.0.1:3001 -L 7880:127.0.0.1:7880 -L 7860:127.0.0.1:7860 user@H800_IP`，浏览器直接访问 `http://localhost:3000` 即可免证书开启麦克风（前提是宿主机 UDP 媒体端口可达）。
   - **团队共享解法（Caddy 内网 HTTPS）**：宿主机用 Caddy 监听 `:8443` / `:8444` 自动签发内网 TLS 证书反代 `:3000` / `:3001`。
2. **防止 WebRTC UDP 媒体流黑洞（防火墙与 TURN 穿透）**：
   - WebRTC 语音流必须走 **UDP 端口段**（不能仅靠单条 TCP SSH 隧道）。若机房内网直通，需放行宿主机 `50000-50100/udp` 并在 `livekit.yaml` 填写真实宿主机 IP（`node_ip`）。
   - **超算跳板机封死全部 UDP 时的兜底方案**：启用 LiveKit Server 内置的 **嵌入式 TURN 服务（配置 ****`TURN/TCP`**** 或 ****`TURN/TLS`**** 复用 3478/5349 TCP 端口）**，让 WebRTC 媒体包通过 TCP 隧道穿透防火墙。

---

## 三、 LiveKit Agents 与 Pipecat 原生实现对照与选型边界

### 3.1 七大核心语音机制实现对照

- **1. 打断后的“已播字数”上下文记忆截断（Interruption Context Sync）**
  - **LiveKit Agents**：`AgentSession` 深度绑定 WebRTC Room 客户端**实际播放进度（Played Position）** + TTS 词级时间戳对齐，打断瞬间自动将 `ChatContext` 截断至用户真正听到的字；内置 `aec_warmup_duration=3.0s` 防止开口前 3 秒被自身回声误打断。
  - **Pipecat**：向管线广播高优先级 `InterruptionFrame` 瞬清 TTS 与发送缓冲；`LLMAssistantContextAggregator` 仅聚合已收到传输层**实际播放消费回执**的 `TTSTextFrame`，未播出的帧天然不入库。
- **2. 声学 VAD + 音频话轮检测 + 策略三旋钮（Dynamic Endpointing & Policy Tuning）**
  - **LiveKit Agents**：`silero.VAD` + **Turn Detector v1 / ****`v1-mini`**（联合用户音频韵律 + Agent 上一句提问上下文消歧），原生暴露 `unlikely_threshold`、`min_endpointing_delay`、`max_endpointing_delay` 三旋钮并支持会话期 `update_options()` 动态热更新。
  - **Pipecat**：`SileroVADAnalyzer` + 原厂 **`LocalSmartTurnAnalyzerV3`**（8M Whisper Tiny 音频分类头，纯 CPU \~12ms 推理，零 STT 文本依赖），支持动态调整静音确认窗口与完结阈值。
- **3. 双阈值自适应打断与假打断恢复（Adaptive Interruption Handling）**
  - **LiveKit Agents**：播报期自动抬高门槛——通过 `min_interruption_duration=0.35`（过滤突发敲击/轻咳）、`min_interruption_words=2`（过滤“嗯”、“对”单字附和词）拦截误触发；支持 `false_interruption_timeout=1.2` + `resume_false_interruption=True` 在假打断后平滑恢复播报。
  - **Pipecat**：在 `PipelineParams` 中挂载 `MinWordsInterruptionStrategy(min_words=2)`，确保机器人说话期间只有用户说出 `>= 2` 个词的真实插话才广播 `InterruptionFrame` 清空队列。
- **4. 无冷场工具调用与并发垫话（Async Function Calling + Filler Speech）**
  - **LiveKit Agents**：`@function_tool` 配合 `ctx.with_filler()` 或 `session.say(..., add_to_chat_ctx=False)` 即刻发声（亦可直推本地预录 `24kHz PCM` 瓦力音效帧实现 `0ms` 零显卡开销垫话），并用 `ctx.update()` 转为后台非阻塞执行。
  - **Pipecat**：监听 `@llm.event_handler("on_function_call_start")`，第一时间向队列推入 `TTSSpeakFrame` 或预录 `OutputAudioRawFrame` 绕过 LLM 直奔输出轨掩护 API 请求。
- **5. 中文渐进分句、原生脏数据清洗、双向流式 TTS 与 WebRTC 推流**
  - **自带与需扩展边界**：两套框架**原生自带**底层 WebRTC 推流（UDP Opus PLC 丢包隐藏、自适应 Jitter Buffer、Paced 20ms 实时发帧与瞬时打断清空）及 Markdown 脏数据过滤器（LiveKit `tts_text_transforms=["filter_markdown", "filter_emoji"]`；Pipecat `MarkdownTextFilter` + `PatternPairAggregator`）；但两者默认分句器均为**固定句末强标点切分**，需挂载本方案 `7.1` 定制的**中文首短后长渐进分句器**；且标准 `openai.TTS` 插件底层为单句 HTTP POST，需按 `5.3` 规范区分一期 HTTP Raw PCM 与二期双向 WebSocket TTS。
- **6. 流式抢跑 RAG 与投机性预推理（Speculative RAG & Experimental Prefill）**
  - **抢跑 RAG（P0 必选）**：LiveKit 监听 STT `interim_transcript`、Pipecat 拦截 `InterimTranscriptionFrame`，在用户闭嘴前完成向量库预检索并缓存，断句瞬间 `0ms` 注入。
  - **投机性 LLM 预推理（P2 实验开关）**：LiveKit 原生提供 `preemptive_generation=True` 可在最终断句前预生成（用户续说则自动 Abort）。因本地 H800 跑 `Qwen4` 的 TTFT 仅 `~35ms`，默认关闭以防误触发舵机副作用，仅保留为网页评测对比开关。
- **7. 全双工模型兼容与瓦力具身动作分发**
  - **LiveKit Agents**：通过 `RealtimeModel / DuplexModel` 统一抽象全双工接口；动作与遥测走 WebRTC `publish_data`（Data Channel）或 RPC。
  - **Pipecat**：提供 Realtime Service 处理器；可在流水线内直接自定义 `RTVIServerMessageFrame` 与音频帧并行下发。

### 3.2 双环境并行验证定位

- **环境 A（LiveKit Agents 栈）**：重点验证**跨网抗丢包稳定性、假打断平滑续播、多人/远场音视协同（摄像头 1fps 轨直推 ****`Qwen3-Omni`****）、开箱即用的播放字数对齐与集群级可观测性**。
- **环境 B（Pipecat 栈）**：重点验证**单机/边缘板卡无中间件极简部署，以及在 ASR、LLM、TTS 之间细粒度插入自定义渐进分句帧、副语言帧与硬件舵机控制帧的二开效率**（后续生产也可在 Pipecat 中挂载 `LiveKitTransport` 融合两者优势）。

---

## 四、 双环境分层架构与端口隔离矩阵

| 模块层级 | 环境 A（LiveKit 仿真栈） | 环境 B（Pipecat 仿真栈） |
| --- | --- | --- |
| **HTTPS 访问入口** | `https://<H800_IP>:8443`（反代 `:3000`） | `https://<H800_IP>:8444`（反代 `:3001`） |
| **前端脚手架底座** | Next.js + `@livekit/components-react`（基于 `agents-playground` / `agent-starter-react`） | Vite React + `@pipecat-ai/client-react` + `voice-ui-kit`（RTVI 协议） |
| **WebRTC 信令与网关** | `livekit-server` SFU：`:7880/tcp`（含 `:7881/tcp` 回退与 `:3478` TURN） | FastAPI + `SmallWebRTCTransport` 直连 SDP 交换：`:7860/tcp` |
| **WebRTC 媒体 UDP 段** | `50000-50050/udp` | `50051-50100/udp` |
| **共享 GPU 推理池** | 共连本机 `127.0.0.1` 的 `:8001` (`Qwen4-35B-A3B`)、`:8002` (ASR)、`:8003` (`Qwen3-Omni-30B-A3B`)、`:8004` (`Moshi`)、`:8005` (TTS)、`:8006` (RAG) | 同左，100% 共享底层推理接口 |

---

## 五、 网页端体验规范、高阶话轮策略与 TTS 低延迟管线

### 5.1 浏览器端必须做对的 4 个声学与视觉细节

1. **强制锁定浏览器硬件 3A 且严禁旁路播音**：<br />`getUserMedia` 必须显式开启 `{ echoCancellation: true, noiseSuppression: true, autoGainControl: true }`；下行 TTS 音频**必须走同一个 ****`RTCPeerConnection`**** 的远端音轨播放**（严禁走独立 WebSocket 喂 WebAudio / `<audio>`，否则浏览器 AEC 拿不到下行参考信号，笔记本外放测试必产生回声自激）。
2. **四态视觉反馈消灭感知延迟（Visual Backchanneling）**：
   - `listening`（用户说话）：瓦力双眼微放大专注倾听，声波环随麦克风输入音量跳动；
   - `thinking`（VAD 触发 \~150ms 微停顿）：瓦力立即做出**轻微歪头 + 眨眼**动画，从视觉上填补 200–300ms 的推理空窗；
   - `speaking`（下行首帧到达）：用 Web Audio `AnalyserNode` 实时提取下行音轨频谱包络，驱动瓦力眼神弯起与机身律动；
   - `interrupted`（用户有效插话瞬间）：下行音轨 **30ms 内瞬断静音**，瓦力做出“微愣收声 → 切回倾听”的物理反馈。
3. **音视频与控制信令双轨分离**：<br />音频（16kHz 上行 / 24kHz 下行）与摄像头抽帧（1fps）走 **SRTP Media Track**；瓦力舵机姿态、策略热更新与耗时账本走 **SCTP Data Channel**，严禁混入音频流。
4. **内置压测混音器、三旋钮调参台与耗时仪表盘**：<br />网页左栏提供 Web Audio `GainNode` 干扰混音器（一键混入“舵机齿轮自噪”或“客厅电视人声”）及话轮策略双档位热切换开关；右栏实时绘制每轮 `TTFT / TTFB / TTFA` 瀑布图并支持 JSONL 导出。

### 5.2 逼近真人分寸感的三层进阶话轮策略

#### 1. 双阈值自适应打断（Adaptive Interruption —— P0 默认启用）

- **静默监听期**：高灵敏度（Silero VAD 阈值 `0.5` + `250ms` Pre-roll 前滚缓冲），确保轻声开口也不丢首字。
- **机器人播报期**：自动抬高门槛——要求人声持续满 **`350ms`**（过滤桌面碰撞、轻咳）且识别有效词数 **`>= 2 词`**（过滤用户边听边回的“嗯”、“对”等附和词）。若疑似打断后 `1.2s` 内无有效新语义，自动触发\*\*假打断恢复（Resume False Interruption）\*\*继续播完剩余语音。

#### 2. 策略三旋钮联合调优（Policy Tuning —— P0 在线双档位 + 离线网格扫描）

| 策略旋钮参数 | 档位 A：干脆问答 / 导购指令档 (`fast_qa`) | 档位 B：情感倾诉 / 深度陪伴档 (`companion`) |
| --- | --- | --- |
| **`eot_threshold`****（完结置信度）** | `0.50`（语义较完整即快速接话） | `0.72`（要求明确的降调或完整句意才接话） |
| **`min_action_delay`****（最短等待）** | `0.15s`（追求 280–330ms 极速干脆反馈） | `0.32s`（配合歪头眨眼倾听，留足换气思考窗口） |
| **`max_silence_timeout`****（兜底超时）** | `1.20s` | `2.50s`（容忍长停顿与哽咽，误抢话率压至 3% 内） |

- **离线帕累托校准（****`eval/policy_grid_search.py`****）**：参照 `eot-bench` 方法，使用 100–200 条真实中文多停顿语料离线扫描上述三参数网格，绘制 **“平均断句延迟 vs. 误抢话率”帕累托前沿曲线**并回填预设。

#### 3. 投机性预推理开关与副作用隔离（Speculative Prefill —— P2 实验对比项）

- 网页左栏默认关闭 `speculative_prefill`；开启实验对比时，在断句最终拍板（Final EoT）前**仅允许纯文本生成与 TTS 首包缓冲暂扣，严禁下发 ****`walle_motion`**** 动作帧或调用外部写操作 Tool**；用户续说即刻 Abort 丢弃暂扣缓冲。

### 5.3 `Qwen4` 极速吐字、中文渐进分句、原生清洗与 `:8005` TTS 双阶段选型

1. **强制关闭慢思考链（Non-thinking Voice Mode）**：实时语音请求必须传入 `extra_body={"chat_template_kwargs": {"enable_thinking": False}}` 关闭 `<think>` 块输出，将 `Qwen4-35B-A3B-FP8` 首字 TTFT 锁定在 **`30ms–45ms`**（解码吞吐 `230+ tok/s`）。
2. **中文“首短后长”渐进式微切分规则（****`shared/zh_progressive_chunker.py`****）**：
   - **首包极速抢跑（****`Chunk #1`****）**：累计有效汉字（剔除标点与空白）达到 **`>= 6`**** 字**且遇到任意弱/强标点（`，、！？。；：,!?;:`）立刻截断送入 TTS（既避免单字 `"嗯，"` 碎切导致多音字或语调崩坏，又能在 \~25ms 内极速切出 `"嗯，我懂你的感受，"` 抢先发声）。
   - **后续整句保韵律（****`Chunk #2+`****）**：首包发声可争取 `450ms–650ms` 播放掩护期，切分器自动切换为 **`>= 18`**** 个有效汉字且仅遇强句末标点（****`。！？；\n`****）** 才切分；若遇超长无句号口语流，在累计 **`>= 42`**** 字**时允许在逗号处安全降级切分防憋死。
3. **原生脏数据过滤与跨 Token 动作标签保护**：
   - **框架原生清洗**：LiveKit 开启 `tts_text_transforms=["filter_markdown", "filter_emoji"]`；Pipecat 挂载 `text_filters=[MarkdownTextFilter()]`，自动剥离 `**`、列表序号、URL 链接与 Emoji（不影响网页端完整字幕渲染）。
   - **跨 Token 标签驻留**：流式吐字常将 `[MOTION:happy,10,-5]` 劈成 `"[MOT"` + `"ION:happy..."` 两个碎片。分句器必须在缓冲区尾部检测未闭合的 `[MOTION...` 前缀并驻留等待 `"]"`，完整提取推入 Data Channel 后再放行纯台词，杜绝 TTS 把半截标签念出声。
4. **`:8005`**** 流式 TTS 双阶段协议选型（消除 ****`openai.TTS`**** 假双工盲区）**：

| 维度 | 一期快速基线：HTTP Chunked `Raw PCM`（Day 1–3） | 二期满血终态：双向流式 WebSocket / gRPC（Day 4+） |
| --- | --- | --- |
| **接入方式** | 复用框架内置 `openai.TTS` / `OpenAITTSService` 持久 HTTP 连接池 | `:8005` 暴露原生双向 WS；LiveKit 继承 `tts.SynthesizeStream`，Pipecat 继承 `WebsocketTTSService` |
| **输入/输出协议** | 按渐进分句块发送 HTTP POST；**强制 ****`response_format="pcm"`****（24kHz 无头裸流，严禁 MP3）** | **Input Text Streaming（Token 级直推同一 WS 会话）** + 20ms `24kHz Raw PCM` 帧流回传 |
| **韵律与延迟表现** | 首帧 `50–65ms`；靠“首句 >=6 字 + 后续整句 >=18 字”减少切口，性价比极高 | 模型内部隐状态（KV Cache）跨逗号自动缝合韵律上下文，**零切口换气断层**，无需外层攒句 |

### 5.4 跨框架统一 Data Channel JSON 报文契约

```json
// 1. 瓦力表情与多自由度舵机同步帧（后端 -> 前端，同首包音频帧下发）
{
  "type": "walle_motion",
  "ts_ms": 1766645200120,
  "state": "speaking",
  "eye_expression": "empathetic",
  "head_pitch_deg": -12,
  "head_yaw_deg": 8
}
```

```json
// 2. 单轮交互全链路遥测帧（后端 -> 前端，用于右侧评测栏绘制瀑布图与导出）
{
  "type": "turn_metrics",
  "framework": "livekit",
  "engine_mode": "cascade_qwen4",
  "policy_preset": "companion",
  "vad_to_eot_ms": 165,
  "llm_ttft_ms": 35,
  "first_chunk_wait_ms": 24,
  "tts_ttfb_ms": 55,
  "webrtc_jitter_ms": 30,
  "total_ttfa_ms": 309,
  "interrupted": false,
  "false_interruption_recovered": false
}
```

```json
// 3. 话轮三旋钮与抗打断策略在线热更新帧（前端左栏控制台 -> 后端，免重启即时生效）
{
  "type": "policy_update",
  "preset": "companion",
  "turn_tuning": {
    "eot_threshold": 0.72,
    "min_action_delay_sec": 0.32,
    "max_silence_timeout_sec": 2.50
  },
  "barge_in_guard": {
    "min_interruption_duration_sec": 0.35,
    "min_interruption_words": 2,
    "resume_false_interruption": true,
    "speculative_prefill": false
  }
}
```

---

## 六、 工程目录与基础设施配置（Docker / Caddy / LiveKit）

### 6.1 统一仓库目录结构

```txt
walle-voice-sim/
├── docker-compose.yml              # 编排 GPU 0-3 推理池(Qwen4/Qwen3-Omni/Moshi)、LiveKit SFU 与 Caddy
├── Caddyfile                       # 内网自签名 HTTPS 反代 (:8443 -> :3000, :8444 -> :3001)
├── livekit.yaml                    # LiveKit SFU UDP 段与嵌入式 TURN 配置
├── shared/
│   ├── zh_progressive_chunker.py   # 双栈共用：中文首短后长渐进分句 + 跨 Token [MOTION:...] 安全剥离状态机
│   ├── protocol.py                 # Data Channel 动作、遥测与 policy_update 报文校验
│   └── fillers/                    # 预录 24kHz Raw PCM 瓦力过渡垫话音效（0ms 零显卡开销掩护慢工具）
├── eval/
│   ├── policy_grid_search.py       # 离线三旋钮(threshold/delay/timeout)帕累托扫描脚本
│   └── zh_pause_corpus/            # 中文思考停顿、报号码、附和词与叹气评测音频集
├── env_a_livekit/
│   ├── agent_worker.py             # LiveKit AgentSession（集成渐进分句、原生清洗、自适应打断与三路线切换）
│   └── web/                        # 基于 agent-starter-react 定制的三栏仿真前端 (:3000)
└── env_b_pipecat/
    ├── server.py                   # FastAPI SmallWebRTC /api/offer SDP 信令服务 (:7860)
    ├── pipeline.py                 # Pipecat 帧管道（渐进分句 + MarkdownTextFilter + MinWords 抗误打断）
    └── web/                        # 基于 RTVI Client + voice-ui-kit 的三栏仿真前端 (:3001)
```

### 6.2 网关与媒体穿透配置（`Caddyfile` & `livekit.yaml`）

```txt
# Caddyfile
https://:8443 {
    tls internal
    reverse_proxy 127.0.0.1:3000
}
https://:8444 {
    tls internal
    reverse_proxy 127.0.0.1:3001
}
```

```yaml
# livekit.yaml（含 UDP 端口段与超算防火墙 TURN/TCP 穿透兜底）
port: 7880
rtc:
  tcp_port: 7881
  port_range_start: 50000
  port_range_end: 50050
  node_ip: REPLACE_WITH_H800_SERVER_IP
  use_external_ip: false
turn:
  enabled: true
  udp_port: 3478
  tls_port: 5349
keys:
  devkey: secret_walle_2026_sim_key
```

### 6.3 容器编排骨架（`docker-compose.yml`）

```yaml
services:
  # GPU 3: 级联主力大脑 Qwen4-35B-A3B-FP8 (勿裸跑 114GB BF16 版；超大并发可追加 --engram-config.disk_offload)
  gpu3-vllm-qwen4:
    image: vllm/vllm-openai:qwen4
    network_mode: host
    command: >
      --model /models/Qwen4-35B-A3B-FP8
      --served-model-name Qwen4-35B-A3B
      --enable-prefix-caching
      --kv-cache-dtype fp8
      --gpu-memory-utilization 0.90
      --port 8001
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              device_ids: ["3"]
              capabilities: [gpu]
    volumes:
      - /data/models:/models

  # GPU 1: 双流音视协同模型 Qwen3-Omni-30B-A3B-Instruct (BF16 ~65GB, 含 Thinker + Talker)
  gpu1-qwen3-omni:
    image: qwenllm/qwen3-omni:latest
    network_mode: host
    command: >
      --model /models/Qwen3-Omni-30B-A3B-Instruct
      --port 8003
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              device_ids: ["1"]
              capabilities: [gpu]
    volumes:
      - /data/models:/models

  # GPU 0 (:8002 ASR / :8005 流式 PCM & WS TTS / :8006 BGE-M3) 与 GPU 2 (:8004 Moshi) 同理按 device_ids: ["0"], ["2"] 绑定启动

  livekit-sfu:
    image: livekit/livekit-server:latest
    network_mode: host
    command: --config /etc/livekit.yaml
    volumes:
      - ./livekit.yaml:/etc/livekit.yaml

  caddy-https:
    image: caddy:2-alpine
    network_mode: host
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile
```

---

## 七、 前后端核心代码骨架（含中文渐进分句、原生清洗与自适应打断）

### 7.1 双栈共享模块：中文渐进分句与跨 Token 标签剥离器（`shared/zh_progressive_chunker.py`）

```py
import re
from typing import List, Tuple

# 匹配完整动作指令，例如 [MOTION:empathetic,-12,8]
MOTION_FULL_RE = re.compile(r"\[MOTION:(\w+),(-?\d+),(-?\d+)\]")
# 匹配缓冲区末尾尚未闭合的半截标签前缀（如 "[", "[MOT", "[MOTION:happy,10"），防止流式劈开被 TTS 误读
PARTIAL_MOTION_TAIL_RE = re.compile(r"\[(?:M(?:O(?:T(?:I(?:O(?:N(?::[^\]]*)?)?)?)?)?)?)?$")

WEAK_OR_STRONG_PUNCT_RE = re.compile(r"[，、！？。；：,!?;:\n]")
STRONG_PUNCT_RE = re.compile(r"[！？。；!?;:\n]")
NON_CONTENT_RE = re.compile(r"[\s，、！？。；：,!?;:\"'“”‘’（）()\[\]*#_`~-]")

MotionTuple = Tuple[str, int, int]  # (eye_expression, head_pitch_deg, head_yaw_deg)


class ZhProgressiveChunker:
    """
    中文渐进式首短后长切分器（LiveKit Agents 与 Pipecat 共用核心状态机）：
    1. Chunk #1（首包抢跑）：有效字数 >= first_min_chars (默认 6) 且遇弱/强标点即切，跳过 1-2 字碎词防语调崩坏；
    2. Chunk #2+（长句保韵律）：有效字数 >= next_min_chars (默认 18) 且遇强句末标点才切；
       若超长无句号口语累计 >= hard_max_chars (默认 42)，降级在逗号处安全切分防憋死；
    3. 跨 Token 标签保护：尾部发现未闭合的 [MOTION:... 半包时自动驻留，完整匹配后剥离并输出动作元组。
    """

    def __init__(self, first_min_chars: int = 6, next_min_chars: int = 18, hard_max_chars: int = 42):
        self.first_min_chars = first_min_chars
        self.next_min_chars = next_min_chars
        self.hard_max_chars = hard_max_chars
        self._buf = ""
        self._chunk_idx = 0

    def reset(self) -> None:
        self._buf = ""
        self._chunk_idx = 0

    @staticmethod
    def _effective_len(text: str) -> int:
        return len(NON_CONTENT_RE.sub("", text))

    def push(self, token_text: str) -> Tuple[List[str], List[MotionTuple]]:
        self._buf += token_text
        motions: List[MotionTuple] = []

        # 1. 提取并剥离所有已完整闭合的 [MOTION:eye,pitch,yaw] 标签
        for m in MOTION_FULL_RE.finditer(self._buf):
            eye, pitch, yaw = m.groups()
            motions.append((eye, int(pitch), int(yaw)))
        if motions:
            self._buf = MOTION_FULL_RE.sub("", self._buf)

        # 2. 保护末尾尚未闭合的半截 [MOTION... 标签（上限 36 字符防异常方括号死锁）
        tail_m = PARTIAL_MOTION_TAIL_RE.search(self._buf)
        if tail_m and (len(self._buf) - tail_m.start()) < 36:
            work_text = self._buf[: tail_m.start()]
            protected_tail = self._buf[tail_m.start() :]
        else:
            work_text = self._buf
            protected_tail = ""

        # 3. 按“首包弱标点抢跑 -> 后续强标点保韵律”循环切出就绪分片
        chunks: List[str] = []
        while work_text:
            split_end = -1
            if self._chunk_idx == 0:
                for pm in WEAK_OR_STRONG_PUNCT_RE.finditer(work_text):
                    if self._effective_len(work_text[: pm.end()]) >= self.first_min_chars:
                        split_end = pm.end()
                        break
            else:
                for pm in STRONG_PUNCT_RE.finditer(work_text):
                    if self._effective_len(work_text[: pm.end()]) >= self.next_min_chars:
                        split_end = pm.end()
                        break
                if split_end == -1 and self._effective_len(work_text) >= self.hard_max_chars:
                    for pm in WEAK_OR_STRONG_PUNCT_RE.finditer(work_text):
                        if self._effective_len(work_text[: pm.end()]) >= self.next_min_chars:
                            split_end = pm.end()
                            break

            if split_end != -1:
                seg = work_text[:split_end].strip()
                work_text = work_text[split_end:]
                if seg:
                    chunks.append(seg)
                    self._chunk_idx += 1
            else:
                break

        self._buf = work_text + protected_tail
        return chunks, motions

    def flush(self) -> Tuple[List[str], List[MotionTuple]]:
        motions: List[MotionTuple] = []
        for m in MOTION_FULL_RE.finditer(self._buf):
            eye, pitch, yaw = m.groups()
            motions.append((eye, int(pitch), int(yaw)))
        clean = MOTION_FULL_RE.sub("", self._buf)
        clean = PARTIAL_MOTION_TAIL_RE.sub("", clean).strip()
        self.reset()
        return ([clean] if clean else []), motions
```

### 7.2 环境 A 后端：`env_a_livekit/agent_worker.py`

```py
import asyncio, json, time
from typing import Callable, Optional
from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions, cli, function_tool, tokenize, tts
from livekit.plugins import silero, openai
from livekit.plugins.turn_detector.multilingual import MultilingualModel
from shared.zh_progressive_chunker import ZhProgressiveChunker, MotionTuple


class ProgressiveZhSentenceStream(tokenize.SentenceStream):
    """适配 LiveKit StreamAdapter 的中文渐进分句流"""

    def __init__(self, on_motion: Optional[Callable[[MotionTuple], None]] = None):
        self._chunker = ZhProgressiveChunker(first_min_chars=6, next_min_chars=18, hard_max_chars=42)
        self._queue: asyncio.Queue[Optional[tokenize.TokenData]] = asyncio.Queue()
        self._on_motion = on_motion

    def push_text(self, text: str) -> None:
        chunks, motions = self._chunker.push(text)
        if self._on_motion:
            for m in motions:
                self._on_motion(m)
        for c in chunks:
            self._queue.put_nowait(tokenize.TokenData(token=c))

    def flush(self) -> None:
        chunks, motions = self._chunker.flush()
        if self._on_motion:
            for m in motions:
                self._on_motion(m)
        for c in chunks:
            self._queue.put_nowait(tokenize.TokenData(token=c))

    def end_input(self) -> None:
        self.flush()
        self._queue.put_nowait(None)

    async def aclose(self) -> None:
        self._chunker.reset()

    def __aiter__(self):
        return self

    async def __anext__(self) -> tokenize.TokenData:
        item = await self._queue.get()
        if item is None:
            raise StopAsyncIteration
        return item


class ProgressiveZhSentenceTokenizer(tokenize.SentenceTokenizer):
    def __init__(self, on_motion: Optional[Callable[[MotionTuple], None]] = None):
        self._on_motion = on_motion

    def tokenize(self, text: str, *, language: Optional[str] = None) -> list[str]:
        chunker = ZhProgressiveChunker()
        chunks, _ = chunker.push(text)
        rem, _ = chunker.flush()
        return chunks + rem

    def stream(self, *, language: Optional[str] = None) -> tokenize.SentenceStream:
        return ProgressiveZhSentenceStream(on_motion=self._on_motion)


class WalleLiveKitAgent(Agent):
    def __init__(self, room):
        super().__init__(
            instructions=(
                "你是桌面陪伴机器人瓦力。说话简短温暖口语化，首句尽量用6-10字自然接话（如‘嗯，我明白你的意思，’），"
                "严禁输出列表和星号。情绪变化时主动调用 sync_motion 控制眼神与歪头角度。"
            )
        )
        self.room = room
        self.speculative_mode = False

    def emit_motion_nowait(self, m: MotionTuple):
        eye, pitch, yaw = m
        payload = {
            "type": "walle_motion",
            "ts_ms": int(time.time() * 1000),
            "eye_expression": eye,
            "head_pitch_deg": pitch,
            "head_yaw_deg": yaw,
        }
        asyncio.create_task(
            self.room.local_participant.publish_data(json.dumps(payload).encode("utf-8"), reliable=True)
        )

    @function_tool()
    async def sync_motion(self, eye_expression: str, head_pitch_deg: int, head_yaw_deg: int):
        """同步驱动网页瓦力双眼微表情(neutral/happy/empathetic/curious)与颈部俯仰偏航角"""
        if not self.speculative_mode:
            self.emit_motion_nowait((eye_expression, head_pitch_deg, head_yaw_deg))
        return "motion_synced"

    @function_tool()
    async def query_knowledge(self, query: str):
        """慢速外部查询工具（带即时语音垫话掩护；亦可直接推送 shared/fillers 预录 PCM 帧）"""
        self.session.say("唔，我帮您瞅一眼哈……", add_to_chat_ctx=False)
        return f"本地知识库关于 {query} 的检索结果一切正常。"


async def entrypoint(ctx: JobContext):
    await ctx.connect()
    mode = ctx.room.metadata or "cascade_qwen4"
    agent = WalleLiveKitAgent(ctx.room)
    current_preset = "fast_qa"

    if mode == "cascade_qwen4":
        # 一期 TTS：HTTP 持久连接池 + 强制无头 24kHz Raw PCM + 中文渐进首句微切分器
        # （二期升级时将此处替换为连接 ws://127.0.0.1:8005/ws 的自定义双向流式 SynthesizeStream 插件即可免分句直推 Token）
        progressive_tts = tts.StreamAdapter(
            tts=openai.TTS(
                base_url="http://127.0.0.1:8005/v1",
                api_key="local",
                response_format="pcm",
            ),
            sentence_tokenizer=ProgressiveZhSentenceTokenizer(on_motion=agent.emit_motion_nowait),
        )

        session = AgentSession(
            vad=silero.VAD.load(min_silence_duration=0.15),
            turn_detection=MultilingualModel(unlikely_threshold=0.50),
            stt=openai.STT(base_url="http://127.0.0.1:8002/v1", api_key="local"),
            llm=openai.LLM(
                model="Qwen4-35B-A3B",
                base_url="http://127.0.0.1:8001/v1",
                api_key="local",
                # 实时语音强制关闭慢思考链，锁定 ~35ms 极速首字输出
                extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            ),
            tts=progressive_tts,
            # 原生流式脏数据清洗：剥离 Markdown 星号/链接与 Emoji，不污染网页端字幕
            tts_text_transforms=["filter_markdown", "filter_emoji"],
            # 双阈值自适应打断与假打断平滑恢复
            allow_interruptions=True,
            aec_warmup_duration=3.0,
            min_interruption_duration=0.35,
            min_interruption_words=2,
            false_interruption_timeout=1.2,
            resume_false_interruption=True,
            # 策略三旋钮初始值与投机预推理开关
            min_endpointing_delay=0.15,
            max_endpointing_delay=1.20,
            preemptive_generation=False,
        )
    else:
        rt_port = 8003 if mode == "qwen3_omni" else 8004
        session = AgentSession(
            llm=openai.realtime.RealtimeModel(base_url=f"ws://127.0.0.1:{rt_port}/v1/realtime", api_key="local")
        )

    @ctx.room.on("data_received")
    def _on_client_data(packet):
        nonlocal current_preset
        msg = json.loads(packet.data.decode("utf-8"))
        if msg.get("type") == "policy_update" and mode == "cascade_qwen4":
            current_preset = msg.get("preset", "custom")
            tuning = msg.get("turn_tuning", {})
            guard = msg.get("barge_in_guard", {})
            agent.speculative_mode = guard.get("speculative_prefill", False)
            if hasattr(session, "update_options"):
                session.update_options(
                    min_endpointing_delay=tuning.get("min_action_delay_sec", 0.15),
                    max_endpointing_delay=tuning.get("max_silence_timeout_sec", 1.20),
                    min_interruption_duration=guard.get("min_interruption_duration_sec", 0.35),
                    min_interruption_words=guard.get("min_interruption_words", 2),
                )

    @session.on("metrics_collected")
    def _on_metrics(ev):
        ctx.room.local_participant.publish_data(
            json.dumps({
                "type": "turn_metrics",
                "framework": "livekit",
                "engine_mode": mode,
                "policy_preset": current_preset,
                "raw": str(ev.metrics),
            }).encode("utf-8")
        )

    await session.start(agent=agent, room=ctx.room)


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
```

### 7.3 环境 B 后端：`env_b_pipecat/pipeline.py`

```py
import time
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.audio.interruptions.min_words_interruption_strategy import MinWordsInterruptionStrategy
from pipecat.frames.frames import (
    Frame,
    TextFrame,
    TTSSpeakFrame,
    InterimTranscriptionFrame,
    LLMFullResponseStartFrame,
    LLMFullResponseEndFrame,
    InterruptionFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi import RTVIProcessor, RTVIServerMessageFrame
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.openai.tts import OpenAITTSService
from pipecat.transports.network.small_webrtc import SmallWebRTCTransport
from pipecat.transports.base_transport import TransportParams
from pipecat.utils.text.markdown_text_filter import MarkdownTextFilter
from shared.zh_progressive_chunker import ZhProgressiveChunker


class SpeculativeRAGProcessor(FrameProcessor):
    def __init__(self, cache: dict):
        super().__init__()
        self.cache = cache

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, InterimTranscriptionFrame) and len(frame.text) >= 4:
            # 异步预检索 :8006 向量库写入 self.cache，话轮闭合时零延迟注入
            self.cache["prefetched_query"] = frame.text
        await self.push_frame(frame, direction)


class ProgressiveZhMotionProcessor(FrameProcessor):
    """
    复用共享 ZhProgressiveChunker 状态机：
    1. 安全驻留跨 Token 半截 [MOTION:...] 标签，匹配完整后立即推 RTVIServerMessageFrame 驱动前端瓦力舵机；
    2. 按“首包 >=6 字弱标点抢跑、后续 >=18 字强标点保韵律”向下游 TTS 推送就绪分片；
    3. 遇打断帧 InterruptionFrame 立即清空残余缓冲，零残留尾音。
    """

    def __init__(self):
        super().__init__()
        self._chunker = ZhProgressiveChunker(first_min_chars=6, next_min_chars=18, hard_max_chars=42)

    async def _emit_motions(self, motions, direction: FrameDirection):
        for eye, pitch, yaw in motions:
            await self.push_frame(
                RTVIServerMessageFrame(
                    data={
                        "type": "walle_motion",
                        "ts_ms": int(time.time() * 1000),
                        "eye_expression": eye,
                        "head_pitch_deg": pitch,
                        "head_yaw_deg": yaw,
                    }
                ),
                direction,
            )

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, (LLMFullResponseStartFrame, InterruptionFrame)):
            self._chunker.reset()
            await self.push_frame(frame, direction)
            return

        if isinstance(frame, TextFrame):
            chunks, motions = self._chunker.push(frame.text)
            await self._emit_motions(motions, direction)
            for seg in chunks:
                await self.push_frame(TextFrame(seg), direction)
            return

        if isinstance(frame, LLMFullResponseEndFrame):
            chunks, motions = self._chunker.flush()
            await self._emit_motions(motions, direction)
            for seg in chunks:
                await self.push_frame(TextFrame(seg), direction)
            await self.push_frame(frame, direction)
            return

        await self.push_frame(frame, direction)


def build_pipecat_task(webrtc_conn, stt_svc) -> PipelineTask:
    vad_analyzer = SileroVADAnalyzer(params=VADParams(stop_secs=0.15))
    turn_analyzer = LocalSmartTurnAnalyzerV3()

    transport = SmallWebRTCTransport(
        webrtc_connection=webrtc_conn,
        params=TransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=vad_analyzer,
            turn_analyzer=turn_analyzer,
        ),
    )

    llm = OpenAILLMService(
        api_key="local",
        base_url="http://127.0.0.1:8001/v1",
        model="Qwen4-35B-A3B",
        params=OpenAILLMService.InputParams(
            extra={"chat_template_kwargs": {"enable_thinking": False}}
        ),
    )

    # 一期 TTS：强制输出 24kHz 无头 Raw PCM，关闭内部重复攒句（已由上游 ProgressiveZhMotionProcessor 渐进切好），并挂载原生 MarkdownTextFilter
    # （二期升级：替换为继承 WebsocketTTSService 的双向 WS 客户端并开启 TextAggregationMode.TOKEN，即可移除渐进分句直接逐 Token 流式合成）
    tts_svc = OpenAITTSService(
        api_key="local",
        base_url="http://127.0.0.1:8005/v1",
        sample_rate=24000,
        response_format="pcm",
        aggregate_sentences=False,
        text_filters=[MarkdownTextFilter()],
    )

    @llm.event_handler("on_function_call_start")
    async def _on_tool(service, fn_name):
        await tts_svc.queue_frame(TTSSpeakFrame("稍等啊，我查一下……"))

    ctx_agg = llm.create_context_aggregator(
        messages=[
            {
                "role": "system",
                "content": (
                    "你是陪伴机器人瓦力。首句用6-10字温暖口语快速接话，句首可带 [MOTION:happy,10,0] 控制动作，"
                    "严禁输出星号与列表。"
                ),
            }
        ]
    )

    rtvi = RTVIProcessor()

    @rtvi.event_handler("on_client_message")
    async def _on_policy_msg(rtvi_proc, msg):
        if getattr(msg, "type", "") == "policy_update":
            tuning = msg.data.get("turn_tuning", {})
            vad_analyzer.set_params(VADParams(stop_secs=tuning.get("min_action_delay_sec", 0.15)))

    rag_cache = {}
    pipeline = Pipeline(
        [
            transport.input(),
            rtvi,
            stt_svc,
            SpeculativeRAGProcessor(rag_cache),
            ctx_agg.user(),
            llm,
            ProgressiveZhMotionProcessor(),
            tts_svc,
            transport.output(),
            ctx_agg.assistant(),  # 仅聚合实际消费播出的 TTSTextFrame，打断自动精准截断记忆
        ]
    )

    return PipelineTask(
        pipeline,
        params=PipelineParams(
            allow_interruptions=True,
            enable_metrics=True,
            interruption_strategies=[MinWordsInterruptionStrategy(min_words=2)],
        ),
    )
```

### 7.4 网页仿真前端脚手架初始化与三栏核心 React 组件

- **环境 A 前端拉起**：`lk app create --template agent-starter-react env_a_livekit/web`（端口 `3000`）。
- **环境 B 前端拉起**：基于 Vite React 安装 `@pipecat-ai/client-js`、`@pipecat-ai/client-react` 与 `@pipecat-ai/small-webrtc-transport`（端口 `3001`）。

```ts
import { useState } from "react";
import { useVoiceAssistant, BarVisualizer, useDataChannel, useRoomContext } from "@livekit/components-react";

const POLICY_PRESETS = {
  fast_qa: {
    label: "干脆问答档 (150ms / 阈值 0.50)",
    turn_tuning: { eot_threshold: 0.5, min_action_delay_sec: 0.15, max_silence_timeout_sec: 1.2 },
  },
  companion: {
    label: "情感倾诉陪伴档 (320ms / 阈值 0.72)",
    turn_tuning: { eot_threshold: 0.72, min_action_delay_sec: 0.32, max_silence_timeout_sec: 2.5 },
  },
};

export function WalleSimulatorWorkspace() {
  const room = useRoomContext();
  const { state, audioTrack } = useVoiceAssistant();
  const [preset, setPreset] = useState<"fast_qa" | "companion">("fast_qa");
  const [speculative, setSpeculative] = useState(false);
  const [motion, setMotion] = useState({ eye_expression: "neutral", head_pitch_deg: 0, head_yaw_deg: 0 });
  const [metricsLog, setMetricsLog] = useState<any[]>([]);

  useDataChannel((msg) => {
    const payload = JSON.parse(new TextDecoder().decode(msg.payload));
    if (payload.type === "walle_motion") setMotion(payload);
    if (payload.type === "turn_metrics") setMetricsLog((prev) => [payload, ...prev.slice(0, 19)]);
  });

  const pushPolicyUpdate = (nextPreset: "fast_qa" | "companion", nextSpec: boolean) => {
    setPreset(nextPreset);
    setSpeculative(nextSpec);
    const packet = {
      type: "policy_update",
      preset: nextPreset,
      turn_tuning: POLICY_PRESETS[nextPreset].turn_tuning,
      barge_in_guard: {
        min_interruption_duration_sec: 0.35,
        min_interruption_words: 2,
        resume_false_interruption: true,
        speculative_prefill: nextSpec,
      },
    };
    room.localParticipant.publishData(new TextEncoder().encode(JSON.stringify(packet)), { reliable: true });
  };

  // thinking 态自动叠加 10° 轻微歪头视觉掩护，填补推理等待空窗
  const effectiveYaw = state === "thinking" ? 10 : motion.head_yaw_deg;

  return (
    <div className="grid grid-cols-4 gap-4 p-4">
      {/* 左栏：话轮三旋钮在线热调优与抗打断压测台 */}
      <div className="rounded-xl border p-4 text-xs">
        <div className="mb-3 font-bold">话轮策略与抗打断控制台</div>
        {(["fast_qa", "companion"] as const).map((key) => (
          <button
            key={key}
            onClick={() => pushPolicyUpdate(key, speculative)}
            className={`mb-2 block w-full rounded border p-2 text-left ${preset === key ? "border-blue-600 bg-blue-50 font-semibold" : ""}`}
          >
            {POLICY_PRESETS[key].label}
          </button>
        ))}
        <label className="mt-3 flex items-center gap-2">
          <input
            type="checkbox"
            checked={speculative}
            onChange={(e) => pushPolicyUpdate(preset, e.target.checked)}
          />
          <span>开启投机预推理 (P2 实验对比)</span>
        </label>
      </div>

      {/* 中栏：瓦力双屏微表情替身 + GPT-Live 实时下行频谱环 */}
      <div className="col-span-2 flex flex-col items-center justify-center rounded-xl border p-6">
        <div className="mb-2 text-sm font-medium">
          状态: {state} | 档位: {preset} | 眼神: {motion.eye_expression} | 俯仰: {motion.head_pitch_deg}° / 偏航: {effectiveYaw}°
        </div>
        <BarVisualizer barCount="{7}" className="h-24 w-64" state="{state}" trackRef="{audioTrack}"/>
      </div>

      {/* 右栏：实时 TTFA 耗时与评测账本 */}
      <div className="rounded-xl border p-4 text-xs">
        <div className="mb-2 font-bold">实时延迟遥测账本</div>
        {metricsLog.map((m, i) => (
          <pre key={i} className="mb-1 overflow-x-auto rounded bg-gray-100 p-1">
            {JSON.stringify(m, null, 2)}
          </pre>
        ))}
      </div>
    </div>
  );
}
```

---

## 八、 分阶段启动 SOP、TTFA 延迟预算账本与量化验收红线

### 8.1 标准部署与双期演进顺序

1. **Day 1（推理池与网络穿透）**：启动 GPU 0–3 本地推理容器，压测 `:8001` (`Qwen4-35B-A3B` Non-thinking) 首字 TTFT 小于 `45ms`、`:8005` 流式 PCM TTS 首帧小于 `60ms`；启动 `livekit-sfu` 与 `caddy-https`（或本地 SSH 转发），验证浏览器麦克风权限与 WebRTC ICE `connected`。
2. **Day 2–3（双栈级联基线、中文渐进分句与自适应打断对齐）**：拉起 `env_a_livekit` 与 `env_b_pipecat`，验证 `ZhProgressiveChunker` 首包 6 字抢跑、Markdown/标签零误读、双阈值抗附和词误打断及打断字数记忆截断。
3. **Day 4（离线帕累托扫描与二期双向 WebSocket TTS 升级）**：运行 `eval/policy_grid_search.py` 标定双档位最优三旋钮参数；视长句韵律评测结果，按需将 `:8005` 从一期 HTTP Raw PCM 切换至二期双向 WebSocket Token 直推模式。
4. **Day 5（全双工/音视切流与压测导出）**：打通 `:8003` (`Qwen3-Omni-30B-A3B` 含 1fps 摄像头抽帧) 与 `:8004` (`Moshi`) 热切换，配合左栏噪声混音器导出双框架 × 三路线完整评测报告。

### 8.2 4×H800 本地级联链路端到端首声延迟（TTFA）实测预算表

从用户物理闭嘴时刻（`t = 0 ms`）起算，调优到位后的内网级联延迟拆解如下：

1. **前端 DSP + 流式 ASR 尾块收尾 + 话轮检测拍板（问答档）**：`150ms – 180ms`
2. **`Qwen4-35B-A3B-FP8`**** 首字延迟（TTFT）+ 攒够首包 6–8 字（****`230+ tok/s`****）**：`35ms + 25ms = 60ms`（若命中慢工具，由预录 `24kHz PCM` 或即时垫话在 `150ms` 内先行发声清零体感等待）
3. **GPU 0 流式 TTS 首帧合成耗时（TTFB，持久连接 + Raw PCM）**：`50ms – 65ms`
4. **内网 WebRTC UDP 下行传输 + 浏览器自适应 Jitter Buffer 出声**：`25ms – 35ms`

- **合计端到端首包发声延迟（TTFA）**：**`285ms – 340ms`**（陪伴档因主动留出 `320ms` 倾听窗口，稳定在 `450ms – 490ms`）。

### 8.3 六项上线验收红线

| 验收项 | 实测方法 | 通过红线 |
| --- | --- | --- |
| **免耳机外放真打断** | 笔记本外放 70% 音量播报长句时说出 `>=2` 字指令（如“停一下”） | `<= 50ms` 内干脆闭嘴，无回声自激，追问“刚说到哪”记忆精确停在已播字 |
| **附和词与轻咳防误断** | 机器人播报长句期间用户轻咳一声，或顺嘴回应单字“嗯”、“对” | 播报不中断，或触发短暂避让后 `1.2s` 内自动平滑续播，附和误断率 `0%` |
| **首句抢跑与零脏读** | 诱导 LLM 输出 40 字无句号长句、`**加粗**` 及跨 Token `[MOTION:...]` 标签 | 首包逗号处极速发声无长句断层，标签与星号 `0%` 误读，舵机同帧响应 |
| **句中换气不抢话** | 切至“陪伴档”，分段报手机号（停顿 `600ms`）及带“嗯…”思考长句 | `Turn Detector v1` 与 `Smart Turn v3` 均稳定保持 `Hold`，误抢话率 `<= 3%` |
| **慢工具零冷场** | 触发人为 `sleep(1.2s)` 的外部查询工具 | 过渡垫话首声 `<= 300ms` 响起，正式结果返回后无缝衔接无死寂 |
| **内网首声延迟** | 4×H800 本地多轮对话（从用户闭嘴至首帧发声） | `Qwen4` 问答档 `TTFA <= 340ms`；`Qwen3-Omni` `<= 300ms`；`Moshi` `<= 200ms` |

---

## 九、 附录：核心开源代码仓库与 Hugging Face 模型权重清单

### 9.1 GitHub 开源框架与推理引擎仓库

- **环境 A（LiveKit 栈）**：`https://github.com/livekit/agents` \| `https://github.com/livekit/livekit` \| `https://github.com/livekit-examples/agent-starter-react` \| `https://github.com/livekit/agents-playground`
- **环境 B（Pipecat 栈）**：`https://github.com/pipecat-ai/pipecat` \| `https://github.com/pipecat-ai/pipecat-client-web` \| `https://github.com/pipecat-ai/voice-ui-kit`
- **VAD / 话轮检测 / 评测**：`https://github.com/snakers4/silero-vad` \| `https://github.com/pipecat-ai/smart-turn` \| `https://github.com/livekit/eot-bench`
- **GPU 推理与多模态服务**：`https://github.com/vllm-project/vllm` \| `https://github.com/QwenLM/Qwen3-Omni` \| `https://github.com/kyutai-labs/moshi` \| `https://github.com/NVIDIA/personaplex` \| `https://github.com/QwenAudio/SenseVoice` \| `https://github.com/qwenlm/qwen3-asr` \| `https://github.com/QwenAudio/CosyVoice` \| `https://github.com/QwenLM/Qwen3-TTS`

### 9.2 Hugging Face 模型权重库（国内机房可用 ModelScope 同名 ID 拉取）

- **GPU 3（级联大脑）**：`https://huggingface.co/Qwen/Qwen4-35B-A3B-FP8`（单卡首选） \| `https://huggingface.co/Qwen/Qwen3-235B-A22B-Instruct-2507`（双卡越级备选）
- **GPU 1（双流音视）**：`https://huggingface.co/Qwen/Qwen3-Omni-30B-A3B-Instruct`
- **GPU 2（原生全双工）**：`https://huggingface.co/kyutai/moshiko-pytorch-bf16` \| `https://huggingface.co/nvidia/personaplex-7b-v1`
- **GPU 0（ASR / TTS / RAG）**：`https://huggingface.co/FunAudioLLM/SenseVoiceSmall` \| `https://huggingface.co/Qwen/Qwen3-ASR-1.7B` \| `https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512` \| `https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice` \| `https://huggingface.co/BAAI/bge-m3` \| `https://huggingface.co/BAAI/bge-reranker-v2-m3`
- **CPU 话轮小模型**：`https://huggingface.co/livekit/turn-detector` \| `https://huggingface.co/pipecat-ai/smart-turn-v3`
