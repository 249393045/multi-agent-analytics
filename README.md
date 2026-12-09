# 智能数据分析协作平台 (Multi-Agent Analytics)

一个基于大模型、LangGraph 与混合检索（BM25 + 向量）的企业级智能数据分析平台。支持自然语言转 SQL 查库、内部文档知识库检索，以及复杂数据的 Python 沙箱代码计算与可视化。

## 🖥 界面预览

![主界面](assets/ui-main.png)

左侧为控制台（新对话、知识库上传、服务状态、示例问题），主区域为对话流：每一步 Agent 执行进度实时回显，最终答案、图表与底层数据分层展示。

## 🌟 核心特性

- **多 Agent 协作**：基于 LangGraph 的 DAG 流水线，路由协调者（Router）判断用户意图，将任务分发给 SQL 专家、RAG 专家、Coder 专家，并在 `both` 意图下**并行 fan-out** 同时执行 SQL 与 RAG。
- **混合检索（Hybrid Retrieval）**：向量语义召回 + BM25 关键词召回，再用 RRF 融合排序，兼顾"大致意思对"与"专有名词必须命中"两类需求。
- **安全隔离**：
  - **数据库**：MySQL 采用最小权限控制，Agent 使用的连接仅有 `SELECT` 权限。
  - **代码沙箱**：Coder Agent 生成的 Python 代码执行前，先经 AST（抽象语法树）静态安检，拦截 `os`、`sys`、`subprocess`、`eval`、`open` 等危险导入与调用，再在剥离了 `__builtins__` 的受限命名空间中执行。
- **高性能与记忆**：
  - **会话记忆**：Redis List 存多轮对话上下文，自动裁剪至最近 5 轮，1 小时不活跃自动过期，Agent 能听懂"那华南区呢？"这类省略句。
  - **查询缓存**：以 SQL 语句的 MD5 作为 key 缓存查询结果（5 分钟 TTL），相同查询直接命中缓存。
- **流式交互**：后端基于 LangGraph `astream_events` + SSE 实时推送节点执行状态，前端以打字机式进度反馈呈现。

## 🛠 技术栈

- **后端**：Python 3.11, FastAPI, LangGraph, SQLAlchemy, Redis, ChromaDB
- **检索**：BAAI/bge-small-zh-v1.5（向量）+ jieba（中文分词）+ rank_bm25（BM25Okapi）+ RRF 融合
- **模型**：DeepSeek API（兼容 OpenAI SDK）
- **可视化**：matplotlib（Agg 无界面后端，内存出图转 Base64）
- **前端**：Streamlit
- **基础设施**：Docker Compose（MySQL 8.0, Redis 7）

## 🧠 架构设计

### LangGraph 工作流

系统核心是一个带条件路由与并行分支的 `StateGraph`，全局共享 `AgentState`：

```mermaid
flowchart TD
    Start([用户提问<br/>POST /ask_stream]) --> Router["router 路由协调者<br/>读取 Redis 历史 → LLM 判定意图"]

    Router -->|sql_only| SQL["sql_expert<br/>LLM 生成 SELECT → run_sql"]
    Router -->|coder| SQL
    Router -->|rag_only| RAG["rag_expert<br/>向量 + BM25 + RRF 检索"]
    Router -->|"both（并行 fan-out）"| SQL
    Router -->|"both（并行 fan-out）"| RAG

    SQL -->|"route == coder"| Coder["coder_expert<br/>生成 Python → AST 安检 → 沙箱执行 → 出图"]
    SQL -->|"route != coder"| Synth["synthesizer 汇总<br/>整合信息 → 写回 Redis"]

    RAG --> Synth
    Coder --> Synth

    Synth --> End([SSE final 事件])

    style Router fill:#e8d5ff,stroke:#7c3aed,stroke-width:2px
    style SQL fill:#dbeafe,stroke:#2563eb
    style RAG fill:#dcfce7,stroke:#16a34a
    style Coder fill:#fee2e2,stroke:#dc2626
    style Synth fill:#fef3c7,stroke:#d97706
```

**节点职责**

| 节点 | 输入 | 输出到 State | 说明 |
|---|---|---|---|
| `router` | question, history | `route` | 四选一：`sql_only` / `rag_only` / `both` / `coder`，非法输出降级为 `both` |
| `sql_expert` | question | `sql_data` | 生成 SELECT（强制无别名、region 取值标准化），结果以 JSON 字符串返回 |
| `rag_expert` | question | `rag_data` | 混合检索 top-3 文档片段 |
| `coder_expert` | question, sql_data | `coder_data`, `chart_base64` | 沙箱里跑计算/绘图，从 stdout 提取 Base64 图片 |
| `synthesizer` | 全部上下文 | `final_answer` | 汇总成人类可读结论，并把本轮对话写回 Redis |

