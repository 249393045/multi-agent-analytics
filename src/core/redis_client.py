import redis.asyncio as redis
from src.core.config import settings

# decode_responses=True 让取出的数据自动解码为字符串，而不是 bytes
redis_client = redis.from_url(settings.redis_url, decode_responses=True)