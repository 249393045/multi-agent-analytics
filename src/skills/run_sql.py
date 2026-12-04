import re
from sqlalchemy import text
from src.core.database import SessionLocal

# 黑名单：只拦最危险的，不追求全覆盖
FORBIDDEN = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|TRUNCATE|CREATE|GRANT|REVOKE)\b",
    re.IGNORECASE,
)

def run_sql(sql: str, max_rows: int = 100) -> dict:
    """
    执行只读 SQL，强制 LIMIT，返回结构化结果。
    安全靠三层：关键字校验 + 强制 LIMIT + 数据库只读权限。
    """
    # 第一层：关键字校验（尽早拦截明显恶意）
    if FORBIDDEN.search(sql):
        return {"error": "禁止执行非查询语句", "sql": sql}

    # 第二层：强制 LIMIT（防全表扫描）
    if not re.search(r"\bLIMIT\b", sql, re.IGNORECASE):
        sql = sql.rstrip(";").rstrip() + f" LIMIT {max_rows}"

    # 第三层：执行，数据库权限兜底
    db = SessionLocal()
    try:
        result = db.execute(text(sql))
        rows = [dict(row._mapping) for row in result.fetchall()]
        return {"sql": sql, "rows": rows, "count": len(rows)}
    except Exception as e:
        return {"error": str(e), "sql": sql}
    finally:
        db.close()