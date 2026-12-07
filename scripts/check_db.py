from src.core.database import SessionLocal
from sqlalchemy import text

db = SessionLocal()
try:
    r = db.execute(text("SELECT DISTINCT region FROM sales"))
    print("regions:", [row[0] for row in r])
    r2 = db.execute(text("SELECT region, SUM(amount) FROM sales GROUP BY region"))
    print("grouped:", [(row[0], row[1]) for row in r2])
finally:
    db.close()

r = db.execute(text("SHOW SESSION VARIABLES LIKE 'character_set_%'"))
print([(row[0], row[1]) for row in r])