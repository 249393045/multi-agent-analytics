import base64
import json
import uuid

import requests
import streamlit as st

API_BASE = "http://127.0.0.1:8000"

# ---------------------------------------------------------------- 页面基础配置
st.set_page_config(
    page_title="企业级数据分析平台",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    #MainMenu, footer {visibility: hidden;}
    header[data-testid="stHeader"] {background: transparent;}
    /* 只隐藏具体按钮，不要整块隐藏 stToolbar：
       侧边栏折叠后的“展开”按钮 stExpandSidebarButton 就在 stToolbar 里 */
    [data-testid="stDecoration"],
    [data-testid="stAppDeployButton"],
    [data-testid="stMainMenu"] {display: none;}
    [data-testid="stExpandSidebarButton"] {visibility: visible !important; opacity: 1 !important;}
    .block-container {padding-top: 4.2rem; padding-bottom: 5rem; max-width: 1150px;}
    [data-testid="stSidebar"] {border-right: 1px solid rgba(49, 51, 63, 0.08);}
    [data-testid="stSidebar"] .block-container {padding-top: 1.4rem;}
    .page-title {font-size: 26px; font-weight: 700; letter-spacing: .4px; margin: 0;}
    .page-sub {color: #6b7280; font-size: 13px; margin: 6px 0 18px 0;}
    div[data-testid="stChatMessage"] {padding: .35rem 0;}
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------- 会话状态初始化
if "messages" not in st.session_state:
    st.session_state.messages = []          # [{role, content, sql_data, rag_data, chart_base64, steps}]
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
if "backend_ok" not in st.session_state:
    st.session_state.backend_ok = None


def check_backend() -> bool:
    try:
        return requests.get(f"{API_BASE}/health", timeout=2).status_code == 200
    except Exception:
        return False


# ---------------------------------------------------------------- 展示层小组件
def render_chart(chart_base64: str) -> None:
    """渲染 base64 图表，限制最大宽度，避免撑满整屏"""
    try:
        img_bytes = base64.b64decode(chart_base64)
        try:
            st.image(img_bytes, width=640)
        except Exception:
            st.image(img_bytes, use_container_width=False, width=640)
    except Exception as e:
        st.error(f"图片渲染失败: {e}")


def render_details(sql_data=None, rag_data=None) -> None:
    """底层工作细节，默认折叠"""
    if not sql_data and not rag_data:
        return
    with st.expander("查看底层工作细节"):
        if sql_data:
            st.markdown("**数据库结果**")
            text = sql_data
            if not isinstance(text, str):
                text = json.dumps(text, ensure_ascii=False, indent=2)
            else:
                try:
                    text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
                except Exception:
                    pass
            lang = "sql" if text.strip().upper().startswith(("SELECT", "WITH")) else "json"
            st.code(text, language=lang)
        if rag_data:
            st.markdown("**知识库检索结果**")
            st.markdown(rag_data)


def render_steps(steps: list) -> None:
    if steps:
        with st.expander("执行轨迹", expanded=False):
            for i, s in enumerate(steps, 1):
                st.markdown(f"`{i:02d}` {s}")


# ---------------------------------------------------------------- 侧边栏
with st.sidebar:
    st.markdown("#### 控制台")
    if st.button("＋ 新对话", use_container_width=True):
        st.session_state.messages = []
        st.session_state.session_id = str(uuid.uuid4())
        st.rerun()

    st.divider()

    st.markdown("##### 知识库")
    uploaded_file = st.file_uploader(
        "上传业务文档", type=["pdf", "txt", "md"], label_visibility="collapsed"
    )
    if uploaded_file is not None and st.button("解析入库", use_container_width=True):
        with st.spinner("正在解析并向量化文档..."):
            try:
                files = {"file": (uploaded_file.name, uploaded_file.getvalue())}
                resp = requests.post(f"{API_BASE}/upload_doc", files=files)
                if resp.status_code == 200:
                    st.success(resp.json().get("message", "上传成功"))
                else:
                    st.error(f"上传失败（{resp.status_code}）")
            except Exception as e:
                st.error(f"连接失败: {e}")

    st.divider()

    st.markdown("##### 服务状态")
    if st.session_state.backend_ok is None:
        st.session_state.backend_ok = check_backend()
    col1, col2 = st.columns([3, 2])
    col1.markdown(
        "🟢 后端正常" if st.session_state.backend_ok else "🔴 后端离线"
    )
    if col2.button("检测", use_container_width=True):
        st.session_state.backend_ok = check_backend()
        st.rerun()
    st.caption(f"会话 {st.session_state.session_id[:8]}")

    st.divider()

    st.markdown("##### 示例问题")
    for sample in [
        "查询华东区总销售额",
        "各区域销售额占比并画饼图",
        "上个月销量最高的三个产品",
    ]:
        if st.button(sample, key=f"sample_{sample}", use_container_width=True):
            st.session_state.pending_question = sample
            st.rerun()

# ---------------------------------------------------------------- 主区域标题
st.markdown('<p class="page-title">📊 企业级数据分析平台</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="page-sub">自然语言转 SQL · 多智能体协同 · 结果可追溯</p>',
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------- 历史对话回放
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        if msg.get("content"):
            st.markdown(msg["content"])
        if msg["role"] == "assistant":
            if msg.get("chart_base64"):
                render_chart(msg["chart_base64"])
            render_details(msg.get("sql_data"), msg.get("rag_data"))
            render_steps(msg.get("steps", []))

# ---------------------------------------------------------------- 输入区
typed = st.chat_input("输入你的问题，例如：查一下华东区销售额，并算一下占 124000 的百分比")
prompt = typed or st.session_state.pop("pending_question", None)

if prompt:
    prompt = prompt.strip()
    if not prompt:
        st.warning("请输入问题")
        st.stop()

    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        status = st.status("正在分析...", expanded=True)
        answer_placeholder = st.empty()

        steps = []
        final_payload = {}
        error_message = None

        try:
            # ↓↓↓ 以下 SSE 流式接收逻辑保持原样，仅展示目标改为 UI 占位符 ↓↓↓
            resp = requests.post(
                f"{API_BASE}/ask_stream",
                json={
                    "question": prompt,
                    "session_id": st.session_state.session_id,
                },
                stream=True,
                timeout=300,
            )
            resp.raise_for_status()

            for line in resp.iter_lines():
                if line:
                    line_str = line.decode("utf-8")
                    if line_str.startswith("data: "):
                        data_str = line_str[6:]
                        if data_str == "[DONE]":
                            break

                        try:
                            data = json.loads(data_str)
                            if data["type"] == "step":
                                steps.append(data["message"])
                                status.write(f"· {data['message']}")
                            elif data["type"] == "final":
                                final_payload = data
                                answer_placeholder.markdown(data.get("message", ""))
                        except json.JSONDecodeError:
                            pass

        except requests.exceptions.ConnectionError:
            error_message = "无法连接后端，请确认 uvicorn 正在运行（端口 8000）"
        except Exception as e:
            error_message = f"请求失败：{e}"

        # ---------------------------------------------------------- 结果收尾
        if error_message:
            status.update(label="分析失败", state="error", expanded=False)
            answer_placeholder.error(error_message)
            st.session_state.messages.append(
                {"role": "assistant", "content": f"⚠️ {error_message}", "steps": steps}
            )
        else:
            answer_text = final_payload.get("message") or "已执行完成，但未返回文本结论。"
            if not final_payload.get("message"):
                answer_placeholder.markdown(answer_text)

            status.update(
                label=f"分析完成 · {len(steps)} 个步骤" if steps else "分析完成",
                state="complete",
                expanded=False,
            )

            chart_base64 = final_payload.get("chart_base64")
            sql_data = final_payload.get("sql_data")
            rag_data = final_payload.get("rag_data")

            if chart_base64:
                render_chart(chart_base64)
            render_details(sql_data, rag_data)

            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": answer_text,
                    "sql_data": sql_data,
                    "rag_data": rag_data,
                    "chart_base64": chart_base64,
                    "steps": steps,
                }
            )
