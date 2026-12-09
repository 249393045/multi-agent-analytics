from typing import TypedDict, List
from langgraph.graph import StateGraph, START, END
from openai import AsyncOpenAI
from src.core.config import settings
from src.skills.run_sql import run_sql
from src.skills.search_docs import search_docs
from src.skills.execute_python import execute_python

client = AsyncOpenAI(
    api_key=settings.deepseek_api_key,
    base_url=settings.deepseek_base_url,
)


class AgentState(TypedDict):
    question: str
    route: str
    sql_data: str
    rag_data: str
    coder_data: str
    sql_data: str
    final_answer: str


# --- 节点 0：路由协调者（意图识别） ---
async def router_node(state: AgentState):
    prompt = f"""你是一个智能调度员。请判断用户的问题需要哪种能力来解答：
        1. 如果只是查具体数据（如销售额、记录数），输出：sql_only
        2. 如果只是查业务规则、文档定义，输出：rag_only
        3. 如果既需要查数据，又需要查文档，输出：both
        4. 如果问题包含复杂的数学计算、统计、数据转换（如“算一下百分比”、“求平均值”），输出：coder

        用户问题：{state['question']}
        严格只输出上述四个单词之一。"""

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    decision = resp.choices[0].message.content.strip().lower()

    # 容错处理：如果模型不听话，默认走 both
    if decision not in ["sql_only", "rag_only", "both"]:
        decision = "both"

    print(f"[路由决定] 识别意图为: {decision}")
    return {"route": decision}


# --- 节点 1：SQL 专家 ---
async def sql_agent_node(state: AgentState):
    # 核心改动：告诉模型标准省份名称，并禁止别名
    prompt = f"""你是纯正的 SQL 专家。请从用户问题中提取需要查询的数据条件。
    表结构：sales(id, region, amount, sale_date, product)

    严格规则：
    1. 表中 region 列的标准值只有：'华东', '华南', '华北'。请勿使用 '华东区' 或 '华东地区'。
    2. 不要生成任何表别名或列别名（例如不要写 AS sales_amount）。
    3. 只输出 SELECT 语句，不要解释。

    用户问题：{state['question']}
    如果完全没有数据查询需求，输出：NO_SQL"""

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    sql = resp.choices[0].message.content.strip()
    sql = sql.replace("```sql", "").replace("```", "").strip()
    if sql.startswith("SQL:"): sql = sql.replace("SQL:", "").strip()

    if "SELECT" not in sql.upper():
        return {"sql_data": "无法通过数据库回答。"}

    print(f"[SQL 专家] 生成的 SQL: {sql}")
    result = await run_sql(sql)

    if "error" in result:
        return {"sql_data": f"数据库查询出错：{result['error']}"}
    return {"sql_data": f"SQL查询结果：{result.get('rows', '无数据')}"}


# --- 节点 2：RAG 专家 ---
async def rag_agent_node(state: AgentState):
    docs = search_docs(state['question'])
    return {"rag_data": f"文档检索结果：\n{docs}"}



# --- 节点 3：汇总专家 ---
async def synthesizer_node(state: AgentState):
    prompt = f"""你是总结专家。请结合下面三方面的信息回答用户。

        用户问题：{state['question']}
        数据库结果：{state.get('sql_data', '无')}
        文档结果：{state.get('rag_data', '无')}
        计算代码结果：{state.get('coder_data', '无')}

        注意：
        1. 如果数据库结果包含 'None'，说明查询没有匹配到记录，请直接告诉用户“没有找到相关数据”。
        2. 如果某方面没有信息，就忽略它。
        3. 回答要像人类分析师一样清晰简洁。"""

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    return {"final_answer": resp.choices[0].message.content.strip()}


# --- 节点4：Coder 专家 ---
async def coder_agent_node(state: AgentState):
    prompt = f"""你是高级 Python 数据分析师。你的任务是编写 Python 代码来解答用户的计算需求。

    你可以使用的环境：
    - 已经有一个变量 `data`，包含了上一步数据库查询的结果（JSON格式的字符串）。如果上一步没有数据，`data` 就是空字符串。
    - 只能使用基础内置函数，不能用 os、sys、requests 等。
    - 用 print() 输出你的最终结果。

    用户问题：{state['question']}
    上一步的数据库结果：{state.get('sql_data', '')}

    请直接输出 Python 代码，不要包含 markdown 代码块（不要出现 ```python ）。
    代码示例：
    import json
    records = json.loads(data)
    total = sum(r['SUM(amount)'] for r in records if 'SUM(amount)' in r)
    print(f"计算结果：{total}")
    """

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    code = resp.choices[0].message.content.strip()
    # 兜底清理 markdown 代码块
    code = code.replace("```python", "").replace("```", "").strip()

    print(f"[Coder 专家] 生成的代码:\n{code}")

    # 提取 SQL 数据（如果是无数据，传空字符串）
    sql_context = state.get("sql_data", "")
    if "SQL查询结果：" in sql_context:
        sql_context = sql_context.replace("SQL查询结果：", "").strip()
    else:
        sql_context = ""

    exec_result = execute_python(code, sql_context)

    if exec_result["success"]:
        return {"coder_data": f"代码执行结果：\n{exec_result['output']}"}
    else:
        return {"coder_data": f"代码执行失败：{exec_result['error']}"}


# --- 路由雷达：决定下一步去哪 ---
def route_decision(state: AgentState):
    route = state["route"]
    if route == "sql_only":
        return "to_sql"
    elif route == "rag_only":
        return "to_rag"
    elif route == "coder":
        return "to_coder"
    else:
        # 返回列表，LangGraph 会自动并行执行这两个节点
        return ["to_sql", "to_rag"]


# --- 构建工作流图 ---
workflow = StateGraph(AgentState)

# 添加所有节点
workflow.add_node("router", router_node)
workflow.add_node("sql_expert", sql_agent_node)
workflow.add_node("rag_expert", rag_agent_node)
workflow.add_node("synthesizer", synthesizer_node)
workflow.add_node("coder_expert", coder_agent_node)

# 起点连到路由器
workflow.add_edge(START, "router")

# 路由器后面加条件边
workflow.add_conditional_edges(
    "router",
    route_decision,
    {
        "to_sql": "sql_expert",
        "to_rag": "rag_expert",
        "to_coder": "coder_expert",
    }
)

# 专家跑完后都连到汇总
workflow.add_edge("sql_expert", "synthesizer")
workflow.add_edge("rag_expert", "synthesizer")
workflow.add_edge("coder_expert", "synthesizer")

workflow.add_edge("synthesizer", END)

app_graph = workflow.compile()


# 对外接口
async def run_multi_agent(question: str) -> dict:
    inputs = {"question": question}
    final_state = await app_graph.ainvoke(inputs)
    return {
        "question": question,
        "sql_data": final_state.get("sql_data"),
        "rag_data": final_state.get("rag_data"),
        "answer": final_state.get("final_answer")
    }