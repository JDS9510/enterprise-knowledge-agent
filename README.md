# 🏭 企业知识库智能问答系统

> Enterprise Knowledge Agent — 基于 RAG 架构的企业级智能知识管理与问答平台

[![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18.3-61DAFB?logo=react)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript)](https://www.typescriptlang.org/)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-1.5-FF6F00?logo=chromadb)](https://www.trychroma.com/)
[![LangChain](https://img.shields.io/badge/LangChain-0.3-1C3C3C?logo=langchain)](https://www.langchain.com/)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

---

## 📖 项目简介

**企业知识库智能问答系统** 是一套面向企业级场景的智能知识管理平台，支持多格式文档自动解析入库、基于 RAG（检索增强生成）的流式智能问答、多轮对话上下文感知、以及三级角色权限管控与全操作审计追踪。

系统采用前后端分离架构：后端基于 **FastAPI** 构建高性能异步 API，前端基于 **React + Ant Design** 提供现代化交互界面。向量检索引擎采用 **ChromaDB** 持久化本地向量存储，嵌入模型使用 **BAAI/bge-small-zh-v1.5** 中文语义模型实现纯本地无成本嵌入，LLM 推理层对接 **DeepSeek** 大模型。

---

## 🛠 技术栈

### 后端

| 分类 | 技术 | 说明 |
|------|------|------|
| Web 框架 | FastAPI 0.115 | 异步高性能 REST API |
| ASGI 服务器 | Uvicorn 0.30 | 支持 SSE 流式传输 |
| 向量数据库 | ChromaDB 1.5 | PersistentClient 本地持久化、余弦相似度检索 |
| 嵌入模型 | BAAI/bge-small-zh-v1.5 | 512 维中文语义向量，本地运行零成本 |
| LLM 框架 | LangChain 0.3 + LangGraph 0.2 | RAG 链式调用 + ReAct Agent 工作流编排 |
| 模型接入 | DeepSeek API | 多轮对话推理与查询改写 |
| 文档解析 | PyPDF + python-docx + Tesseract OCR | 多格式文档提取与 OCR 图片识别 |
| 认证鉴权 | python-jose (JWT) | HS256 签名、三级角色权限体系 |
| 数据校验 | Pydantic 2.9 | 请求/响应模型校验 |
| 流式传输 | sse-starlette 3.4 | Server-Sent Events 实时推送 |

### 前端

| 分类 | 技术 | 说明 |
|------|------|------|
| 框架 | React 18.3 | 函数组件 + Hooks |
| 语言 | TypeScript 5.6 | 全量类型覆盖 |
| UI 组件库 | Ant Design 5.21 | 企业级中后台组件 |
| 路由 | React Router 6.26 | SPA 客户端路由 |
| HTTP 客户端 | Axios 1.7 | 请求/响应拦截、Token 自动注入 |
| 构建工具 | Vite 5.4 | 极速 HMR 开发体验 |
| 流式渲染 | SSE (Server-Sent Events) | 打字机效果实时展示 AI 回答 |

---

## ✨ 核心功能

### 1. 📚 知识库管理
- **多格式文档上传**：支持 PDF、Word (.docx)、Markdown、纯文本一键上传
- **OCR 图片识别**：扫描版 / 图片型 PDF 自动 OCR 文字提取（Tesseract + pdf2image）
- **智能文本分块**：基于 LangChain RecursiveCharacterTextSplitter，可配置块大小、重叠量与分隔符优先级
- **文档生命周期管理**：分页列表查询、详情查看、单个/批量删除、状态追踪

### 2. 💬 智能问答 (RAG)
- **语义检索增强生成**：用户提问 → 向量相似度检索 → Top-K 上下文组装 → DeepSeek 大模型生成回答
- **SSE 流式响应**：Server-Sent Events 实时推送生成内容，前端打字机效果逐字展示
- **多轮对话**：自动携带对话历史上下文，支持追问与深入探讨
- **来源标注**：回答自动标注知识库片段来源编号 `[1]` `[2]`，信息可追溯
- **RAG 参数动态配置**：Top-K、相似度阈值、Temperature、System Prompt 均支持运行时热更新

### 3. 🔐 权限管控与审计
- **三级角色体系**：Admin（管理员）→ User（普通用户）→ Guest（访客），基于角色权重链的权限继承
- **JWT 认证**：HS256 签名令牌、自动过期、前端拦截器无感刷新
- **数据隔离**：非 Admin 用户向量检索自动过滤，仅召回有权访问的文档片段
- **操作审计**：全量操作日志记录（用户、操作类型、资源类型、时间戳、IP），支持多维度组合筛选查询
- **菜单级权限**：前端侧边栏按角色动态过滤，非 Admin 不可见审计日志入口

### 4. 🤖 ReAct Agent 智能体
- **思考-行动-观察循环**：基于 LangGraph 实现标准 ReAct 推理范式
- **工具调用**：内置知识库检索工具，Agent 自主判断是否需要检索以及检索内容
- **循环终止控制**：最大迭代次数保护 + 智能终止判断，避免无限循环

---

## 🏆 三大核心亮点

### 🔍 RAG 全链路优化

```
用户提问 → 查询改写（指代消解 + 上下文补全）→ 向量检索（余弦相似度）
→ 相似度过滤 → Top-K 上下文组装 → DeepSeek LLM 生成 → SSE 流式输出
```

- **查询改写服务**：独立 `QueryRewriter` 模块，基于 LLM 对用户问题进行指代消解与上下文补全——"它怎么部署？"自动改写为"PostgreSQL 16 怎么部署？"，显著提升检索召回率
- **本地嵌入零成本**：`BAAI/bge-small-zh-v1.5` 本地推理，无需调用云端 Embedding API，512 维中文语义向量检索延迟 < 50ms
- **可配置阈值过滤**：相似度阈值运行时热更新，适配不同知识库的质量分布
- **优雅降级**：检索为空时明确告知用户而非强行编造，改写失败时回退原始问句

### 📄 OCR 多模态文档解析

- **全格式覆盖**：PDF（文本型 / 扫描型）、Word (.docx)、Markdown、纯文本，统一解析管道
- **扫描版 PDF 智能识别**：`pdf2image` 转图片 → `pytesseract` OCR 提取 → 结构化文本输出
- **自适应分块策略**：`RecursiveCharacterTextSplitter` 按段落 → 换行 → 句号 → 空格优先级逐级切分，重叠窗口保证语义连续性
- **批量入库**：`RAG_BATCH_SIZE` 控制批量向量化粒度，平衡吞吐与内存占用

### 🛡 企业级权限与安全

- **三级角色权限体系**：Admin > User > Guest 权重链继承，高权角色自动拥有低权角色全部权限
- **零信任数据隔离**：向量检索层按用户角色自动过滤，非 Admin 用户只能检索到自身有权限的文档片段
- **全操作审计追踪**：所有增删改查操作自动记录审计日志（用户 ID、操作类型、资源、时间戳、IP），前端仅 Admin 可访问审计面板
- **JWT 安全认证**：HS256 签名、自动过期、前端 401 拦截自动跳转登录
- **防重复请求**：Axios 拦截器自动取消重复提交，避免并发冲突

---

## 🚀 本地启动

### 前置要求

| 依赖 | 版本要求 | 说明 |
|------|---------|------|
| Python | 3.11+ | 后端运行环境 |
| Node.js | 18+ | 前端构建与开发 |
| Tesseract OCR | 5.x | OCR 文字识别（可选，仅扫描版 PDF 需要） |
| Poppler | 最新 | PDF 转图片（可选，仅扫描版 PDF 需要） |

### 1. 克隆项目

```bash
git clone https://github.com/your-username/enterprise-knowledge-agent.git
cd enterprise-knowledge-agent
```

### 2. 后端启动

```bash
cd backend

# 创建虚拟环境
python -m venv venv
source venv/bin/activate   # Linux/macOS
# venv\Scripts\activate    # Windows

# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp .env.example .env
# 编辑 .env，至少填入 DEEPSEEK_API_KEY 和 JWT_SECRET_KEY

# 启动服务（开发模式，支持热重载）
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

> 首次启动时，`sentence-transformers` 会自动从 HuggingFace Hub 下载 `BAAI/bge-small-zh-v1.5` 嵌入模型（约 100MB）。国内用户可在 `.env` 中设置 `HF_ENDPOINT=https://hf-mirror.com` 加速下载。

### 3. 前端启动

```bash
cd frontend

# 安装依赖
npm install

# 启动开发服务器
npm run dev
```

### 4. 访问系统

| 入口 | 地址 |
|------|------|
| 前端界面 | http://localhost:5173 |
| 后端 API 文档 (Swagger) | http://localhost:8000/docs |
| 后端 API 文档 (ReDoc) | http://localhost:8000/redoc |
| 健康检查 | http://localhost:8000/health |

### 5. 测试账号

| 用户名 | 密码 | 角色 | 权限 |
|--------|------|------|------|
| `admin` | `123456` | 管理员 | 全部功能 + 审计日志 |
| `user` | `123456` | 普通用户 | 知识库管理 + 智能问答 |

---

## 📁 项目结构

```
enterprise-knowledge-agent/
├── .gitignore                          # Git 忽略规则
├── README.md                           # 项目文档
│
├── backend/                            # 后端 FastAPI 服务
│   ├── .env.example                    # 环境变量示例（脱敏）
│   ├── requirements.txt                # Python 依赖清单（版本锁定）
│   ├── app/
│   │   ├── main.py                     # FastAPI 应用入口、路由注册、异常处理
│   │   ├── api/                        # API 路由层
│   │   │   ├── auth.py                 # 登录认证、用户信息接口
│   │   │   ├── chat.py                 # RAG 问答核心（同步 + SSE 流式）
│   │   │   ├── knowledge.py            # 知识库文档 CRUD
│   │   │   ├── audit.py                # 审计日志查询（Admin 专有）
│   │   │   ├── config.py               # RAG 运行时参数动态配置
│   │   │   ├── config_state.py         # 全局配置单例状态管理
│   │   │   └── feedback.py             # 问答质量反馈
│   │   ├── services/                   # 业务服务层
│   │   │   ├── vector_service.py       # 向量检索服务（ChromaDB + 嵌入）
│   │   │   ├── document_service.py     # 文档入库/删除/查询服务
│   │   │   ├── query_rewriter.py       # 查询改写（指代消解 + 上下文补全）
│   │   │   └── feedback_service.py     # 反馈收集与统计
│   │   ├── rag/                        # RAG 基础设施层
│   │   │   ├── rag_config.py           # RAG 全局配置管理
│   │   │   ├── embedding_service.py    # 文本嵌入服务（本地模型）
│   │   │   ├── vector_store_manager.py # ChromaDB Collection 管理
│   │   │   └── document_parser.py      # 多格式文档解析与分块
│   │   ├── agent/                      # ReAct Agent 智能体
│   │   │   ├── react_agent.py          # ReAct 推理循环编排（LangGraph）
│   │   │   ├── agent_state.py          # Agent 全局状态定义
│   │   │   └── agent_tools.py          # Agent 工具注册与执行
│   │   ├── security/                   # 安全与认证
│   │   │   ├── auth.py                 # JWT 签发/校验 + 三级角色权限
│   │   │   └── audit_log.py            # 操作审计日志服务
│   │   └── common/                     # 公共模块
│   │       ├── response.py             # 统一 API 响应格式
│   │       └── rate_limiter.py         # 接口限流
│   └── data/                           # 本地持久化数据（Git 忽略）
│       ├── vector_store/               # ChromaDB 向量库
│       └── audit_logs.json             # 审计日志
│
├── frontend/                           # 前端 React SPA
│   ├── .env.example                    # 前端环境变量示例
│   ├── package.json                    # 依赖与脚本
│   ├── vite.config.ts                  # Vite 构建配置
│   ├── tsconfig.json                   # TypeScript 配置
│   └── src/
│       ├── main.tsx                    # React 应用入口
│       ├── App.tsx                     # 路由配置
│       ├── api/                        # API 调用封装
│       │   ├── auth.ts                 # 认证接口
│       │   ├── chat.ts                 # 问答接口（SSE 流式）
│       │   ├── knowledge.ts            # 知识库接口
│       │   ├── audit.ts                # 审计日志接口
│       │   ├── config.ts               # RAG 配置接口
│       │   └── request.ts              # Axios 实例 + 拦截器
│       ├── components/                 # 公共组件
│       │   └── Layout/                 # 全局布局（侧边栏 + 顶栏 + 内容区）
│       └── views/                      # 业务页面
│           ├── Login/                  # 登录页
│           ├── Chat/                   # 智能问答页（核心交互）
│           ├── Knowledge/              # 知识库管理页
│           └── Audit/                  # 审计日志页（Admin 专有）
│
└── verification_tools/                 # 开发调试与验证脚本
    ├── verify_chat.py                  # 问答功能验证
    ├── verify_knowledge.py             # 知识库功能验证
    ├── verify_audit.py                 # 审计日志验证
    └── verify_sse_via_vite.py          # SSE 流式响应验证
```

---

## 🔧 API 接口概览

| 分组 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 登录 | `POST` | `/api/auth/login` | 账号登录获取 JWT | 公开 |
| 登录 | `GET` | `/api/auth/user/info` | 获取当前用户信息 | 登录用户 |
| 知识库 | `POST` | `/api/knowledge/upload` | 上传文档入库 | User+ |
| 知识库 | `GET` | `/api/knowledge/list` | 文档分页列表 | User+ |
| 知识库 | `GET` | `/api/knowledge/{id}` | 文档详情 | User+ |
| 知识库 | `DELETE` | `/api/knowledge/{id}` | 删除单个文档 | User+ |
| 知识库 | `DELETE` | `/api/knowledge/batch` | 批量删除文档 | User+ |
| 问答 | `POST` | `/api/chat/ask` | 同步问答 | User+ |
| 问答 | `POST` | `/api/chat/stream` | SSE 流式问答 | User+ |
| 配置 | `GET` | `/api/config` | 获取 RAG 配置 | User+ |
| 配置 | `PUT` | `/api/config` | 更新 RAG 配置 | Admin |
| 审计 | `GET` | `/api/audit/logs` | 审计日志查询 | Admin |
| 反馈 | `POST` | `/api/feedback` | 提交问答反馈 | User+ |
| 系统 | `GET` | `/health` | 健康检查 | 公开 |

> 完整接口文档与在线调试请访问 Swagger UI：**http://localhost:8000/docs**

---

## 📝 开发日志

- **RAG 全链路优化**：查询改写 → 向量检索 → 相似度过滤 → LLM 生成，全链路可配置可调试
- **SSE 流式问答**：基于 `sse-starlette` 实现 `text/event-stream` 流式推送，前端打字机效果
- **ReAct Agent**：基于 LangGraph `StateGraph` 实现标准 ReAct 推理循环，支持工具调用与自主决策
- **三级权限体系**：JWT + 角色权重链（Admin 2 > User 1 > Guest 0），高权继承低权权限
- **数据隔离**：向量检索层按用户角色自动过滤，非 Admin 仅检索有权限文档
- **全操作审计**：所有 API 操作自动记录审计日志，支持多维度组合筛选

---

## 📄 License

MIT License — 详见 [LICENSE](LICENSE) 文件。
