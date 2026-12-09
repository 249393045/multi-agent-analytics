import pytest
from src.skills.run_sql import run_sql
import redis.asyncio as redis
from src.core.config import settings

# 为了让测试不受到全局 redis_client 在 Windows 事件循环关闭的影响，
# 我们在每个测试里用一个小技巧强制重新建连接
@pytest.fixture(autouse=True)
def reset_redis_client(monkeypatch):
    # 创建一个新的 redis 客户端实例
    client = redis.from_url(settings.redis_url, decode_responses=True)
    # 把它强行塞给 run_sql 所在的模块，覆盖掉那个坏掉的 client
    monkeypatch.setattr("src.skills.run_sql.redis_client", client)
    yield client
    # 测试结束后关闭这个临时 client
    # 注意：在严格模式下，fixture 如果是同步的，这里不能 await
    # 但我们可以不显式关，让它跟随测试结束自然回收

@pytest.mark.asyncio
async def test_blocks_drop():
    result = await run_sql("DROP TABLE sales")
    assert "error" in result

@pytest.mark.asyncio
async def test_blocks_delete():
    result = await run_sql("DELETE FROM sales")
    assert "error" in result

@pytest.mark.asyncio
async def test_forces_limit():
    result = await run_sql("SELECT * FROM sales")
    assert "error" not in result
    assert "LIMIT 100" in result["sql"]
    assert result["count"] <= 100

@pytest.mark.asyncio
async def test_keeps_existing_limit():
    result = await run_sql("SELECT * FROM sales LIMIT 2")
    assert "error" not in result
    assert result["sql"].count("LIMIT") == 1
    assert result["count"] == 2

@pytest.mark.asyncio
async def test_normal_aggregate():
    result = await run_sql("SELECT region, SUM(amount) AS total FROM sales GROUP BY region")
    assert "error" not in result
    assert result["count"] == 3