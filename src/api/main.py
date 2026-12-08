from fastapi import FastAPI
from pydantic import BaseModel
from src.agents.sql_agent import ask

app = FastAPI(title="Multi-Agent Analytics")

class Question(BaseModel):
    question: str
    session_id: str = "default"

@app.post("/ask")
async def ask_endpoint(q: Question):
    # 关键：这里必须 await 调用异步的 ask 函数
    return await ask(q.question, q.session_id)

@app.get("/health")
def health():
    return {"status": "ok"}