# 启用 BuildKit 缓存挂载语法（需 DOCKER_BUILDKIT=1，新版 Docker 默认已启用）
# syntax=docker/dockerfile:1.4

# ========== 纯环境镜像：Python 运行时 + nginx ==========
# 后端代码、前端 dist、nginx.conf、entrypoint.sh、data 均通过 docker-compose 挂载
# 镜像仅负责 Python 依赖安装与 nginx 安装，更新代码无需重新 build
FROM python:3.12-slim

LABEL authors="Administrator"

# 安装 nginx；清理 apt 缓存以减小镜像体积
# 删除默认站点配置，避免与挂载的 default.conf 冲突
RUN apt-get update && \
    apt-get install -y --no-install-recommends nginx && \
    rm -rf /var/lib/apt/lists/* && \
    rm -f /etc/nginx/sites-enabled/default

# 工作目录为项目根（/home）
# 代码内部统一使用 "from app.xxx" 全路径导入，仅需项目根在 sys.path
# 配置中的相对路径（./data/*.db、app/agent/prompts）均基于项目根解析
WORKDIR /home

# 先复制依赖清单，利用 Docker 层缓存（依赖变动少时跳过 pip install）
# 注意：requirements.txt 打入镜像用于层缓存，不外挂
COPY requirements.txt .
# pip 加速：
#   1) -i 清华镜像源：国内下载速度大幅提升
#   2) --mount=type=cache：BuildKit 缓存挂载，已下载的 wheel 在后续 build 中复用
#      即使 requirements.txt 变了，未变化的包也不会重新下载
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt

# 设置生产环境变量，触发读取 production.yaml
ENV APP_ENV=production \
    PYTHONUNBUFFERED=1

# 容器内 nginx 监听 80 端口
# 对外访问：docker run -p 8096:80 ... 即可通过宿主机 8096 端口访问服务
EXPOSE 80

# entrypoint.sh 由 docker-compose 挂载到 /entrypoint.sh
# 注意：宿主机上的 entrypoint.sh 必须为 LF 换行（非 Windows CRLF），否则 sh 无法解析
ENTRYPOINT ["/entrypoint.sh"]
