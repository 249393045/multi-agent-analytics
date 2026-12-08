from fastapi import FastAPI
from pydantic import BaseModel
from src.agents.multi_agent import run_multi_agent

app = FastAPI(title="Multi-Agent Analytics")

class Question(BaseModel):
    question: str
    session_id: str = "default"

@app.post("/ask")
async def ask_endpoint(q: Question):
    # 暂时先不管记忆，专注跑通并行 Agent
    return await run_multi_agent(q.question)

@app.get("/health")
def health():
    return {"status": "ok"}