**两个条件边**

- `route_decision`：`sql_only`/`coder` → `sql_expert`；`rag_only` → `rag_expert`；**`both` 返回 `["to_sql", "to_rag"]`，触发 LangGraph 的并行 fan-out**，两条支路跑完后统一汇入 `synthesizer`。
- `sql_downstream_decision`：查完库后再看一次 `route`，是 `coder` 就把数据交给 `coder_expert` 继续算，否则直接进 `synthesizer`。这保证了"要画图"的请求**一定先查库拿到真实数据**，而不是让模型凭空编数。

**SSE 推送**

`app_graph.astream_events(..., version="v2")` 里，`on_chain_start` 命中四个业务节点名就推一条 `step` 事件，`synthesizer` 的 `on_chain_end` 推 `final` 事件（携带 `message` / `sql_data` / `rag_data` / `chart_base64`），末尾补一个 `[DONE]`。

## 📚 RAG：BM25 与混合检索

### 为什么不能只用向量检索

向量检索擅长"语义相近"，但对**精确 token** 不敏感：业务黑话（"高潜客户"）、产品型号、区域代号、编号、专有名词缩写，经常被同义但无关的段落挤掉。BM25 走的是**词面精确匹配**，正好补上这一块。两者是互补关系，不是替代关系。

### BM25 原理

BM25 是 TF-IDF 的概率检索改进版，对"某词在文档 d 中与查询 q 的相关性"打分，再按查询词累加：

$$
\text{BM25}(q,d)=\sum_{t\in q}\text{IDF}(t)\cdot
\frac{f(t,d)\cdot(k_1+1)}
{f(t,d)+k_1\left(1-b+b\cdot\dfrac{|d|}{\text{avgdl}}\right)}
$$

其中 IDF（逆文档频率）为：

$$
\text{IDF}(t)=\ln\left(1+\frac{N-n(t)+0.5}{n(t)+0.5}\right)
$$

符号含义：

| 符号 | 含义 | 作用 |
|---|---|---|
| $f(t,d)$ | 词 $t$ 在文档 $d$ 中的出现次数 | 词频，但**不是线性加权** |
| $\|d\|$ | 文档长度（词数） | 长文档天然容易堆词，要惩罚 |
| $\text{avgdl}$ | 语料平均文档长度 | 长度归一化的基准 |
| $N$ | 文档总数 | 算 IDF |
| $n(t)$ | 含词 $t$ 的文档数 | 越稀有越重要 |
| $k_1$ | 词频饱和参数（默认 1.5） | 控制"词出现 10 次 vs 100 次"的收益递减速度，防止关键词堆砌刷分 |
| $b$ | 长度惩罚强度（默认 0.75） | $b=0$ 完全不归一化，$b=1$ 完全归一化 |

三项设计各自解决一个问题：

1. **IDF** — 停用词、高频泛词（"的""数据"）权重被压到接近 0，稀有专业术语权重高。
2. **TF 饱和** — $f\to\infty$ 时，$\dfrac{f(k_1+1)}{f+k_1}\to k_1+1$，即得分有上限，避免"把关键词重复 500 遍"的作弊。
3. **长度归一化** — 分母里的 $b\cdot|d|/\text{avgdl}$ 让长文档不会因为字多就自动占优。

### 本项目的实现路径

```
用户 query
   ├── jieba 分词 ──→ BM25Okapi(corpus).get_scores() ──→ 关键词 Top-3
   └── BGE 向量化（加检索指令前缀）──→ Chroma query ──→ 语义 Top-3
                                   ↓
                        RRF 融合（k = 60）
                                   ↓
                          最终 Top-3 片段 + 来源标注
```

**为什么用 jieba**：中文没有空格分词，BM25 的 $f(t,d)$ 依赖分词粒度。`jieba.cut` 默认精确模式，把"华东区销售额"切成有检索意义的词元，否则整句会被当成一个 token。

**为什么用 RRF 而不是分数加权**：BM25 分数是 $[0, +\infty)$ 的无界值，向量相似度是余弦距离，两者**量纲完全不同**，直接加权需要反复调参且换数据集就失效。RRF 只看**排名名次**，对分数量纲免疫：

