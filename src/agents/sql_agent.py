from pathlib import Path
import yaml
import json
from openai import AsyncOpenAI  # 换成异步客户端
from src.core.config import settings
from src.skills.run_sql import run_sql
from src.core.memory import get_history, save_message

PROMPT_DIR = Path(__file__).parent.parent.parent / "prompts"

# 1. 换成异步客户端
client = AsyncOpenAI(
    api_key=settings.deepseek_api_key,
    base_url=settings.deepseek_base_url,
)


def load_prompt() -> str:
    with open(PROMPT_DIR / "sql_agent.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)["system"]


async def ask(question: str, session_id: str = "default") -> dict:
    system = load_prompt()

    # 2. 从 Redis 读取历史对话
    history = await get_history(session_id)

    # 3. 拼接消息列表：系统提示词 -> 历史记录 -> 最新问题
    messages = [{"role": "system", "content": system}]
    messages.extend(history)
    messages.append({"role": "user", "content": question})

    # 4. 异步调用 DeepSeek
    resp = await client.chat.completions.create(
        model=settings.deepseek_model,
        messages=messages,
        temperature=0,
    )
    sql = resp.choices[0].message.content.strip()

    if sql == "CANNOT_QUERY":
        result = {"answer": "无法用 SQL 回答该问题"}
    else:
        result = await run_sql(sql)

    # 5. 将本轮的问答存入 Redis
    await save_message(session_id, "user", question)
    # 把结果转成 JSON 字符串存入，确保中文正常
    await save_message(
        session_id, "assistant", json.dumps(result, ensure_ascii=False, default=str)
    )

    return {"question": question, "sql": sql, "result": result}