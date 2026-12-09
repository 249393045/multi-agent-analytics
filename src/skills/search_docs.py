import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import chromadb
from chromadb.utils import embedding_functions
from pathlib import Path
import jieba
from rank_bm25 import BM25Okapi
import pypdf
import io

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


def search_docs(query: str, n_results: int = 3) -> str:
    collection = client.get_or_create_collection(
        name="business_docs",
        embedding_function=embedding_func
    )

    total_docs = collection.count()
    if total_docs == 0:
        return "知识库为空，请先上传文档。"

    # 1. 向量检索（Semantic Search）
    query_with_instruction = "为这个句子生成表示以用于检索相关文章：" + query
    vector_results = collection.query(
        query_texts=[query_with_instruction],
        n_results=min(n_results, total_docs)
    )
    # 提取向量检索命中的文档 ID 列表
    vector_ids = vector_results["ids"][0]

    # 2. BM25 关键词检索（Keyword Search）
    # 获取库里所有的文档和 ID 用于建索引
    all_data = collection.get()
    all_docs = all_data["documents"]
    all_ids = all_data["ids"]

    # 用 jieba 对查询和所有文档进行分词
    tokenized_query = list(jieba.cut(query))
    tokenized_corpus = [list(jieba.cut(doc)) for doc in all_docs]

    # 建立 BM25 模型
    bm25 = BM25Okapi(tokenized_corpus)
    # 获取 BM25 的得分
    doc_scores = bm25.get_scores(tokenized_query)

    # 根据得分排序，获取前 n_results 个 ID
    sorted_indices = sorted(range(len(doc_scores)), key=lambda i: doc_scores[i], reverse=True)
    bm25_ids = [all_ids[i] for i in sorted_indices[:n_results]]

    # 3. RRF 融合（Reciprocal Rank Fusion）
    # RRF 公式: score = 1 / (k + rank)，k 通常取 60
    rrf_scores = {}
    k = 60

    for rank, doc_id in enumerate(vector_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0) + (1 / (k + rank + 1))

    for rank, doc_id in enumerate(bm25_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0) + (1 / (k + rank + 1))

    # 根据 RRF 得分重新排序
    sorted_rrf_ids = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)

    # 4. 提取最终文档
    final_results = []
    for doc_id, score in sorted_rrf_ids[:n_results]:
        # 从 all_data 里找到对应的文档
        idx = all_ids.index(doc_id)
        doc_content = all_docs[idx]
        source = all_data["metadatas"][idx]["source"]
        final_results.append(f"【来源: {source}】\n{doc_content}")

    return "\n\n---\n\n".join(final_results)

def add_document_to_rag(file_name: str, file_bytes: bytes) -> str:
    """接收上传的文件，解析文本，向量化并存入 Chroma"""
    collection = client.get_or_create_collection(
        name="business_docs",
        embedding_function=embedding_func
    )

    text = ""
    if file_name.endswith(".pdf"):
        reader = pypdf.PdfReader(io.BytesIO(file_bytes))
        for page in reader.pages:
            text += page.extract_text() + "\n"
    elif file_name.endswith(".txt") or file_name.endswith(".md"):
        text = file_bytes.decode("utf-8")
    else:
        return "不支持的文件格式，请上传 PDF、TXT 或 MD。"

    if not text.strip():
        return "文件内容为空。"

    # 简单的文本切块（每500个字符一块，重叠50个字符）
    chunk_size = 500
    chunks = []
    for i in range(0, len(text), chunk_size - 50):
        chunks.append(text[i : i + chunk_size])

    # 下面的代码必须和 for 循环平级，不能缩进！
    # 生成 ID 和 Metadata
    ids = [f"{file_name}_{i}" for i in range(len(chunks))]
    metadatas = [{"source": file_name} for _ in range(len(chunks))]

    # 存入 Chroma
    collection.add(
        documents=chunks,
        metadatas=metadatas,
        ids=ids
    )

    return f"成功解析 {file_name}，切分为 {len(chunks)} 个片段并存入知识库！"


if __name__ == "__main__":
    init_database()