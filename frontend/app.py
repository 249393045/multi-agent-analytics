import streamlit as st
import requests
import json
import uuid

st.set_page_config(page_title="智能数据分析", page_icon="📊")
st.title("📊 智能数据分析")
st.caption("输入自然语言问题，基于大模型的企业级数据分析平台")

# 生成或获取当前的 Session ID（用于 Redis 记忆）
if "session_id" not in st.session_state:
    st.session_state["session_id"] = str(uuid.uuid4())

st.markdown("### 📂 知识库管理")
uploaded_file = st.file_uploader("上传新的业务文档 (PDF/TXT/MD)", type=["pdf", "txt", "md"])
if uploaded_file is not None:
    if st.button("确认上传并解析"):
        with st.spinner("正在解析并向量化文档..."):
            try:
                files = {"file": (uploaded_file.name, uploaded_file.getvalue())}
                resp = requests.post("http://127.0.0.1:8000/upload_doc", files=files)
                if resp.status_code == 200:
                    st.success(resp.json()["message"])
                else:
                    st.error("上传失败")
            except Exception as e:
                st.error(f"连接失败: {e}")

question = st.text_input("你的问题", placeholder="例如：查一下华东区销售额，并算一下占 124000 的百分比")

if st.button("查询", type="primary"):
    if not question.strip():
        st.warning("请输入问题")
    else:
        st.subheader("执行过程与结果")

        # 占位符，用于动态更新内容
        process_container = st.empty()
        answer_container = st.empty()

        steps = []

        try:
            # 发起 SSE 流式请求
            resp = requests.post(
                "http://127.0.0.1:8000/ask_stream",
                json={
                    "question": question,
                    "session_id": st.session_state["session_id"]
                },
                stream=True,
                timeout=60,
            )
            resp.raise_for_status()

            # 逐行读取数据
            for line in resp.iter_lines():
                if line:
                    line_str = line.decode('utf-8')
                    if line_str.startswith("data: "):
                        data_str = line_str[6:]
                        if data_str == "[DONE]":
                            break

                        try:
                            data = json.loads(data_str)
                            # 更新执行过程
                            if data["type"] == "step":
                                steps.append(data["message"])
                                process_container.info(" ➡️ ".join(steps))
                            # 更新最终回答
                            elif data["type"] == "final":
                                answer_container.markdown(f"### 💡 最终回答\n{data['message']}")

                                # 如果后端传了图片数据，就渲染出来
                                if data.get("chart_base64"):
                                    import base64

                                    try:
                                        img_bytes = base64.b64decode(data["chart_base64"])
                                        # 用 Streamlit 显示图片
                                        st.image(img_bytes, caption="📊 数据可视化结果")
                                    except Exception as e:
                                        st.error(f"图片渲染失败: {e}")

                                with st.expander("查看底层工作细节"):
                                    if data.get("sql_data"):
                                        st.markdown("**🗄️ 数据库结果：**")
                                        st.code(data["sql_data"])
                                    if data.get("rag_data"):
                                        st.markdown("**📚 文档结果：**")
                                        st.markdown(data["rag_data"])
                        except json.JSONDecodeError:
                            pass

        except requests.exceptions.ConnectionError:
            st.error("无法连接后端，请确认 uvicorn 正在运行（端口 8000）")
        except Exception as e:
            st.error(f"请求失败：{e}")