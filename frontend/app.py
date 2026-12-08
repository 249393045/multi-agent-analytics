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

                if "sql" in data and data["sql"] != "N/A":
                    st.subheader("执行的内部操作")
                    st.code(data["sql"], language="sql")

                if "result" in data:
                    res = data["result"]
                    if "rows" in res:
                        st.subheader("查询结果")
                        rows = res["rows"]
                        if rows:
                            st.dataframe(rows)
                        else:
                            st.info("查询结果为空")
                    elif "answer" in res:
                        st.subheader("回答")
                        st.markdown(res["answer"])  # 用 markdown 渲染文档内容更漂亮
                    elif "error" in res:
                        st.error(res["error"])
            except requests.exceptions.ConnectionError:
                st.error("无法连接后端，请确认 uvicorn 正在运行（端口8000）")
            except Exception as e:
                st.error(f"请求失败：{e}")