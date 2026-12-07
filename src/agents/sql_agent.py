from pathlib import Path
import yaml
from openai import OpenAI
from src.core.config import settings
from src.skills.run_sql import run_sql

PROMPT_DIR = Path(__file__).parent.parent.parent / "prompts"

client = OpenAI(
    api_key=settings.deepseek_api_key,
    base_url=settings.deepseek_base_url,
)

def load_prompt() -> str:
    with open(PROMPT_DIR / "sql_agent.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)["system"]

def ask(question: str) -> dict:
    system = load_prompt()
    resp = client.chat.completions.create(
        model=settings.deepseek_model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ],
        temperature=0,
    )
    sql = resp.choices[0].message.content.strip()

    if sql == "CANNOT_QUERY":
        return {"question": question, "answer": "无法用 SQL 回答该问题"}

    result = run_sql(sql)
    return {"question": question, "sql": sql, "result": result}