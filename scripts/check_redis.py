import redis
import json

r = redis.from_url("redis://127.0.0.1:6379/0", decode_responses=True)

# 找出所有存了会话的 key
keys = r.keys("session:*")
print("现有的 session keys:", keys)

if keys:
    # 随便取第一个 session，打印里面的对话历史
    history = r.lrange(keys[0], 0, -1)
    print(f"\n{keys[0]} 里的历史记录:")
    for msg in history:
        print(json.loads(msg))