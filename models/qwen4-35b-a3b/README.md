# Qwen4-35B-A3B · 单卡 RTX 5090 32G

35B 总参 / 3B 激活的 MoE，用 llama.cpp + GGUF 在 32G 消费级卡上跑通。

- **峰值显存 22,894 MiB**（8K 上下文，Q4_K_M）
- **生成 197–202 tokens/s**；开 MTP 投机解码再快 17–19%
- **250K 上下文可用**（峰值 29,950 MiB，冷灌 252K tokens 只要 33.5 秒）
- 原生 1M 上下文需要约 20G KV，32G 卡到不了，得上 48G/96G

完整实测报告（三段中文样例原文 + 全部数据表）：[docs/实测-5090-32g.md](docs/实测-5090-32g.md)

## 快速开始

```bash
# 1) 编译 llama.cpp（Blackwell = sm_120，架构号不能漏）
export PATH=/usr/local/cuda/bin:$PATH CUDACXX=/usr/local/cuda/bin/nvcc
git clone --depth 1 https://github.com/ggml-org/llama.cpp && cd llama.cpp
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120 -DLLAMA_CURL=OFF
cmake --build build -j

# 2) 下模型（unsloth 的 UD-Q4_K_M，两片共 35.2G）
#    Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf
#    Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf
# 3) 起服务
bash scripts/start_qwen4.sh                        # 8K 基线
CTX=8192  MTP=1 bash scripts/start_qwen4.sh        # 开 MTP
CTX=262144        bash scripts/start_qwen4.sh      # 250K 上下文
```

参数全走环境变量，换卡只改这几处：

| 变量 | 默认 | 说明 |
|---|---|---|
| `CTX` | 8192 | 上下文；250K 写 262144，1M 写 1048576（96G 卡才考虑） |
| `NGL` | 99 | 上卡层数 |
| `KV` | f16 | KV 精度：f16 / q8_0 / q4_0 |
| `MTP` | 0 | 1 = 开 MTP 投机解码 |
| `MODEL` | Q4_K_M 第一片 | 换量化改这里 |
| `OT` | `per_layer_token_embd=CPU` | **命门，别删** |

换 96G（PRO 6000 等）时：

```bash
CTX=1048576 KV=q8_0 MODEL=/path/Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf \
  bash scripts/start_qwen4.sh
```

## 命门参数

```
--load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU
```

Qwen4 除了 23.7G 主干权重，还带一张 **20B n-gram engram 表（11.5G）**。`-ot per_layer_token_embd=CPU` 把它摁在内存/页缓存里，显存只留 23.7G 权重——**不加这条，32G 卡直接装不下**（这不是"下载体积当显存"的误解，是模型架构里真实存在的额外表）。

## 实测数据

| 场景 | prefill | decode | 显存峰值 |
|---|---|---|---|
| 8K 基线 · 技术解释 | 146 t/s | **200.7 t/s** | 22,894 MiB |
| 8K 基线 · 长文 638 tokens | **3,951 t/s** | 196.7 t/s | 同上 |
| 8K + MTP · 技术解释 | — | **238.6 t/s（+19%）** | 23,750 MiB |
| 8K + MTP · 小红书短文案 | — | 188.3 t/s（−7%） | 同上 |
| 250K · 灌 252,027 tokens | **7,514 t/s** | 150.3 t/s | 29,950 MiB |

MTP 取舍：长输出、逻辑类赚；口语短答接受率只有 31.8%，反而不如关。

## 量化取舍

| 显存 | 推荐量化 |
|---|---|
| 16G（5080） | UD-Q3_K_XL |
| 24G（4090） | UD-IQ4_XS |
| **32G（5090）** | **UD-Q4_K_XL / Q4_K_M** |
| 48G+ | Q5 / Q6 |
| 96G | Q8_0 + 1M 上下文 |

Q5_K_M / Q6_K 权重 26–31G，加 KV 和计算缓冲在 32G 上容易 OOM。

## 踩坑

| 症状 | 原因 | 解法 |
|---|---|---|
| AutoDL SSH 密码怎么试都不对 | 密码首尾带符号，转发时首冒号 / 尾逗号被吃掉 | 按控制台原样连符号复制 |
| hf-mirror 速度从 9MB/s 掉到 0.6MB/s | 分片 curl 静默死亡，进程还在但不写盘 | `ls -l` 两次对比分片大小，别只看进程数 |
| 16 线程下 modelscope 全部 404 | 并发过高被拒（单线程是 206） | 12 线程 + 1.2s 错峰 + 退避重试 |
| cmake 报 `CMAKE_CUDA_COMPILER-NOTFOUND` | nvcc 不在 PATH | export PATH + `-DCMAKE_CUDA_ARCHITECTURES=120` |
| 加载 23.7G 只用 10 秒 | mmap + 页缓存（文件刚下完还在内存） | 报加载时间要标缓存状态 |
| 250K 请求 400 | 输入 token 超 `-c` | 先 `/tokenize` 量真实 token 数 |

## 压测

```bash
python3 bench/bench.py base   # 8K 基线三组中文 prompt
python3 bench/bench.py mtp    # 同一文件开 MTP 再跑三组
```

脚本自动每秒采 `nvidia-smi` 显存、把 `timings` 和生成全文写进 `result_*.json`。

## 参考

- 模型：[unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF)
- 推理栈：[llama.cpp](https://github.com/ggml-org/llama.cpp)

---

We built Engine7 — a self-hosted AI engine. https://engine7.ai
