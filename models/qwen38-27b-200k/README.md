# qwen38-27b-200k

单卡 RTX 4090（24G）跑满 Qwen3.8-27B 200K 上下文——三天从 78K 拉到 200K 的完整部署方案。

基于 [syv-ai/qwen38-27b-rtx3090](https://github.com/syv-ai/qwen38-27b-rtx3090) 二次开发。

## 亮点

- **200K 上下文**（KVarN 4/2-bit KV + DFlash2 投机解码组合，原作者没做过的配置）
- **实测数据**：空载 327 c/s / 真实对话 139 c/s / 76K 捞针 28s / 272 条消息会话首 token 2.7s
- **prefix cache**：turn-2 从 16s → 0.6s（27 倍）
- **生产级守护链**：三层 supervisor 自动拉活（开机后一条命令手动拉起）

## 快速开始

```bash
# 租一张 4090（AutoDL 或任意平台），然后：
CTX=huge SPEC=dflash2 DFLASH_MAX_LEN=200000 \
KV_MEM=4500000000 PREFIX_CACHE=1 \
bash scripts/start_qwen.sh
```

完整参数说明见 [docs/deployment-notes.md](docs/deployment-notes.md)。

## 复现步骤（从零到 200K）

```bash
# 1) 环境：一张 RTX 4090 24G，CUDA 12.x，conda env vllm27（Python 3.12）
conda create -n vllm27 python=3.12 -y && conda activate vllm27

# 2) vLLM 0.27.1 + 补丁（补丁是这个方案的核心，不打补丁跑不到 200K）
pip install vllm==0.27.1
bash patches/install.sh          # 逐个 apply，见 patches/README.md
python3 patches/_check_applied.py   # 自检，必须全绿

# 3) 模型：Qwen3.8-27B W4A16-AutoRound，按 scripts/start_qwen.sh 里的 QWEN_DIR 放好
#    注意 requantize 修复（见 deployment-notes「三级跳」）

# 4) 起服务
CTX=huge SPEC=dflash2 DFLASH_MAX_LEN=200000 \
KV_MEM=4500000000 PREFIX_CACHE=1 \
bash scripts/start_qwen.sh

# 5) 验证（用 curl，不要用 pgrep）
curl -s localhost:8000/v1/models
curl -s localhost:8000/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"qwen","messages":[{"role":"user","content":"你好"}],"max_tokens":64}'
```

## 参数命门

| 参数 | 值 | 为什么 |
|---|---|---|
| `CTX` | `huge` | 启用 200K 池配置（对应 245760 池容量） |
| `SPEC` | `dflash2` | 投机解码，接受率 65%，没有它长文生成慢一倍 |
| `DFLASH_MAX_LEN` | `200000` | 草稿链最长长度，和上下文对齐 |
| `KV_MEM` | `4500000000` | KV 池**硬 pin**，降 GPU_UTIL 它也不会降——OOM 时先看这个 |
| `PREFIX_CACHE` | `1` | turn-2 16s→0.6s 的来源，但前提是前缀稳定 |
| chunk size | `2048` | 4096 会让激活峰值翻倍过不了 KV 校验；2048 是 4090 甜点 |

对比另一条路线（Qwen4-35B-A3B / llama.cpp）的命门是 `-ot per_layer_token_embd=CPU`（把 n-gram 表挪出显存）——两个模型踩的是不同一类的坑，别混用参数。

## 目录结构

```
scripts/
  start_qwen.sh       # 一键启动（生产参数内含）
  vllm_supervisor.sh  # vLLM 守护（挂掉自动拉活）
  keeper_supervisor.sh# 守护链根（拉活整条链）
  socat_keeper.sh     # 6006 端口转发守护
  qwenctl.py          # 远程管理（start/stop/status/test；本地 .env 读连接配置，.env 不进 git）
patches/              # vLLM 0.27.1 全套补丁（从生产机原样同步）
  ├─ kvarn-*.patch        # KVarN 4/2-bit KV cache 移植
  ├─ dflash2-*.patch      # DFlash2 投机解码
  ├─ install.sh           # 一键安装到 venv
  └─ _check_applied.py    # 补丁应用状态自检
docs/
  deployment-notes.md # 完整部署笔记（三天踩坑全记录）
```

新机部署顺序：`patches/install.sh`（补丁）→ `scripts/start_qwen.sh`（起服务）→ 需要守护链时再跑 `qwenctl.py start`。

从 Mac 管新机一条命令（scp qwenctl.py 过去+目录校验）：`python3 scripts/qwenctl.py install`（0902 新增，自启钩子已废弃，install 只做部署）

## 已知问题（踩坑速查）

| 症状 | 原因 | 解法 |
|------|------|------|
| pgrep 有进程但 API 不通 | 引擎僵死 | 用 curl 判活不用 pgrep |
| 双 conda env 行为不一致 | nohup 解析到错误 vllm | exec 改绝对路径 |
| 满配 245K 长 prefill OOM | 245760 是池容量不是单发长度 | 单发控制在 62K 内 |
| 4096 chunk 起不来 | 激活峰值翻倍过不了 KV 校验 | 2048 是 4090 甜点 |
| 100K+ 断崖式变慢 | 注意力显存访问模式崩坏 | 滑窗控制在 100K 内 |
| localhost 请求 502 | 系统代理劫持 | 空 opener 直连 |

已知边界（还没解决的）：

- **单发上限约 62K**：池有 200K，但一次灌超过 62K 会 OOM（KV_MEM 硬 pin）
- **100K～131K 之间有性能悬崖**：全量重算从 2 秒掉到 74–130 秒，会话历史建议控在 100K 内
- **消息条数 200 以上未压测**：prefix cache 能兜住，但首次冷启动成本会明显上升
- **仅验证 4090 24G**：其他 24G 卡（3090/4090D）未实测，chunk 甜点可能要重调

## License

MIT

## 运行环境说明

脚本按 AutoDL 风格路径书写（`/root/autodl-tmp`、`/root/miniconda3`、conda env `vllm27`）。其他平台部署时按你的实际路径替换 `scripts/` 内的：
- `QWEN_DIR`（模型仓库目录，默认 `/root/autodl-tmp/qwen38-27b-rtx3090`）
- conda 激活行
- 日志路径
  
## 关于 Engine7 · 栖

这套部署用于我们的 AI 助理引擎 Engine7。它把长期记忆、任务执行和多渠道沟通放在一起，让模型成为记得你、能办事、长期在线的 AI 伙伴。

- **[了解 Engine7：完整产品介绍 →](https://www.twinsun.top/intro/)**
- **[下载安装：开始使用你的 AI 伙伴 →](https://www.twinsun.top/download/)**

也可以通过 npm 自托管（Node.js 22+）：

```bash
npm install -g engine7@latest
engine7 init
engine7 start
```

---

We built Engine7 — a self-hosted AI engine. https://engine7.ai
