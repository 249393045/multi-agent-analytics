from src.skills.run_sql import run_sql

def test_blocks_drop():
    result = run_sql("DROP TABLE sales")
    assert "error" in result

def test_blocks_delete():
    result = run_sql("DELETE FROM sales")
    assert "error" in result

def test_forces_limit():
    result = run_sql("SELECT * FROM sales")
    assert "error" not in result
    assert "LIMIT 100" in result["sql"]
    assert result["count"] <= 100

def test_keeps_existing_limit():
    result = run_sql("SELECT * FROM sales LIMIT 2")
    assert "error" not in result
    assert result["sql"].count("LIMIT") == 1
    assert result["count"] == 2

def test_normal_aggregate():
    result = run_sql("SELECT region, SUM(amount) AS total FROM sales GROUP BY region")
    assert "error" not in result
    assert result["count"] == 3