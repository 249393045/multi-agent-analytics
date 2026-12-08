import redis
r = redis.from_url("redis://127.0.0.1:6379/0", decode_responses=True)
keys = r.keys("cache:*")
print("缓存的键:", keys)
if keys:
    print("缓存的值:", r.get(keys[0]))