# -*- coding: utf-8 -*-
"""
运行时环境兼容补丁（联调验证辅助工具，非业务代码）

问题: backend/app/rag/embedding_service.py 以 api_base= 关键字构造
OpenAIEmbeddings（经 langchain_deepseek 别名 DeepSeekEmbeddings），
langchain-openai 0.3.35 不识别该参数，将其转入 model_kwargs 并透传给
openai SDK 的 Embeddings.create()，触发:
    TypeError: Embeddings.create() got an unexpected keyword argument 'api_base'

修正: 通过 PYTHONPATH 注入本 sitecustomize，在 OpenAIEmbeddings 实例化后
将 api_base 从 model_kwargs 中移除。实际请求地址由环境变量
OPENAI_API_BASE（backend/.env 中配置）决定，不受影响。

用法: 启动后端前设置 PYTHONPATH 指向本文件所在目录。
"""

try:
    from langchain_openai.embeddings.base import OpenAIEmbeddings

    _orig_init = OpenAIEmbeddings.__init__

    def _patched_init(self, *args, **kwargs):
        _orig_init(self, *args, **kwargs)
        # 清除会被透传给 Embeddings.create() 的非法参数
        if isinstance(getattr(self, "model_kwargs", None), dict):
            self.model_kwargs.pop("api_base", None)

    OpenAIEmbeddings.__init__ = _patched_init
except Exception:
    # 补丁失败不阻断解释器启动
    pass
