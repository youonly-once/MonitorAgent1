# IoT Agent

基于 LangGraph + MCP 的智能监控对话助手。后端通过多轮对话驱动大模型调用 MCP 工具与本地知识库，完成气象预警、路段与行政区、交通管控等业务数据的查询与处置；前端提供类似 ChatGPT 的会话界面，支持流式输出、工具执行确认与会话管理。

## 功能特性

- **流式对话**：SSE 逐 token 输出，展示思考过程与工具执行状态
- **多模型切换**：YAML 中配置多个 LLM，前端下拉框动态选择，默认模型可指定
- **MCP 工具集成**：支持多个 Streamable HTTP MCP 服务器，自动登录换取 Token
- **工具分组路由**：按业务域分组，模型先选组再绑定工具，显著降低 token 消耗
- **RAG 知识库**：Milvus / Chroma 向量库，多集合独立检索工具，可选 Rerank 重排序
- **工具调用审批**：敏感工具调用前中断，前端批量勾选批准后恢复执行
- **上下文压缩**：接近上下文上限时自动摘要压缩历史消息
- **会话管理**：惰性创建会话、历史消息回放、会话删除
- **用户认证**：JWT 登录 / 刷新，管理员与普通用户角色区分
- **Docker 一键部署**：单容器内 nginx 托管前端静态资源并反向代理后端

## 界面预览

## 界面预览

<p align="center">
  <img src="login.png" width="320" alt="登录界面" />
  <br />
  <sub>登录界面：JWT 认证，首次启动自动创建管理员</sub>
</p>

<p align="center">
  <img src="chat.jpg" width="100%" alt="对话界面" />
  <br />
  <sub>对话界面：会话侧栏、模型切换、流式输出与工具审批</sub>
</p>

## 技术栈

| 层次 | 技术 |
| --- | --- |
| 后端框架 | Python 3.12、FastAPI、Uvicorn |
| Agent 编排 | LangGraph 1.2、LangChain 1.3、deepagents、langchain-mcp-adapters |
| 依赖注入 | dependency-injector |
| LLM 接入 | OpenAI 兼容接口、DashScope、Ollama、Anthropic、Google |
| 向量检索 | Milvus（含 Milvus Lite）、Chroma、DashScope Embedding / Rerank |
| 持久化 | SQLite（默认）/ PostgreSQL（checkpointer）、SQLAlchemy 2 async |
| 认证 | python-jose（JWT）、bcrypt |
| 前端 | Vue 3、TypeScript、Vite 5、Vue Router 4、TailwindCSS 3、marked、DOMPurify |
| 部署 | Docker、docker compose、nginx |

## 目录结构

```text
IoTAgent/
├── app/
│   ├── main.py                     # FastAPI 入口（工厂函数 + lifespan）
│   ├── agent/
│   │   ├── event_agent/            # 在线对话使用的 LangGraph 图
│   │   │   ├── graph.py            # 主图：分组选择 → 检索 → LLM 子图 → 审批/执行
│   │   │   ├── nodes.py            # 分组选择、检索、审批、工具执行节点
│   │   │   ├── router.py           # 条件路由
│   │   │   └── llm_graph/          # LLM 子图：上下文压缩 + 模型调用
│   │   ├── prompts/                # 提示词模板（system / tool / rag）
│   │   └── tools/                  # 通用工具、MCP 工具适配、RAG 检索工具
│   ├── core/
│   │   ├── config/                 # Pydantic Settings + yaml 环境配置
│   │   ├── container/              # DI 容器（config / llm / rag / mcp / agent / chat …）
│   │   ├── llm/                    # 模型工厂
│   │   └── rag/                    # 重排序服务
│   ├── modules/
│   │   ├── auth/                   # 登录、用户管理
│   │   ├── chat/                   # 对话服务、SSE 输出、任务取消
│   │   └── thread/                 # 会话元数据与历史
│   ├── db/                         # checkpointer、数据库引擎
│   ├── utils/                      # 工具分组、MCP 鉴权、加载器等
│   ├── docs/                       # 业务功能说明文档（预警、路段、统计等）
│   └── load_doc_to_milvus.py       # 知识库导入脚本
├── frontend/                       # Vue 3 前端
├── app/core/config/yaml/           # development.yaml / production.yaml
├── docker-compose.yml              # 单容器编排（nginx + uvicorn）
├── Dockerfile                      # Python 运行时 + nginx
├── entrypoint.sh                   # 容器启动脚本（先起后端再起 nginx）
├── nginx.conf                      # 静态托管 + /agent、/auth 反向代理
└── langgraph.json                  # LangGraph CLI 图入口（实验性 deep_agent）
```

