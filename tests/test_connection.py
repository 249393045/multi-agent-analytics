from src.core.database import SessionLocal
from sqlalchemy import text

def test_mysql_connection():
    db = SessionLocal()
    try:
        result = db.execute(text("SELECT 1"))
        assert result.scalar() == 1
    finally:
        db.close()