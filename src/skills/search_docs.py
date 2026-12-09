import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import chromadb
from chromadb.utils import embedding_functions
from pathlib import Path

# 1. 指定 BGE 中文模型
EMBEDDING_MODEL = "BAAI/bge-small-zh-v1.5"
DOCS_DIR = Path(__file__).parent.parent.parent / "docs"
CHROMA_DIR = Path(__file__).parent.parent.parent / "chroma_data"

# 2. 初始化嵌入函数
embedding_func = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name=EMBEDDING_MODEL
)

# 3. 初始化 Chroma 客户端（持久化保存到本地）
client = chromadb.PersistentClient(path=str(CHROMA_DIR))


def init_database():
    """读取 docs 文件夹，切分并存入向量库"""
    collection = client.get_or_create_collection(
        name="business_docs",
        embedding_function=embedding_func
    )

    # 如果已经有数据，就不重复导入了
    if collection.count() > 0:
        print("✅ 向量库已存在数据，跳过初始化。")
        return

    print("📚 正在构建 RAG 向量库...")
    documents = []
    metadatas = []
    ids = []

    for file_path in DOCS_DIR.glob("*.md"):
        with open(file_path, "r", encoding="utf-8") as f:
            text = f.read()
            documents.append(text)
            metadatas.append({"source": file_path.name})
            ids.append(file_path.name)

    if documents:
        collection.add(
            documents=documents,
            metadatas=metadatas,
            ids=ids
        )
        print(f"✅ RAG 向量库构建完成，共载入 {len(documents)} 个文档。")
    else:
        print("⚠️ 未找到任何 .md 文档。")


def search_docs(query: str, n_results: int = 2) -> str:
    """根据问题检索相关文档"""
    collection = client.get_or_create_collection(
        name="business_docs",
        embedding_function=embedding_func
    )

    if collection.count() == 0:
        return "知识库为空，请先运行初始化。"

    # BGE 模型在检索侧需要加中文指令前缀，效果才最好
    query_with_instruction = "为这个句子生成表示以用于检索相关文章：" + query

    results = collection.query(
        query_texts=[query_with_instruction],
        n_results=n_results
    )

    # 把找出来的片段拼起来
    docs = results["documents"][0]
    sources = [meta["source"] for meta in results["metadatas"][0]]

    # 返回拼接结果，并附带来源
    formatted_result = ""
    for doc, source in zip(docs, sources):
        formatted_result += f"【来源: {source}】\n{doc}\n\n"

    return formatted_result.strip()


if __name__ == "__main__":
    init_database()