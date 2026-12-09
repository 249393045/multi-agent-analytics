import re
import hashlib
import json
from decimal import Decimal
from sqlalchemy import text
from src.core.database import SessionLocal
from src.core.redis_client import redis_client
import asyncio

# 黑名单：只拦最危险的，不追求全覆盖
FORBIDDEN = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|TRUNCATE|CREATE|GRANT|REVOKE)\b",
    re.IGNORECASE,
)

# 这是原来的同步查询逻辑，我们把它包起来
def _execute_sql(sql: str, max_rows: int = 100) -> dict:
    # 清理大模型可能生成的全角符号
    sql = sql.replace("（", "(").replace("）", ")").replace("，", ",").replace("；", ";")

    if FORBIDDEN.search(sql):
        return {"error": "禁止执行非查询语句", "sql": sql}

    if not re.search(r"\bLIMIT\b", sql, re.IGNORECASE):
        sql = sql.rstrip(";").rstrip() + f" LIMIT {max_rows}"

    db = SessionLocal()
    try:
        result = db.execute(text(sql))
        rows = []
        for row in result.fetchall():
            d = {}
            for k, v in row._mapping.items():
                # 处理 Decimal 无法序列化的问题
                d[k] = float(v) if isinstance(v, Decimal) else v
            rows.append(d)
        return {"sql": sql, "rows": rows, "count": len(rows)}
    except Exception as e:
        return {"error": str(e), "sql": sql}
    finally:
        db.close()


# 对外暴露的接口，改成异步（为了和 redis 配合）
async def run_sql(sql: str) -> dict:
    # 1. 用 SQL 语句生成一个哈希值，作为 Redis 的 key
    cache_key = f"cache:sql:{hashlib.md5(sql.encode()).hexdigest()}"

    # 2. 去 Redis 查有没有缓存
    cached = await redis_client.get(cache_key)
    if cached:
        print(f"🔥 [缓存命中] {sql}")
        return json.loads(cached)

    print(f"🐢 [缓存未命中] 正在查数据库: {sql}")
    # 3. 没命中，去查数据库
    result = await asyncio.to_thread(_execute_sql, sql)

    # 4. 如果查询成功，把结果存进 Redis，设置 5 分钟（300秒）过期
    if "error" not in result:
        await redis_client.setex(cache_key, 300, json.dumps(result, ensure_ascii=False, default=str))

    return result