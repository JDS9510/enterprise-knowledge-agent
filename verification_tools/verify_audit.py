# -*- coding: utf-8 -*-
"""联调验证客户端脚本（辅助工具，非业务代码）— 权限与审计模块验证

复刻前端各 API 层调用路径（经 8000 兼容代理）:
  - audit.ts:     GET /audit/logs
  - knowledge.ts: POST /knowledge/upload, DELETE /knowledge/delete/{id}
  - chat.ts:      POST /chat
"""
import io
import json
import sys

import requests

BASE = "http://localhost:8000"


def login(username, password):
    r = requests.post(f"{BASE}/api/auth/login",
                      json={"username": username, "password": password})
    d = r.json()
    assert d["code"] == 200, d
    return d["data"]["access_token"], d["data"]["role"]


def h(token):
    return {"Authorization": f"Bearer {token}"}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")

    # ---- [4.1] 普通用户登录 ----
    print("========== [4.1] user 账号登录 ==========")
    utoken, urole = login("user", "123456")
    print("登录成功, role =", urole)

    # ---- [4.2] user 访问审计日志（应被拦截） ----
    print("========== [4.2] user 访问审计日志（预期无权限） ==========")
    r = requests.get(f"{BASE}/audit/logs", headers=h(utoken))
    print("HTTP", r.status_code, "|", json.dumps(r.json(), ensure_ascii=False)[:200])

    # ---- [4.3] user 上传文档（应成功） ----
    print("========== [4.3] user 上传文档（预期成功） ==========")
    md = "# 普通用户上传测试\n\n- 星辰科技年度技术大会将于 2026 年 9 月 18 日在杭州举办。\n"
    files = {"files": ("普通用户上传测试.md", io.BytesIO(md.encode("utf-8")), "text/markdown")}
    r = requests.post(f"{BASE}/knowledge/upload", files=files, headers=h(utoken))
    d = r.json()
    print("HTTP", r.status_code, "| code:", d.get("code"))
    user_doc_id = None
    if d.get("code") == 200:
        user_doc_id = d["data"]["uploaded"][0]["doc_id"]
        print("上传成功 doc_id:", user_doc_id,
              "| filename:", d["data"]["uploaded"][0]["filename"])
    else:
        print(json.dumps(d, ensure_ascii=False)[:300])

    # ---- [4.4] user 智能问答（应成功） ----
    print("========== [4.4] user 智能问答（预期成功） ==========")
    r = requests.post(f"{BASE}/chat",
                      json={"question": "星辰科技出差餐补标准是多少？"},
                      headers=h(utoken), timeout=300)
    d = r.json()
    print("code:", d.get("code"), "| 答案:", d.get("data", {}).get("answer", "")[:300])

    # ---- [4.5] user 删除文档（预期权限拦截） ----
    print("========== [4.5] user 删除文档（预期权限拦截） ==========")
    target = user_doc_id or "dummy-doc-id"
    r = requests.delete(f"{BASE}/knowledge/delete/{target}", headers=h(utoken))
    print("HTTP", r.status_code, "|", json.dumps(r.json(), ensure_ascii=False)[:200])

    # ---- [4.6] 切回 admin 查询审计日志 ----
    print("========== [4.6] admin 查询审计日志 ==========")
    atoken, arole = login("admin", "123456")
    r = requests.get(f"{BASE}/audit/logs", params={"page": 1, "page_size": 50},
                     headers=h(atoken))
    d = r.json()
    print("HTTP", r.status_code, "| code:", d.get("code"),
          "| total:", d.get("data", {}).get("total"))
    items = d.get("data", {}).get("items", [])
    print(f"{'操作人':<8} {'角色':<6} {'操作类型':<14} {'时间':<28} {'IP':<12} 内容")
    for it in items:
        print(f"{(it.get('username') or it.get('user_id') or '-'):<8} "
              f"{(it.get('role') or '-'):<6} "
              f"{it.get('operation_type', '-'):<14} "
              f"{(it.get('operation_time') or '-'):<28} "
              f"{(it.get('request_ip') or '(空)'):<12} "
              f"{it.get('operation_content', '')[:40]}")

    # ---- [4.7] admin 删除 user 上传的文档（清理 + 验证 admin 有删除权限） ----
    if user_doc_id:
        print("========== [4.7] admin 删除 user 上传的文档（预期成功） ==========")
        r = requests.delete(f"{BASE}/knowledge/delete/{user_doc_id}", headers=h(atoken))
        print("HTTP", r.status_code, "|", json.dumps(r.json(), ensure_ascii=False)[:200])
