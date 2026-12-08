from pathlib import Path
import yaml
import json
from openai import AsyncOpenAI
from src.core.config import settings
from src.skills.run_sql import run_sql
from src.core.memory import get_history, save_message
from src.skills.search_docs import search_docs  # 导入 RAG 技能

PROMPT_DIR = Path(__file__).parent.parent.parent / "prompts"

client = AsyncOpenAI(
    api_key=settings.deepseek_api_key,
    base_url=settings.deepseek_base_url,
)


def load_prompt() -> str:
    with open(PROMPT_DIR / "sql_agent.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)["system"]


async def ask(question: str, session_id: str = "default") -> dict:
    system = load_prompt()
    history = await get_history(session_id)

    messages = [{"role": "system", "content": system}]
    messages.extend(history)
    messages.append({"role": "user", "content": question})

    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=messages,
        temperature=0,
    )

    raw_output = resp.choices[0].message.content.strip()

    # 路由解析
    if raw_output == "CANNOT_QUERY":
        result = {"answer": "无法用现有数据和文档回答该问题。"}
        sql = "N/A"

    elif raw_output.startswith("SEARCH_DOCS:"):
        # 走 RAG 分支
        query = raw_output.replace("SEARCH_DOCS:", "").strip()
        doc_content = search_docs(query)
        result = {"answer": f"根据内部文档检索：\n\n{doc_content}"}
        sql = f"RAG_SEARCH: {query}"

    elif raw_output.startswith("SQL:"):
        # 走数据库分支
        sql = raw_output.replace("SQL:", "").strip()
        result = await run_sql(sql)

    else:
        # 模型没按规则输出，兜底处理
        sql = raw_output
        result = await run_sql(sql)

    # 保存记忆
    await save_message(session_id, "user", question)
    await save_message(
        session_id, "assistant", json.dumps(result, ensure_ascii=False, default=str)
    )

    return {"question": question, "sql": sql, "result": result}