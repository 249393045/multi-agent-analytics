# 智能数据分析协作平台 (Multi-Agent Analytics)

一个基于大模型、LangGraph 与 RAG 技术的企业级智能数据分析助手。支持自然语言转 SQL 查库、内部文档知识库检索，以及复杂数据的 Python 沙箱代码计算。

## 🌟 核心特性

- **多 Agent 协作**：基于 LangGraph 的 DAG（有向无环图）流水线，智能调度员（Router）根据用户意图，自动将任务路由或并行派发给 SQL 专家、RAG 专家和 Coder 专家。
- **安全隔离**：
  - **数据库**：MySQL 采用最小权限控制，Agent 使用的连接仅有 `SELECT` 权限。
  - **代码沙箱**：Coder Agent 生成的 Python 代码在执行前，会经过 AST（抽象语法树）静态安检，拦截 `os`、`sys`、`eval`、`open` 等危险操作。
- **高性能与记忆**：
  - **会话记忆**：基于 Redis 存储多轮对话上下文，Agent 能听懂“那华南区呢？”这类省略句。
  - **查询缓存**：基于 Redis 缓存高频 SQL 的查询结果，降低数据库压力，实现毫秒级响应。
- **流式交互体验**：后端采用 SSE (Server-Sent Events) 实时推送各 Agent 的执行状态，前端提供打字机式的进度反馈。

## 🛠 技术栈

- **后端**: Python 3.11, FastAPI, LangGraph, SQLAlchemy, Redis, ChromaDB
- **模型**: DeepSeek API (兼容 OpenAI SDK), BAAI/bge-small-zh-v1.5 (本地轻量级中文向量化模型)
- **前端**: Streamlit
- **基础设施**: Docker Compose (MySQL 8.0, Redis 7)

## 🧠 架构设计

系统的核心工作流由 LangGraph 编排，支持条件路由与并行处理：

```mermaid
graph TD
    Start([用户提问]) --> Router{🧭 路由协调者\n判断意图}
    
    Router -- sql_only --> SQL[🗄️ SQL 专家]
    Router -- rag_only --> RAG[📚 RAG 专家]
    Router -- both --> SQL
    Router -- both --> RAG
    Router -- coder --> SQL
    
    SQL --> SQL_Decision{是否有计算需求?}
    
    SQL_Decision -- 是 (route=coder) --> Coder[💻 Coder 专家\n接收 SQL 数据并写代码]
    SQL_Decision -- 否 --> Synth[🧠 汇总专家]
    
    RAG --> Synth
    Coder --> Synth
    
    Synth --> End([输出最终回答])
    
    style Router fill:#f9f,stroke:#333,stroke-width:2px
    style SQL fill:#bbf,stroke:#333
    style RAG fill:#bfb,stroke:#333
    style Coder fill:#fbb,stroke:#333
    style Synth fill:#ffb,stroke:#333
```
## 🚀 快速开始

### 启动依赖环境
确保本机已安装 Docker Desktop，并在项目根目录执行：
```angular2html
docker compose up -d
(注意：为避免与本机已有服务冲突，本项目的 MySQL 映射在宿主机的 3307 端口，Redis 映射在 6379 端口)
```

### 环境准备与数据库初始化
```angular2html
# 安装 Python 依赖 (推荐使用 D:\python\python.exe)
pip install -e ".[dev]"

# 导入数据表与种子数据
# 使用 docker cp 防止 Windows 终端破坏中文编码
docker cp sql/02_seed.sql multi-agent-analytics-mysql-1:/tmp/
docker exec -i multi-agent-analytics-mysql-1 sh -c "mysql -u root -prootpass analytics --default-character-set=utf8mb4 < /tmp/02_seed.sql"

# 初始化向量知识库 (首次运行会自动下载 BGE 中文模型，约 100MB)
python -m src.skills.search_docs

```

### 启动后端
```angular2html
# 建议开启离线模式，防止每次启动联网检查模型导致卡顿
$env:HF_HUB_OFFLINE=1
uvicorn src.api.main:app --port 8000
```

### 启动前端
```angular2html
streamlit run frontend/app.py
```

## 项目结构
```angular2html
├── docs/               # 业务文档 (Markdown，用于 RAG 知识库)
├── frontend/           # Streamlit 前端界面
├── prompts/            # LLM 系统提示词模板 (YAML 格式，便于版本管理)
├── sql/                # 数据库 Schema、种子数据与权限脚本
├── scripts/            # 开发调试脚本与历史遗留文件 (如数据库连通性测试)
├── src/
│   ├── agents/         # LangGraph 多 Agent 编排核心 (multi_agent.py)与历史单 Agent 版本 (sql_agent.py)
│   ├── api/            # FastAPI 接口层 (SSE 流式输出)
│   ├── core/           # 基础配置、数据库连接、Redis 客户端与记忆层
│   └── skills/         # 底层技能工具 (SQL查询, RAG检索, Python沙箱)
└── tests/              # Pytest 自动化测试用例
```

## 🛡️ 安全与工程实践
- Prompt 工程：所有的 Prompt 模板都从代码中剥离，存放在 prompts/sql_agent.yaml 中，方便热更新与 Git 版本控制。
- 数据与计算分离：容器（计算）可以随便删，通过 Docker Volume 挂载 mysql_data（状态）来持久化数据。
- 异常兜底：Agent 输出不符合规范时（例如生成 CANNOT_QUERY），系统能优雅降级，返回人类可读的提示。
