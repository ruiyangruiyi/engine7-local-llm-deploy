#!/bin/bash
# Qwen4-35B-A3B llama.cpp 启动脚本（参数全走环境变量，换卡只改 CTX/量化）
# 用法：CTX=8192 MTP=1 bash start_qwen4.sh
set -e
BIN=${BIN:-/root/llama.cpp/build/bin/llama-server}
D=${D:-/root/autodl-tmp/gguf}
MODEL=${MODEL:-$D/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf}
CTX=${CTX:-8192}          # 上下文；250K 写 262144，1M 写 1048576（96G 卡才考虑）
NGL=${NGL:-99}            # 上卡层数
KV=${KV:-f16}             # KV 精度: f16 / q8_0 / q4_0
MTP=${MTP:-0}             # 1=开 MTP 投机解码
PORT=${PORT:-8080}
OT=${OT:-per_layer_token_embd=CPU}   # engram 落 CPU，命门，别删
REASONING=${REASONING:-off}
LOG=${LOG:-/root/autodl-tmp/bench/server.log}
mkdir -p "$(dirname "$LOG")"

ARGS=(-m "$MODEL" --host 127.0.0.1 --port "$PORT" -c "$CTX" -ngl "$NGL" \
      --load-mode mmap --lazy-mode on -ot "$OT" \
      --cache-type-k "$KV" --cache-type-v "$KV" --reasoning "$REASONING")
[ "$MTP" = "1" ] && ARGS+=(--spec-type draft-mtp --spec-draft-n-max 2)

echo "[start] CTX=$CTX NGL=$NGL KV=$KV MTP=$MTP MODEL=$(basename "$MODEL")" | tee -a "$LOG"
exec "$BIN" "${ARGS[@]}" >> "$LOG" 2>&1
