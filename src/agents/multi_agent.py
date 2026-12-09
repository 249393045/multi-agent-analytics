from typing import TypedDict, List
from langgraph.graph import StateGraph, START, END
from openai import AsyncOpenAI
from src.core.config import settings
from src.skills.run_sql import run_sql
from src.skills.search_docs import search_docs
from src.skills.execute_python import execute_python
from src.core.memory import get_history, save_message
import json

client = AsyncOpenAI(
    api_key=settings.deepseek_api_key,
    base_url=settings.deepseek_base_url,
)


class AgentState(TypedDict):
    question: str
    session_id: str
    history: List[dict] # 用来装 Redis 里的历史对话
    route: str
    sql_data: str
    rag_data: str
    coder_data: str
    final_answer: str


# --- 节点 0：路由协调者 ---
async def router_node(state: AgentState):
    session_id = state.get("session_id","default")
    history = await get_history(session_id)

    prompt = f"""你是一个智能调度员。请判断用户的问题需要哪种能力来解答：
            1. 如果只是查具体数据（如销售额、记录数），输出：sql_only
            2. 如果只是查业务规则、文档定义（如高潜客户是什么），输出：rag_only
            3. 如果既需要查数据，又需要查文档，输出：both
            4. 如果问题包含复杂的数学计算、统计、数据转换（如“算一下百分比”、“求平均值”），输出：coder

            历史上下文：{history}
            用户问题：{state['question']}
            严格只输出上述四个单词之一，不要任何解释和标点。"""

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    decision = resp.choices[0].message.content.strip().lower()

    if decision not in ["sql_only", "rag_only", "both", "coder"]:
        decision = "both"

    print(f"\n[路由决定] 识别意图为: {decision}")
    return {"route": decision, "history": history}


# --- 节点 1：SQL 专家 ---
async def sql_agent_node(state: AgentState):
    prompt = f"""你是纯正的 SQL 专家。请从用户问题中提取需要查询的数据条件。
    表结构：sales(id, region, amount, sale_date, product)

    严格规则：
    1. 表中 region 列的标准值只有：'华东', '华南', '华北'。请勿使用 '华东区'。
    2. 不要生成任何表别名或列别名。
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
        return {"sql_data": "无数据"}

    print(f"[SQL 专家] 生成的 SQL: {sql}")
    result = await run_sql(sql)

    if "error" in result:
        return {"sql_data": f"查询出错：{result['error']}"}

    # 返回纯 JSON 字符串形式，方便 Coder 解析
    rows_str = str(result.get('rows', []))
    return {"sql_data": rows_str}


# --- 节点 2：RAG 专家 ---
async def rag_agent_node(state: AgentState):
    docs = search_docs(state['question'])
    return {"rag_data": f"文档检索结果：\n{docs}"}


# --- 节点 3：Coder 专家 ---
async def coder_agent_node(state: AgentState):
    # 这里的 sql_data 已经是上面 SQL 专家查出来的了
    prompt = f"""你是高级 Python 数据分析师。请编写 Python 代码解答用户的计算需求。

    已经有一个变量 `data`，包含了上一步数据库查询的结果（JSON字符串格式）。
    只能使用基础内置函数，不能用 os、sys、requests 等。
    用 print() 输出你的最终结果。

    用户问题：{state['question']}
    上一步的数据库结果：{state.get('sql_data', '')}

    请直接输出 Python 代码，不要包含 markdown 代码块。"""

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    code = resp.choices[0].message.content.strip()
    code = code.replace("```python", "").replace("```", "").strip()

    print(f"[Coder 专家] 生成的代码:\n{code}")

    # 直接把 SQL 专家给的数据当上下文传进去
    sql_context = state.get("sql_data", "")

    exec_result = execute_python(code, sql_context)

    if exec_result["success"]:
        return {"coder_data": f"代码执行结果：\n{exec_result['output']}"}
    else:
        return {"coder_data": f"代码执行失败：{exec_result['error']}"}


# --- 节点 4：汇总专家 ---
async def synthesizer_node(state: AgentState):
    prompt = f"""你是总结专家。请结合下面三方面的信息回答用户。

    历史上下文：{state.get('history', [])}
    用户问题：{state['question']}
    数据库结果：{state.get('sql_data', '无')}
    文档结果：{state.get('rag_data', '无')}
    计算代码结果：{state.get('coder_data', '无')}

    注意：
    1. 如果数据库结果是 '无数据' 或 '[]'，请直接告诉用户没找到。
    2. 如果某方面没有信息，就忽略它。
    3. 回答要像人类分析师一样清晰简洁。"""

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    final_answer = resp.choices[0].message.content.strip()

    # 将这一轮对话存入 Redis
    session_id = state.get("session_id", "default")
    await save_message(session_id, "user", state['question'])
    await save_message(session_id, "assistant", final_answer)

    return {
        "final_answer": final_answer,
        "sql_data": state.get("sql_data"),
        "rag_data": state.get("rag_data"),
        "coder_data": state.get("coder_data")
    }

# --- 条件路由 ---
def route_decision(state: AgentState):
    route = state["route"]
    if route == "sql_only":
        return "to_sql"
    elif route == "rag_only":
        return "to_rag"
    elif route == "coder":
        return "to_sql"  # 如果要写代码，必须先查库拿数据
    else:
        return ["to_sql", "to_rag"]


# --- SQL 跑完后的流向判断 ---
def sql_downstream_decision(state: AgentState):
    # 如果路由意图是 coder，说明查完库还得算
    if state["route"] == "coder":
        return "to_coder"
    return "to_synthesizer"


# --- 构建图 ---
workflow = StateGraph(AgentState)

workflow.add_node("router", router_node)
workflow.add_node("sql_expert", sql_agent_node)
workflow.add_node("rag_expert", rag_agent_node)
workflow.add_node("coder_expert", coder_agent_node)
workflow.add_node("synthesizer", synthesizer_node)

workflow.add_edge(START, "router")

# 路由分发
workflow.add_conditional_edges(
    "router",
    route_decision,
    {
        "to_sql": "sql_expert",
        "to_rag": "rag_expert",
    }
)

# SQL 专家后面的分叉：去 Coder 还是去总结
workflow.add_conditional_edges(
    "sql_expert",
    sql_downstream_decision,
    {
        "to_coder": "coder_expert",
        "to_synthesizer": "synthesizer",
    }
)

# RAG 直接去总结
workflow.add_edge("rag_expert", "synthesizer")

# Coder 跑完去总结
workflow.add_edge("coder_expert", "synthesizer")

workflow.add_edge("synthesizer", END)

app_graph = workflow.compile()


# 对外接口
async def run_multi_agent(question: str, session_id: str = "default") -> dict:
    inputs = {
        "question": question,
        "session_id": session_id
    }
    final_state = await app_graph.ainvoke(inputs)
    return {
        "question": question,
        "sql_data": final_state.get("sql_data"),
        "rag_data": final_state.get("rag_data"),
        "coder_data": final_state.get("coder_data"),
        "answer": final_state.get("final_answer")
    }