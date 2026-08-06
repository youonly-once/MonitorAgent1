#!/bin/sh
# 容器启动脚本：后台拉起 uvicorn（FastAPI），前台运行 nginx 保持容器存活
set -e

cd /home

# 后台启动 FastAPI 后端
# --factory 调用 app.main:create_app 工厂函数创建实例
# 监听 127.0.0.1:8000 仅供同容器内 nginx 反代访问，无需对外暴露
# 代码内部统一使用 "from app.xxx" 全路径导入，项目根 /app 即在 sys.path
uvicorn app.main:create_app \
    --host 127.0.0.1 \
    --port 8000 \
    --factory &

# 等待后端端口就绪（最多 30 秒），避免 nginx 启动时后端未就绪导致 502
echo "[entrypoint] 等待后端 8000 端口就绪..."
for i in $(seq 1 30); do
    if python -c "import socket; socket.create_connection(('127.0.0.1', 8000), timeout=1)" 2>/dev/null; then
        echo "[entrypoint] 后端已就绪"
        break
    fi
    sleep 1
done

# 前台运行 nginx，保持容器主进程存活
echo "[entrypoint] 启动 nginx ..."
exec nginx -g 'daemon off;'
