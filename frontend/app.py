import streamlit as st
import requests
import uuid

st.set_page_config(page_title="智能数据分析", page_icon="📊")
st.title("📊 智能数据分析")
st.caption("输入自然语言问题，Agent 自动生成 SQL 并查询数据库")

if "seesion_id" not in st.session_state:
    st.session_state["seesion_id"] = str(uuid.uuid4())

question = st.text_input("你的问题",placeholder="例如：华东区总销售额是多少？")

if st.button("查询",type="primary"):
    if not question.strip():
        st.warning("请输入问题")
    else:
        with st.spinner("Agent 思考中..."):
            try:
                resp = requests.post(
                    "http://127.0.0.1:8000/ask",
                    json={
                        "question": question,
                        "session_id": st.session_state["seesion_id"]
                    },
                    timeout=60,
                )
                resp.raise_for_status()
                data = resp.json()

                st.subheader("最终回答")
                st.write(data.get("answer", "无回答"))

                with st.expander("查看底层工作过程"):
                    # 1. 处理 SQL 数据
                    if data.get("sql_data") and data["sql_data"] != "无法通过数据库回答。":
                        st.markdown("**🗄️ 数据库查询：**")
                        st.code(data["sql_data"], language="json")
                    elif data.get("sql_data") == "无法通过数据库回答。":
                        st.markdown("**🗄️ 数据库查询：** 本次未触发数据库查询")

                    # 2. 处理 RAG 数据
                    if data.get("rag_data") and data["rag_data"] != "没有":
                        st.markdown("**📚 文档检索：**")
                        st.markdown(data["rag_data"])
                    elif data.get("rag_data") == "没有" or not data.get("rag_data"):
                        st.markdown("**📚 文档检索：** 本次未触发文档检索")
            except requests.exceptions.ConnectionError:
                st.error("无法连接后端，请确认 uvicorn 正在运行（端口8000）")
            except Exception as e:
                st.error(f"请求失败：{e}")