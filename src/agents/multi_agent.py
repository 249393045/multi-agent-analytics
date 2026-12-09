from typing import TypedDict, List
from langgraph.graph import StateGraph, START, END
from openai import AsyncOpenAI
from src.core.config import settings
from src.skills.run_sql import run_sql
from src.skills.search_docs import search_docs
from src.skills.execute_python import execute_python
from src.core.memory import get_history, save_message
from src.skills.generate_chart import generate_chart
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
    chart_base64: str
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
    rows_str = json.dumps(result.get('rows', []), ensure_ascii=False)
    return {"sql_data": rows_str}


# --- 节点 2：RAG 专家 ---
async def rag_agent_node(state: AgentState):
    docs = search_docs(state['question'])
    return {"rag_data": f"文档检索结果：\n{docs}"}


# --- 节点 3：Coder 专家 ---
async def coder_agent_node(state: AgentState):
    prompt = f"""你是高级 Python 数据与可视化专家。请编写 Python 代码解答用户的计算或画图需求。

    环境说明：
    - 有一个变量 `data`，包含上一步数据库查询结果的 JSON 字符串。
    - 有一个现成函数 `generate_chart(data, x_key, y_key, chart_type)`，返回一个字典。
    - chart_type 支持 'bar'（柱状图）, 'line'（折线图）, 'pie'（饼图）。
    - 你需要使用 print() 输出该字典，外部程序会自动提取其中的图片。

    用户问题：{state['question']}
    上一步的数据库结果：{state.get('sql_data', '')}

    请直接输出 Python 代码，不要包含 markdown 代码块。

    【严格遵循以下代码模板】：
    import json
    records = json.loads(data)
    result = generate_chart(records, x_key='region', y_key='SUM(amount)', chart_type='bar')
    print(result)
    """

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    code = resp.choices[0].message.content.strip()
    code = code.replace("```python", "").replace("```", "").strip()

    print(f"[Coder 专家] 生成的代码:\n{code}")

    sql_context = state.get("sql_data", "")
    exec_result = execute_python(code, sql_context, extra_globals={"generate_chart": generate_chart})

    if exec_result["success"]:
        output_text = exec_result["output"]
        chart_b64 = ""
        # coder_note 是给 LLM 看的摘要，绝不能包含 base64 图片本体
        coder_note = output_text

        # 1. 尝试从输出里提取 base64
        if "'image_base64':" in output_text or '"image_base64":' in output_text:
            try:
                # 使用 ast.literal_eval 安全解析大模型 print 出来的字符串字典
                import ast
                dict_result = ast.literal_eval(output_text)
                if isinstance(dict_result, dict) and dict_result.get("success"):
                    chart_b64 = dict_result.get("image_base64", "")
                    print(f"✅ [Coder 专家] 成功提取到图片，Base64 长度: {len(chart_b64)}")

                    # 关键：剥离 base64 后再回写 State。
                    # 27k+ 字符的高熵 base64 会占用上万 token，直接拼进总结 Prompt
                    # 会导致模型上下文溢出并返回空内容。
                    summary = {k: v for k, v in dict_result.items() if k != "image_base64"}
                    summary["chart_generated"] = bool(chart_b64)
                    summary["chart_base64_chars"] = len(chart_b64)
                    coder_note = json.dumps(summary, ensure_ascii=False)
            except Exception as e:
                print(f"⚠️ [Coder 专家] 解析图片数据失败: {e}")

        return {
            "coder_data": f"代码执行结果：\n{coder_note[:2000]}",
            "chart_base64": chart_b64
        }
    else:
        return {"coder_data": f"代码执行失败：{exec_result['error']}"}


# --- 节点 4：汇总专家 ---
def _clip(value, limit: int = 2000) -> str:
    """裁掉超长字段，防止单条上下文把 Prompt 撑爆（大 JSON、图片、长文档）"""
    if value is None or value == "":
        return "无"
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}……（内容过长已截断，原始长度 {len(text)} 字符）"


def _fallback_answer(state: AgentState) -> str:
    """模型返回空内容时的确定性兜底，保证前端永远有可读结论"""
    if state.get("coder_data"):
        return "已完成数据处理与图表生成，明细见下方「查看底层工作细节」。"
    if state.get("sql_data") and state.get("sql_data") not in ("无数据", "[]"):
        return f"已完成查询，结果如下：\n\n{_clip(state['sql_data'], 800)}"
    if state.get("rag_data"):
        return f"已检索到以下业务文档：\n\n{_clip(state['rag_data'], 800)}"
    return "本轮未命中数据或文档，建议换一种问法，或先在侧边栏上传相关业务文档。"


async def synthesizer_node(state: AgentState):
    prompt = f"""你是总结专家。请结合下面三方面的信息回答用户。

    历史上下文：{_clip(state.get('history'), 1000)}
    用户问题：{state['question']}
    数据库结果：{_clip(state.get('sql_data'), 2000)}
    文档结果：{_clip(state.get('rag_data'), 2000)}
    计算代码结果：{_clip(state.get('coder_data'), 2000)}

    注意：
    1. 如果数据库结果是 '无数据' 或 '[]'，请直接告诉用户没找到。
    2. 如果某方面没有信息，就忽略它。
    3. 回答要像人类分析师一样清晰简洁。"""

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )

    final_answer = (resp.choices[0].message.content or "").strip()
    if not final_answer:
        print("⚠️ [总结专家] 模型返回空内容，启用兜底回答")
        final_answer = _fallback_answer(state)

    # 将这一轮对话存入 Redis
    session_id = state.get("session_id", "default")
    await save_message(session_id, "user", state['question'])
    await save_message(session_id, "assistant", final_answer)

    return {
        "final_answer": final_answer,
        "sql_data": state.get("sql_data"),
        "rag_data": state.get("rag_data"),
        "coder_data": state.get("coder_data"),
        "chart_base64": state.get("chart_base64")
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
        "chart_base64": final_state.get("chart_base64"),
        "answer": final_state.get("final_answer")
    }