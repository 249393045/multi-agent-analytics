import requests

resp = requests.post(
    "http://127.0.0.1:8000/ask",
    json={"question": "华东区总销售额是多少？"},
    timeout=30,
)
print("status:", resp.status_code)
print("body:", resp.text)