## 快速开始

### 环境要求

- Python 3.12
- Node.js 18+（前端构建）
- 可访问的 LLM 服务与 MCP 服务；如需 RAG，则需 Milvus 或使用内置 Milvus Lite

### 1. 安装后端依赖

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. 配置

配置通过环境变量 `APP_ENV` 选择文件，默认 `development`：

- `app/core/config/yaml/development.yaml`：开发环境
- `app/core/config/yaml/production.yaml`：生产环境

最少需要配置：

- `llms.default_llm` 及对应模型条目（`model`、`api_key`、`base_url`）
- `mcp_servers`：需要接入的 MCP 服务地址与登录信息
- `embedding`：RAG 所需嵌入模型

> 仓库内的 yaml 中含示例密钥，请在实际部署前替换为自己的密钥，并避免把真实密钥提交到版本库。

### 3. 启动后端

```bash
# 方式一：直接运行
python app/main.py

# 方式二：uvicorn 工厂模式（在项目根目录执行）
uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
```

启动后：

- 接口文档：http://127.0.0.1:8000/docs
- 首次启动会自动建表，并按配置创建初始管理员（`INIT_ADMIN_USERNAME` / `INIT_ADMIN_PASSWORD`）

### 4. 启动前端

```bash
cd frontend
npm install
npm run dev
```

访问 http://127.0.0.1:5173 ，开发服务器已将 `/agent`、`/auth` 代理到 `http://127.0.0.1:8000`。

生产构建：

```bash
cd frontend
npm run build   # 产物输出到 frontend/dist
```

