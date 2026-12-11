"""Qwen4-35B-A3B 双组对照压测：MTP 关 / 开，同一份 GGUF。

用法:
    python3 bench.py base     # 只跑基线
    python3 bench.py mtp      # 只跑 MTP
    python3 bench.py all      # 两组都跑

产物（默认 ./out/）:
    result_base.json / result_mtp.json   每次请求的 timings + 生成全文
    vram_base.csv / vram_mtp.csv         每秒显存采样
    server_base.log / server_mtp.log     server 原始日志
"""
import json, os, subprocess, threading, time, urllib.request, sys
from pathlib import Path

BIN = os.environ.get('BIN', '/root/llama.cpp/build/bin/llama-server')
D = os.environ.get('D', '/root/autodl-tmp/gguf')
F1 = os.environ.get('F1', f'{D}/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf')
OUT = Path(os.environ.get('OUT', './out'))
OUT.mkdir(parents=True, exist_ok=True)
LOG = open(OUT / 'bench.log', 'a', buffering=1)


def log(m):
    print(m, flush=True)
    LOG.write(f'{time.strftime("%H:%M:%S")} {m}\n')


PROMPTS = [
    ('tech', '用三句话说清楚 为什么 MoE 大模型的推理速度主要取决于激活参数 而不是总参数量 说得具体点 别讲套话'),
    ('xhs', '帮我写一段 120 字左右的小红书文案 主题是把 35B 的大模型装进自己的电脑 语气真诚 带一点自嘲 不要用浮夸的词'),
    ('long', '下面是一段产品说明 请用 200 字总结它的核心卖点 并指出一条潜在缺点\n\n' +
             ('这是一台面向开发者的本地推理工作站 支持 32G 显存的消费级显卡 能够运行 35B 规模的混合专家模型 '
              '通过把 20B 的 n-gram 嵌入表放到固态硬盘 它把显存占用压低了约三成 同时保留 100 万 token 的上下文能力 ') * 8),
]


def vram_sampler(stop, path):
    with open(path, 'w') as f:
        while not stop.is_set():
            try:
                o = subprocess.run(['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
                                   capture_output=True, text=True).stdout.strip()
                f.write(o + '\n'); f.flush()
            except Exception:
                pass
            time.sleep(1)


def start_server(tag, extra):
    subprocess.run(['pkill', '-f', 'llama-server'], capture_output=True)
    time.sleep(4)
    stop = threading.Event()
    threading.Thread(target=vram_sampler, args=(stop, OUT / f'vram_{tag}.csv'), daemon=True).start()
    cmd = [BIN, '-m', F1, '--host', '127.0.0.1', '--port', '8080', '-c', '8192', '-ngl', '99',
           '--load-mode', 'mmap', '--lazy-mode', 'on', '-ot', 'per_layer_token_embd=CPU'] + extra
    p = subprocess.Popen(cmd, stdout=open(OUT / f'server_{tag}.log', 'w'), stderr=subprocess.STDOUT)
    t0, ok = time.time(), False
    while time.time() - t0 < 900:
        try:
            if 'ok' in urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3).read().decode():
                ok = True
                break
        except Exception:
            pass
        time.sleep(5)
    log(f'server {tag} ready={ok} in {time.time()-t0:.0f}s')
    return p, stop


def ask(prompt, n=300):
    body = {'messages': [{'role': 'user', 'content': prompt}], 'max_tokens': n,
            'temperature': 0.7, 'top_p': 0.8, 'top_k': 20, 'stream': False}
    req = urllib.request.Request('http://127.0.0.1:8080/v1/chat/completions',
                                 data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    t0 = time.time()
    r = json.loads(urllib.request.urlopen(req, timeout=1800).read().decode())
    r['_wall'] = time.time() - t0
    return r


def bench(tag, extra, n=300):
    p, stop = start_server(tag, extra)
    res = {'tag': tag, 'extra': extra}
    for name, pr in PROMPTS:
        try:
            r = ask(pr, n)
            res[name] = {'timings': r.get('timings'), 'usage': r.get('usage'),
                         'text': r['choices'][0]['message']['content'], 'wall': r['_wall']}
            log(f'{tag}/{name} t={r.get("timings")}')
        except Exception as e:
            res[name] = {'error': str(e)[:300]}
            log(f'{tag}/{name} FAIL {e}')
    stop.set()
    subprocess.run(['pkill', '-f', 'llama-server'], capture_output=True)
    time.sleep(3)
    with open(OUT / f'result_{tag}.json', 'w') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if mode in ('base', 'all'):
        bench('base', ['--reasoning', 'off'])
    if mode in ('mtp', 'all'):
        bench('mtp', ['--reasoning', 'off', '--spec-type', 'draft-mtp', '--spec-draft-n-max', '2'])
    log('ALLDONE')
