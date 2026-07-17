# -*- coding: utf-8 -*-
"""联调验证客户端脚本（辅助工具，非业务代码）— 知识库模块验证"""
import io
import json
import sys

import requests

BASE = "http://localhost:8000/api"


def login(username, password):
    r = requests.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    d = r.json()
    assert d["code"] == 200, d
    return d["data"]["access_token"]


def upload(token, path, filename):
    with open(path, "rb") as f:
        content = f.read()
    files = {"files": (filename, io.BytesIO(content), "text/markdown")}
    r = requests.post(f"{BASE}/knowledge/upload", files=files,
                      headers={"Authorization": f"Bearer {token}"})
    return r.json()


def list_docs(token):
    r = requests.get(f"{BASE}/knowledge/list", headers={"Authorization": f"Bearer {token}"})
    return r.json()


def delete_doc(token, doc_id):
    r = requests.delete(f"{BASE}/knowledge/delete/{doc_id}",
                        headers={"Authorization": f"Bearer {token}"})
    return r.status_code, r.json()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    token = login("admin", "123456")
    print("== [1] admin 登录成功 ==")

    # 上传主测试文档（UTF-8 文件名）与删除测试文档
    r1 = upload(token, r"c:\Users\蒋世豪\enterprise-knowledge-agent\test_docs\联调测试知识文档.md",
                "联调测试知识文档.md")
    print("== [2] 上传主文档 ==", json.dumps(r1, ensure_ascii=False))
    r2 = upload(token, r"c:\Users\蒋世豪\enterprise-knowledge-agent\test_docs\删除测试文档.md",
                "删除测试文档.md")
    print("== [3] 上传删除测试文档 ==", json.dumps(r2, ensure_ascii=False))

    # 刷新列表
    lst = list_docs(token)
    print("== [4] 文档列表 ==", json.dumps(lst, ensure_ascii=False))

    # 删除: 删除测试文档 + 此前 curl 上传的乱码文件名文档
    items = lst["data"]["items"]
    to_delete = [d["doc_id"] for d in items if d["filename"] != "联调测试知识文档.md"]
    for doc_id in to_delete:
        code, resp = delete_doc(token, doc_id)
        print(f"== [5] 删除 {doc_id} == HTTP {code}", json.dumps(resp, ensure_ascii=False))

    # 删除后刷新列表
    lst2 = list_docs(token)
    print("== [6] 删除后文档列表 ==", json.dumps(lst2, ensure_ascii=False))
