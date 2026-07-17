# -*- coding: utf-8 -*-
"""联调验证客户端脚本（辅助工具，非业务代码）— 智能问答模块验证

严格复刻前端 chat.ts 的调用方式:
  - SSE 流式:  GET /api/chat/stream?question=...   (streamChat)
  - 同步多轮:  POST /chat  {question, session_id, chat_history}  (chatSync)
"""
import json
import sys
import time
import urllib.parse

import requests

BASE = "http://localhost:8000"


def login(username, password):
    r = requests.post(f"{BASE}/api/auth/login",
                      json={"username": username, "password": password})
    d = r.json()
    assert d["code"] == 200, d
    return d["data"]["access_token"]


def sse_stream(token, question):
    """复刻前端 streamChat: 逐块读取 text/event-stream"""
    q = urllib.parse.quote(question)
    url = f"{BASE}/api/chat/stream?question={q}"
    t0 = time.time()
    events = []  # (相对时间, event, data)
    with requests.get(url, headers={"Authorization": f"Bearer {token}"},
                      stream=True, timeout=300) as r:
        print(f"HTTP {r.status_code}  Content-Type: {r.headers.get('content-type')}")
        cur_event = "message"
        for line in r.iter_lines(decode_unicode=True):
            if line is None:
                continue
            if line.startswith("event: "):
                cur_event = line[7:].strip()
            elif line.startswith("data: "):
                try:
                    data = json.loads(line[6:])
                except Exception:
                    data = line[6:]
                events.append((round(time.time() - t0, 2), cur_event, data))
    return events


def chat_sync(token, question, session_id=None, chat_history=None):
    """复刻前端 chatSync: POST /chat"""
    payload = {"question": question, "session_id": session_id,
               "chat_history": chat_history}
    r = requests.post(f"{BASE}/chat", json=payload,
                      headers={"Authorization": f"Bearer {token}"}, timeout=300)
    return r.json()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    token = login("admin", "123456")
    step = sys.argv[1] if len(sys.argv) > 1 else "all"

    if step in ("sse", "all"):
        print("========== [3.1] SSE 流式问答（知识库内问题） ==========")
        q1 = "星辰科技员工出差住宿费报销上限是多少？"
        print("问题:", q1)
        events = sse_stream(token, q1)
        for t, ev, data in events:
            brief = json.dumps(data, ensure_ascii=False)
            if ev == "final":
                brief = "answer=" + json.dumps(data.get("answer", ""), ensure_ascii=False)
            print(f"  [{t:>6}s] event={ev:<12} {brief[:300]}")
        finals = [d for _, ev, d in events if ev == "final"]
        print("SSE事件总数:", len(events), " | final答案:",
              finals[0].get("answer", "")[:500] if finals else "(无)")

    if step in ("multi", "all"):
        print("========== [3.2] 多轮对话（同步接口 POST /chat） ==========")
        q1 = "星辰科技员工出差住宿费报销上限是多少？"
        r1 = chat_sync(token, q1)
        a1 = r1.get("data", {}).get("answer", "")
        sid = r1.get("data", {}).get("session_id", "")
        print("R1 问题:", q1)
        print("R1 code:", r1.get("code"), "| 迭代:", r1.get("data", {}).get("iterations"),
              "| 工具:", [tc.get("tool_name") for tc in r1.get("data", {}).get("tool_calls", [])])
        print("R1 答案:", a1[:500])
        q2 = "那一线城市可以上浮到多少？"
        history = [{"role": "user", "content": q1},
                   {"role": "assistant", "content": a1}]
        r2 = chat_sync(token, q2, session_id=sid, chat_history=history)
        a2 = r2.get("data", {}).get("answer", "")
        print("R2 追问:", q2)
        print("R2 code:", r2.get("code"), "| session:", r2.get("data", {}).get("session_id") == sid)
        print("R2 答案:", a2[:500])

    if step in ("fallback", "all"):
        print("========== [3.3] 知识库外问题兜底 ==========")
        q3 = "珠穆朗玛峰的海拔高度是多少米？"
        r3 = chat_sync(token, q3)
        print("问题:", q3)
        print("code:", r3.get("code"))
        print("答案:", r3.get("data", {}).get("answer", "")[:500])
