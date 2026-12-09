from fastapi import FastAPI, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import json
from src.skills.search_docs import add_document_to_rag
from src.agents.multi_agent import app_graph, run_multi_agent

app = FastAPI(title="Multi-Agent Analytics")


class Question(BaseModel):
    question: str
    session_id: str = "default"


# 原有的普通接口（保留，不影响）
@app.post("/ask")
async def ask_endpoint(q: Question):
    return await run_multi_agent(q.question, q.session_id)


# 新增的 SSE 流式接口
async def sse_generator(question: str, session_id: str):
    inputs = {
        "question": question,
        "session_id": session_id
    }

    # 监听 LangGraph 的事件流
    async for event in app_graph.astream_events(inputs, version="v2"):
        kind = event["event"]

        # 1. 捕获节点开始，推送“正在执行”的进度
        if kind == "on_chain_start":
            node_name = event["name"]
            if node_name in ["router", "sql_expert", "rag_expert", "coder_expert"]:
                yield f"data: {json.dumps({'type': 'step', 'message': f'正在执行: {node_name}...'}, ensure_ascii=False)}\n\n"

        # 2. 捕获节点结束，如果是总结节点，推送最终回答
        elif kind == "on_chain_end":
            node_name = event["name"]
            if node_name == "synthesizer":
                output_data = event["data"]["output"]
                yield f"data: {json.dumps({'type': 'final', 'message': output_data.get('final_answer') or '本轮已完成，详见下方执行细节。', 'sql_data': output_data.get('sql_data'), 'rag_data': output_data.get('rag_data'), 'chart_base64': output_data.get('chart_base64')}, ensure_ascii=False)}\n\n"

    yield "data: [DONE]\n\n"


@app.post("/ask_stream")
async def ask_stream_endpoint(q: Question):
    return StreamingResponse(sse_generator(q.question, q.session_id), media_type="text/event-stream")

@app.post("/upload_doc")
async def upload_doc(file: UploadFile = File(...)):
    contents = await file.read()
    result_msg = add_document_to_rag(file.filename, contents)
    return {"message": result_msg}

@app.get("/health")
def health():
    return {"status": "ok"}