> 前端以子路径 `/iotagent/` 部署（见 [vite.config.ts](file:///d:/python_project/IoTAgent/frontend/vite.config.ts) 的 `base` 与 [.env.production](file:///d:/python_project/IoTAgent/frontend/.env.production) 的 `VITE_API_BASE`），修改部署路径时两处需同步调整。

## Docker 部署

镜像只包含 Python 依赖与 nginx，业务代码、前端产物、配置与脚本均通过卷挂载，更新代码后 `restart` 即可生效，无需重新构建。

```bash
# 首次构建并启动
docker compose up -d --build

# 查看日志 / 重启 / 停止
docker compose logs -f
docker compose restart
docker compose down
```

- 访问地址：`http://<服务器IP>:8888`（宿主机端口 → 容器 80）
- 容器内 uvicorn 监听 `127.0.0.1:8000`，仅由同容器 nginx 反向代理
- 挂载路径需与 [docker-compose.yml](file:///d:/python_project/IoTAgent/docker-compose.yml) 中一致，且 `entrypoint.sh` 必须为 LF 换行
- SSE 依赖 nginx 关闭代理缓冲（`proxy_buffering off`），见 [nginx.conf](file:///d:/python_project/IoTAgent/nginx.conf)

## 关键配置说明

| 配置项 | 说明 |
| --- | --- |
| `llms.default_llm` | 默认模型标识，需与下方模型条目的键一致 |
| `llms.<key>.provider` | `openai` / `dashscope` / `ollama` / `anthropic` / `google` |
| `llms.<key>.max_context_tokens` | 上下文窗口大小，用于计算压缩触发阈值 |
| `mcp_servers.<name>.group` | 工具分组名，同组工具在分组路由时一起加载 |
| `mcp_servers.<name>.login_url` | 配置后自动登录并把 Token 写入请求头 |
| `TOOL_GROUP_ENABLED` | 是否启用工具分组路由；关闭后所有工具一次性绑定 |
| `CHECKPOINTER_TYPE` | `memory` / `sqlite` / `postgres` |
| `VECTOR_STORE_TYPE` | `milvus` / `chroma` |
| `MILVUS_URI` | 配置后使用 Milvus Lite 本地文件模式；留空则用 `MILVUS_HOST` / `MILVUS_PORT` |
| `MILVUS_COLLECTION_NAME` | 支持逗号分隔多个集合，每个集合生成独立检索工具 |
| `RETRIEVER_TOP_K` / `RETRIEVER_SCORE_THRESHOLD` | 检索返回条数与相似度阈值 |
| `rerank.enable` | 是否启用“向量检索 + 重排序”两阶段流程 |
| `AUTH_DB_TYPE` | `sqlite` / `postgres` / `mysql` |
| `SECRET_KEY` | JWT 签名密钥，生产环境务必替换为强随机值 |

## Agent 执行流程

在线对话使用的主图（`app/agent/event_agent/graph.py`）：

<p align="center">
  <img src="graph.png" width="262" alt="Agent 主图" />
  <br />
  <sub>主图：分组选择 → 检索 → LLM 子图 → 审批 → 工具执行</sub>
</p>

- `group_select`：根据用户意图选择工具分组，关闭分组路由时自动跳过
- `retrieval_node`：RAG 预检索，未启用检索节点模式时自动跳过
- `llm_subgraph`：调用模型生成回复，内部封装上下文压缩逻辑
- `approve_tool`：存在工具调用时中断，等待前端审批
- `tool`：执行被批准的工具，完成后回到 `group_select` 继续下一轮
- 无工具调用或审批未通过时直接结束

LLM 子图（`app/agent/event_agent/llm_graph/graph.py`）：

<p align="center">
  <img src="llm_graph.png" width="269" alt="LLM 子图" />
  <br />
  <sub>LLM 子图：提示词渲染 → 上下文检查 → 压缩循环 / 模型调用</sub>
</p>

- `prompt`：在图入口渲染一次系统提示词，后续节点直接读取
- `context_check`：按模型的 `max_context_tokens` 与阈值比例判断是否需要压缩
- `compact_node`：对历史消息做摘要压缩，压缩后重新检查，必要时循环
- `llm`：根据 `state["model_name"]` 动态选择模型并生成输出

## API 概览

所有 `/agent`、`/auth` 接口（除登录、刷新外）均需请求头 `Authorization: Bearer <access_token>`。

### 认证

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/auth/login` | 用户名密码登录，返回 access / refresh token |
| POST | `/auth/refresh` | 使用 refresh token 换取新令牌 |
| GET | `/auth/me` | 获取当前用户信息 |
| POST | `/auth/logout` | 登出（前端清除本地 Token） |
| GET | `/auth/users` | 用户列表（管理员） |
| POST | `/auth/users` | 创建用户（管理员） |

### 对话

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/agent/chat-stream` | 流式对话，SSE 返回 |
| POST | `/agent/chat_ainvoke` | 非流式对话，一次性返回完整结果 |
| POST | `/agent/chat-stop` | 取消指定会话正在执行的任务 |
| POST | `/agent/resume` | 审批后恢复被中断的流程 |
| GET | `/agent/models` | 可用的模型列表与默认模型 |

`ChatRequest` 请求体：

```json
{
  "msg": "查询当前气象预警",
  "thread_id": null,
  "model_name": null,
  "custom_mode": false
}
```

SSE 事件类型：

- 普通 `data:` 片段：模型增量输出（`[REASONING]…[/REASONING]` 包裹思考内容）
- `event: thread_created`：新会话创建，返回 `id` / `title` / 时间戳
- `event: tool_interrupt`：工具调用待审批，返回工具列表
- `data: [DONE]`：流结束

### 会话

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/agent/threads` | 当前用户的会话列表 |
| GET | `/agent/threads/{thread_id}/messages` | 会话历史消息 |
| DELETE | `/agent/threads/{thread_id}` | 删除会话（同时清理 checkpointer 状态） |

## 知识库导入

```bash
cd app

# 导入目录下所有文档（支持 .md / .pdf / .txt / .docx）
python load_doc_to_milvus.py --docs ./docs/

# 重建集合后再导入
python load_doc_to_milvus.py --docs ./docs/ --recreate

# 导入后执行测试检索
python load_doc_to_milvus.py --docs ./docs/ --test --query "气象预警"
```

导入使用 `development.yaml` 中的 `embedding` 与 Milvus 配置，切分参数为 `chunk_size=500`、`chunk_overlap=100`。

## 本地调试

- **接口文档**：`/docs`（Swagger）与 `/redoc`
- **LangGraph Studio**：[langgraph.json](file:///d:/python_project/IoTAgent/langgraph.json) 注册了 `deep_agent` 图（基于 deepagents 的实验性入口），执行 `langgraph dev` 后可在 LangSmith Studio 中查看图结构。在线对话使用的是 `app/agent/event_agent` 下的自定义图，其 Studio 入口为 [langgraph_api.py](file:///d:/python_project/IoTAgent/app/langgraph_api.py)。
- **运行日志**：按 `LOG_FILE_PATH` 输出，默认 `app/logs/app.log`，按 10MB 滚动保留 5 份

## 注意事项

- 所有使用异步 MCP 工具的 LangGraph 节点必须为 `async`，图调用需使用 `ainvoke()` / `astream()`
- 修改依赖注入容器时，`wire()` 的模块路径必须与代码中的 `from app.xxx` 长前缀保持一致
- 生产环境请修改默认管理员密码、`SECRET_KEY`，并按需收紧 CORS 白名单
- 多实例部署时，TaskManager（流式任务取消）与内存态 checkpointer 不共享状态，建议改用 `sqlite` / `postgres` 并配合单实例或会话粘性
