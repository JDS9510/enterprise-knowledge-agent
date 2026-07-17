# -*- coding: utf-8 -*-
"""联调验证（辅助工具）— 浏览器真实链路: 5173 vite代理 → 8000 SSE"""
import sys
import urllib.parse

import requests

sys.stdout.reconfigure(encoding="utf-8")
r = requests.post("http://localhost:8000/api/auth/login",
                  json={"username": "admin", "password": "123456"})
token = r.json()["data"]["access_token"]
q = urllib.parse.quote("星辰科技的差旅报销系统代号是什么？")
lines = []
with requests.get(f"http://localhost:5173/api/chat/stream?question={q}",
                  headers={"Authorization": f"Bearer {token}"},
                  stream=True, timeout=300) as resp:
    print("HTTP", resp.status_code, resp.headers.get("content-type"))
    for line in resp.iter_lines(decode_unicode=True):
        if line and line.startswith(("event:", "data:")):
            lines.append(line)
print("SSE行数:", len(lines))
final = [l for l in lines if '"answer"' in l]
print("final:", final[0][:300] if final else "(无)")
