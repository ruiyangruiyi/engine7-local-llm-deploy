# scripts — 一键启动与守护

| 文件 | 作用 |
|---|---|
| `start_qwen.sh` | 一键启动 vLLM 服务，生产参数全部内置（200K / DFlash2 / KVarN） |
| `vllm_supervisor.sh` | vLLM 守护进程，挂了自动拉活 |
| `keeper_supervisor.sh` | 守护链根，负责把整条链拉起来 |
| `socat_keeper.sh` | 6006 端口转发守护 |
| `qwenctl.py` | 远程管理：start / stop / status / test / install（连接配置读本地 `.env`，`.env` 不进 git） |
