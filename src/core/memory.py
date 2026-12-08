import json
from src.core.redis_client import redis_client

MAX_ROUNDS = 5  # 只保留最近 5 轮对话，防止 Prompt 过长撑爆 Token


async def save_message(session_id: str, role: str, content: str):
    """保存对话到 Redis List，并设置过期时间"""
    key = f"session:{session_id}:history"
    msg = json.dumps({"role": role, "content": content}, ensure_ascii=False)

    # 从右侧推入列表
    await redis_client.rpush(key, msg)
    # 截断：只保留最后 MAX_ROUNDS * 2 条（一轮包含 user 和 assistant 两条）
    await redis_client.ltrim(key, -MAX_ROUNDS * 2, -1)
    # 刷新过期时间：1小时不活跃就清空
    await redis_client.expire(key, 3600)


async def get_history(session_id: str) -> list[dict]:
    """从 Redis 获取对话历史"""
    key = f"session:{session_id}:history"
    raw_list = await redis_client.lrange(key, 0, -1)
    return [json.loads(item) for item in raw_list]