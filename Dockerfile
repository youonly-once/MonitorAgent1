# ========== 单阶段构建：业务代码打入镜像，仅 data 目录挂载 ==========
# 更新代码或前端需重新 build 镜像；运行时数据通过 volume 持久化
FROM python:3.12-slim

LABEL authors="Administrator"

# 安装 nginx；清理 apt 缓存以减小镜像体积
RUN apt-get update && \
    apt-get install -y --no-install-recommends nginx && \
    rm -rf /var/lib/apt/lists/* && \
    rm -f /etc/nginx/sites-enabled/default

# 构建阶段工作目录：用于复制文件
WORKDIR /app

# 先复制依赖清单，利用 Docker 层缓存（依赖变动少时跳过 pip install）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制后端应用代码进镜像
COPY app/ ./app/
COPY langgraph.json ./

# 复制本地已构建好的前端产物到 nginx 静态托管目录
# 部署前请在 frontend/ 目录执行：npm run build 生成 dist/
COPY frontend/dist/ /usr/share/nginx/html/

# 复制 nginx 站点配置（反代 /agent、/auth 到后端 + 托管 SPA 静态资源）
COPY nginx.conf /etc/nginx/conf.d/default.conf

# 复制启动脚本（先后台拉起 uvicorn，再前台运行 nginx 保持容器存活）
COPY entrypoint.sh /entrypoint.sh
# 兼容 Windows CRLF 换行（git 可能转换），并赋予执行权限
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh

# 运行时工作目录切换到内层 app/ 目录
# 原因：production.yaml 中的相对路径（./data/*.db、agent/prompts）
# 均基于 app/ 作为 cwd 解析，与本地运行方式保持一致
WORKDIR /app/app

# PYTHONPATH 同时包含外层 /app 和内层 /app/app：
# - /app：让 uvicorn 的 "app.main:create_app" 能导入 app 命名空间包
# - /app/app：让代码内部的 from agent... / from core... / from modules... 正常解析
ENV PYTHONPATH=/app:/app/app

# 设置生产环境变量，触发 load_settings() 读取 production.yaml
ENV APP_ENV=production \
    PYTHONUNBUFFERED=1

# 数据持久化卷：data/ 内含 SQLite 数据库与 Milvus Lite 向量库
# 部署时用 -v <宿主机路径>:/app/app/data 挂载，避免容器重启丢失数据
VOLUME ["/app/app/data"]

# 容器内 nginx 监听 80 端口
# 对外访问：docker run -p 8096:80 ... 即可通过宿主机 8096 端口访问服务
EXPOSE 80

ENTRYPOINT ["/entrypoint.sh"]
