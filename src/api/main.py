from fastapi import FastAPI
from pydantic import BaseModel
from src.agents.sql_agent import ask

app = FastAPI(title="Multi-Agent Analytics")

class Question(BaseModel):
    question: str

@app.post("/ask")
def ask_endpoint(q: Question):
    return ask(q.question)

@app.get("/health")
def health():
    return {"status": "ok"}