$$
\text{RRF}(d)=\sum_{r\in R}\frac{1}{k+\text{rank}_r(d)},\qquad k=60
$$

一个文档如果在两路检索里都排得靠前，分数自然叠加；只在单路出现的文档也能保留一票，不会被另一路的噪声直接淹没。

**当前的实现取舍**：语料只有几十篇业务文档，所以每次检索现场 `collection.get()` 全量取回再建 BM25 索引 —— 实现简单、无索引同步问题。文档量上来（>1 万段）后需要换成持久化倒排索引（ES / typesense），否则每次查询都全量分词会明显拖慢响应。

## 🚀 快速开始

### 启动依赖环境

确保本机已安装 Docker Desktop，并在项目根目录执行：

```bash
docker compose up -d
```

> MySQL 映射在宿主机 `3307` 端口，Redis 映射在 `6379` 端口（避开本机已有服务）。

### 环境准备与数据库初始化

```bash
# 安装 Python 依赖（推荐使用项目指定的解释器，如 D:\python\python.exe）
pip install -e ".[dev]"

# 导入数据表与种子数据（用 docker cp 避免 Windows 终端破坏中文编码）
docker cp sql/02_seed.sql multi-agent-analytics-mysql-1:/tmp/
docker exec -i multi-agent-analytics-mysql-1 sh -c "mysql -u root -prootpass analytics --default-character-set=utf8mb4 < /tmp/02_seed.sql"

# 初始化向量知识库（首次运行会自动下载 BGE 中文模型，约 100MB）
python -m src.skills.search_docs
```

### 启动后端

```powershell
# 建议开启离线模式，防止每次启动联网检查模型导致卡顿
$env:HF_HUB_OFFLINE=1
uvicorn src.api.main:app --port 8000
```

### 启动前端

```powershell
streamlit run frontend/app.py
```

打开 `http://localhost:8501`，输入问题即可。后端接口文档在 `http://127.0.0.1:8000/docs`。

## 项目结构

```text
├── assets/             # README 截图等静态资源
├── docs/               # 业务文档 (Markdown，用于 RAG 知识库)
├── frontend/           # Streamlit 前端（侧边栏控制台 + 对话流 + 图表/细节分层）
├── prompts/            # LLM 系统提示词模板 (YAML，便于版本管理)
├── sql/                # 数据库 Schema、种子数据与权限脚本
├── scripts/            # 开发调试脚本
├── src/
│   ├── agents/         # LangGraph 多 Agent 编排 (multi_agent.py) 与单 Agent 版本 (sql_agent.py)
│   ├── api/            # FastAPI 接口层 (SSE 流式输出)
│   ├── core/           # 配置、数据库连接、Redis 客户端与记忆层
│   └── skills/         # 底层技能：SQL 查询、混合检索、Python 沙箱、图表生成
└── tests/              # Pytest 自动化测试用例
```

## 🔌 接口一览

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/ask` | 一次性返回完整结果（非流式，便于调试） |
| `POST` | `/ask_stream` | SSE 流式输出，入参 `{question, session_id}` |
| `POST` | `/upload_doc` | 上传 PDF/TXT/MD 扩充知识库，表单字段 `file` |
| `GET` | `/health` | 健康检查 |

SSE 事件格式：

```text
data: {"type": "step",  "message": "正在执行: sql_expert..."}

data: {"type": "final", "message": "最终回答", "sql_data": "...", "rag_data": "...", "chart_base64": "..."}

data: [DONE]
```

## 🛡 安全与工程实践

- **Prompt 与代码分离**：Prompt 模板存放在 `prompts/` 下（YAML），可热更新、可 Diff、可回滚。
- **三层 SQL 防护**：关键字黑名单 → 强制补 `LIMIT 100` → 数据库账号只读权限兜底。黑名单只拦明显恶意，真正的底线是权限隔离。
- **AST 沙箱**：静态扫描 → 剥离 `__builtins__` → 仅注入白名单内置函数 → 劫持 stdout 捕获输出。注意这是**防误伤**而非防定向逃逸的强隔离，公网部署应再套容器级隔离与执行超时。
- **数据与计算分离**：容器可随时重建，通过 Docker Volume 挂载 `mysql_data` 持久化状态。
- **异常兜底**：模型输出不符合规范（如 `NO_SQL`、返回非 JSON）或外部依赖失败时，优雅降级为人类可读提示，而不是抛 500 给前端。
