[中文](README_zh-CN.md) | **English**

# Local LLM Deployment Recipes — Qwen on Consumer GPUs

Battle-tested, **real-hardware** deployment guides for running Qwen open-source models on single consumer GPUs. Every number in this README was measured on the actual machine (llama-server `timings` + per-second `nvidia-smi` sampling) — raw JSON and full logs are included in each model's `bench/` directory. No benchmark theater.

**TL;DR**

| Model | GPU | Stack | Headline numbers |
|---|---|---|---|
| [Qwen4-35B-A3B](models/qwen4-35b-a3b/) | RTX 5090 32G | llama.cpp + GGUF (UD-Q4_K_M) | 35B-A3B at **197–202 tok/s**, **250K context** in 29.3G VRAM, loads in 10 s |
| [Qwen3.8-27B-200K](models/qwen38-27b-200k/) | RTX 4090 24G | vLLM 0.27.1 + patches | **200K context** on 24 G (KVarN 4/2-bit KV + DFlash2 speculative decoding) |

---

## Qwen4-35B-A3B · RTX 5090 32G · llama.cpp

**The model.** MoE, 40 layers (Gated DeltaNet linear attention + Qwen Sparse Attention), 256 experts (8 routed + 1 shared), **35B total / ~3B active per token**, native 1M context. Apache-2.0, released 2026-12-04.

**Measured on RTX 5090 32G** (driver 595.71.05, CUDA 12.8, llama.cpp 1.1.1-dev, UD-Q4_K_M):

| Scenario | Context | Prompt t/s | Decode t/s |
|---|---|---|---|
| Technical explanation (MTP off) | 8K | 146 | **200.7** |
| Copywriting (MTP off) | 8K | 713 (13 cached) | **202.0** |
| Long-doc summarization (MTP off) | 8K | 3,951 | **196.7** |
| Same three, MTP speculative decoding on | 8K | — | **188–239 (+17~19% on tech/long; −7% on short casual)** |
| Cold-fill 252,027 tokens | 250K | **7,514** | — |
| Generation at 250K context | 250K | — | **150.3** |

**VRAM peak:** 22,894 MiB @ 8K · 23,750 MiB with MTP · **29,950 MiB @ 250K** (≈2.6 G headroom — 250K is the practical ceiling on 32 G).

### The one line that makes it fit

The 35.2 G download is NOT the VRAM cost. The 20B n-gram embedding table (`engram`) gets pushed to CPU memory, leaving only the 23.7 G weights on the GPU:

```
-ot per_layer_token_embd=CPU
```

Plus `--load-mode mmap --lazy-mode on` → the 23.7 G loads in **10 seconds**. MTP needs no extra draft model: `--spec-type draft-mtp --spec-draft-n-max 2`.

### Quantization picker (verified + unsloth guidance)

| VRAM | Quant | Notes |
|---|---|---|
| 16 G (5080) | UD-Q3_K_XL | or partial offload |
| 24 G (4090) | UD-IQ4_XS | fits with tighter context |
| **32 G (5090)** | **UD-Q4_K_M / UD-Q4_K_XL** | 22.4 G measured — the sweet spot |
| 48 G+ | Q5 / Q6 | headroom for longer context |
| 96 G (PRO 6000) | Q8_0 + 1M context | ~20 G KV at 1M — measured-plan pending |

Full notes, three unedited Chinese generation samples, seven pitfalls (SSH password symbols, silent download shard death, nvcc PATH on Blackwell, 400-over-context …) and a parametrized start script: [`models/qwen4-35b-a3b/`](models/qwen4-35b-a3b/)

---

## Qwen3.8-27B · RTX 4090 24G · vLLM

**200K context on a 24 G card.** vLLM 0.27.1 with patches: KVarN 4/2-bit KV cache, DFlash2 speculative decoding, a three-layer watchdog chain and `qwenctl.py` for remote control. One-command start script with every parameter baked in — the pitfalls are commented right next to the flags they fixed. Full guide: [`models/qwen38-27b-200k/`](models/qwen38-27b-200k/)

---

## Lessons that hold across models

- **VRAM budget is zero-sum.** Context length, KV cache, decode speed, batch size — every gain trades against another.
- **Bake all parameters into a start script.** Comment each pitfall next to the flag that fixed it. Never type commands by hand.
- **Health-check with `curl`, never `pgrep`.** "Process alive but engine dead" is the normal state of things.
- **Real production numbers only.** Pitfall tables written as Symptom / Cause / Fix. If the load time was flattered by a warm page cache, say so.

## Sample output (Qwen4-35B-A3B, unedited)

> 周末折腾了两天，终于把 35B 的模型跑在了自己电脑上。显卡风扇转得像要起飞，室友问我是不是在煮什么。花了小一万配的设备，就为了让它能开口说话，想想也是有点离谱。但看到它本地跑通那一刻，确实挺踏实的——数据不出门，想怎么折腾就怎么折腾。偶尔深夜和它聊几句，它比我对象有耐心，大概这就是单身的好处吧。

*(A copywriting-style sample: "Spent the weekend getting a 35B model running on my own computer. The GPU fan sounded like liftoff… but the moment it ran locally, it felt grounding — my data never leaves the house. Sometimes I chat with it late at night; it's more patient than my partner.")*

## Repo layout

```
models/
  <model-name>/
    README.md     # conclusions, quick start, measured data, pitfalls
    scripts/      # one-command start scripts (env-var parameterized)
    docs/         # full deployment notes / measurement reports
    patches/      # for stacks that need them (vLLM route)
    bench/        # benchmark scripts + raw results
```

## License

MIT

---

**We built Engine7** — a self-hosted AI engine that lives on your own computer, runs Qwen models like these locally, and keeps your data at home.

→ **https://engine7.ai**
