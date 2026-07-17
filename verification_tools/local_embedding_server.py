# -*- coding: utf-8 -*-
"""
本地 OpenAI 兼容嵌入服务（联调验证辅助工具，非业务代码）

背景: DeepSeek 开放平台不提供 /v1/embeddings 接口（实测 404，模型列表仅含
deepseek-v4-flash / deepseek-v4-pro 两个对话模型），后端 EmbeddingService
无法通过 DeepSeek 完成向量化。本服务提供 OpenAI 兼容的 /v1/embeddings
端点，生成确定性的字符 n-gram 哈希向量（1536 维，L2 归一化），
用于打通知识库入库与检索链路的功能验证。

用法: python local_embedding_server.py  (监听 127.0.0.1:9611)
配合 backend/.env 中 OPENAI_API_BASE=http://127.0.0.1:9611/v1 使用。
"""

import hashlib
import math

import tiktoken
from flask import Flask, jsonify, request

app = Flask(__name__)

DIMENSION = 1536
_encoding = tiktoken.get_encoding("cl100k_base")


def _decode_if_tokens(item):
    """OpenAIEmbeddings 默认发送 tiktoken token-ID 数组，需解码回文本"""
    if isinstance(item, str):
        return item
    if isinstance(item, list) and all(isinstance(t, int) for t in item):
        try:
            return _encoding.decode(item)
        except Exception:
            return " ".join(str(t) for t in item)
    return str(item)


def _embed(text: str):
    """字符 n-gram (1/2/3) 哈希嵌入，确定性、L2 归一化"""
    vec = [0.0] * DIMENSION
    text = (text or "").strip().lower()
    if not text:
        return vec
    for n in (1, 2, 3):
        for i in range(len(text) - n + 1):
            gram = text[i : i + n]
            h = int(hashlib.md5(gram.encode("utf-8")).hexdigest(), 16)
            idx = h % DIMENSION
            sign = 1.0 if (h >> 16) % 2 == 0 else -1.0
            vec[idx] += sign * n  # 长 n-gram 权重更高
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


@app.route("/v1/embeddings", methods=["POST"])
@app.route("/embeddings", methods=["POST"])
def embeddings():
    payload = request.get_json(force=True, silent=True) or {}
    raw_input = payload.get("input", [])
    if isinstance(raw_input, str) or (
        isinstance(raw_input, list) and raw_input and isinstance(raw_input[0], int)
    ):
        raw_input = [raw_input]

    texts = [_decode_if_tokens(item) for item in raw_input]
    data = [
        {"object": "embedding", "index": i, "embedding": _embed(t)}
        for i, t in enumerate(texts)
    ]
    total_chars = sum(len(t) for t in texts)
    return jsonify({
        "object": "list",
        "data": data,
        "model": payload.get("model", "local-hash-embedding"),
        "usage": {"prompt_tokens": total_chars, "total_tokens": total_chars},
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "dimension": DIMENSION})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=9611, debug=False)
