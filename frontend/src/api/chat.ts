import request from './request';

// ============================================================================
// 基础对话类型定义（与后端 ChatMessage / ChatRequest / ChatResponse 对齐）
// ============================================================================

/**
 * 单条对话消息（与后端 ChatMessage Pydantic 模型完全对齐）
 *
 * 对应后端: backend/app/api/chat.py → class ChatMessage(BaseModel)
 */
export interface ChatMessage {
  /** 消息角色：user | assistant | system */
  role: 'user' | 'assistant' | 'system';
  /** 消息正文 */
  content: string;
}

/**
 * 同步问答请求参数（与后端 ChatRequest Pydantic 模型完全对齐）
 *
 * 对应后端: backend/app/api/chat.py → class ChatRequest(BaseModel)
 */
export interface ChatSyncParams {
  /** 用户当前轮次问题文本（必填，1～10000 字符） */
  question: string;
  /** 会话唯一标识，留空则后端自动创建新会话 */
  session_id?: string;
  /** 历史对话记录（可选），用于多轮对话上下文 */
  chat_history?: ChatMessage[];
}

/**
 * 同步问答响应数据（与后端 ChatResponse Pydantic 模型完全对齐）
 *
 * 对应后端: backend/app/api/chat.py → class ChatResponse(BaseModel)
 */
export interface ChatSyncResponse {
  /** 大模型生成的最终答案 */
  answer: string;
  /** 本次会话唯一标识 */
  session_id: string;
  /** 引用的知识库片段来源列表 */
  sources: ChatSource[];
  /** 本轮检索命中的知识库片段数量 */
  retrieval_count: number;
}

/**
 * 知识库引用来源（后端 _build_sources 返回结构）
 */
export interface ChatSource {
  /** 来源序号（从 1 开始） */
  index: number;
  /** 来源文档唯一标识 */
  doc_id: string;
  /** 来源文档原始文件名 */
  filename: string;
  /** 知识库片段正文（同步接口截取前 200 字符，sources 事件为完整内容） */
  content: string;
}

// ============================================================================
// 流式问答（SSE）接口类型定义
// ============================================================================

/**
 * 流式问答请求参数
 */
export interface StreamChatParams {
  /** 用户问题文本 */
  question: string;
  /** 会话唯一标识（可选） */
  session_id?: string;
}

// ---- SSE 各类事件的数据结构（与后端 SSE 事件生成器完全对齐） ----

/**
 * retrieval 事件数据 — 知识库检索完成通知
 *
 * 对应后端: event: "retrieval" → { retrieval_count, sources }
 */
export interface RetrievalEventData {
  /** 检索命中片段数量 */
  retrieval_count: number;
  /** 检索来源摘要列表 */
  sources: ChatSource[];
}

/**
 * token 事件数据 — LLM 逐 token 增量输出
 *
 * 对应后端: event: "token" → { token }
 */
export interface TokenEventData {
  /** 当前增量 token 文本 */
  token: string;
}

/**
 * final 事件数据 — 流式完成后的最终完整答案
 *
 * 对应后端: event: "final" → { answer, session_id, sources }
 */
export interface FinalEventData {
  /** 完整答案文本 */
  answer: string;
  /** 会话唯一标识 */
  session_id: string;
  /** 引用来源列表 */
  sources: ChatSource[];
}

/**
 * sources 事件数据 — 溯源来源列表（含完整片段内容）
 *
 * 对应后端: event: "sources" → { sources }
 */
export interface SourcesEventData {
  /** 引用来源列表（完整片段内容，供前端溯源展示） */
  sources: ChatSource[];
}

/**
 * error 事件数据 — 流式异常终止
 *
 * 对应后端: event: "error" → { error }
 */
export interface ErrorEventData {
  /** 错误描述信息 */
  error: string;
}

/**
 * SSE 事件负载联合类型（按 event 字段区分的所有可能数据格式）
 */
export type StreamEventData =
  | RetrievalEventData
  | TokenEventData
  | FinalEventData
  | SourcesEventData
  | ErrorEventData
  | Record<string, unknown>;

/**
 * SSE 事件结构（与 text/event-stream 标准对齐）
 */
export interface StreamEvent {
  /** SSE 事件类型：retrieval | token | final | sources | done | error */
  event: string;
  /** 事件携带的 JSON 数据 */
  data: StreamEventData;
}

/**
 * 流式问答回调集合
 */
export interface StreamChatCallbacks {
  /** 接收到 SSE 事件时的回调，逐 event 返回结构化数据 */
  onMessage: (event: StreamEvent) => void;
  /** 连接异常时的回调 */
  onError?: (error: Error) => void;
  /** 流式传输完成（已接收 done 事件且 reader 关闭）时的回调 */
  onComplete?: (sessionId: string) => void;
  /** 溯源来源列表就绪（event: sources 解析完成）时的回调，携带完整来源信息 */
  onSources?: (sources: ChatSource[]) => void;
}

// ============================================================================
// 会话管理类型（兼容旧调用方）
// ============================================================================

/**
 * 对话会话
 */
export interface Conversation {
  /** 会话唯一标识 */
  id: string;
  /** 会话标题 */
  title: string;
  /** 创建时间 */
  createdAt: string;
  /** 最后一条消息预览 */
  lastMessage?: string;
}

/**
 * 对话消息（会话视角）
 */
export interface Message {
  /** 消息唯一标识 */
  id: string;
  /** 所属会话 ID */
  conversationId: string;
  /** 角色：user | assistant */
  role: 'user' | 'assistant';
  /** 消息文本内容 */
  content: string;
  /** 消息时间戳 */
  timestamp: string;
  /** 知识库引用来源列表（流式问答回填） */
  sources?: ChatSource[];
  /** 检索命中数量（流式问答回填） */
  retrievalCount?: number;
}

/**
 * 发送消息请求参数
 */
export interface SendMessageParams {
  /** 会话 ID（可选，不传则创建新会话） */
  conversationId?: string;
  /** 用户问题文本 */
  content: string;
}

/**
 * 对话消息列表查询参数
 */
export interface MessageListParams {
  /** 会话 ID */
  conversationId: string;
  /** 页码 */
  page: number;
  /** 每页条数 */
  pageSize: number;
}

// ============================================================================
// 统一响应解包
// ============================================================================

/**
 * 后端统一响应格式：{ code: number, message: string, data: T }
 * Axios 响应拦截器已剥离外层 AxiosResponse，返回 response.data 即此结构。
 * 本函数进一步解包 data 字段，若 code 异常则抛出错误。
 */
function unwrap<T>(res: unknown): T {
  if (res && typeof res === 'object' && 'code' in res) {
    const body = res as Record<string, unknown>;
    if (body.code === 0 || body.code === 200) {
      return body.data as T;
    }
    throw new Error(String(body.message || '请求失败'));
  }
  // 兼容非标准格式：直接返回
  return res as T;
}

// ============================================================================
// 对话模块接口
// ============================================================================

const chatApi = {
  // ==========================================================================
  // 会话管理
  // ==========================================================================

  /**
   * 创建新会话
   * @param title 会话标题
   * @returns 新创建的会话
   */
  async createConversation(title?: string): Promise<Conversation> {
    const res = await request.post('/chat/conversations', { title });
    return unwrap<Conversation>(res);
  },

  /**
   * 获取会话列表
   * @returns 会话列表
   */
  async getConversationList(): Promise<Conversation[]> {
    const res = await request.get('/chat/conversations');
    return unwrap<Conversation[]>(res);
  },

  /**
   * 删除会话
   * @param id 会话 ID
   */
  async deleteConversation(id: string): Promise<void> {
    const res = await request.delete(`/chat/conversations/${id}`);
    return unwrap<void>(res);
  },

  /**
   * 获取会话历史消息
   * @param params 查询参数
   * @returns 消息列表
   */
  async getMessages(params: MessageListParams): Promise<Message[]> {
    const res = await request.get(
      `/chat/conversations/${params.conversationId}/messages`,
      { params: { page: params.page, pageSize: params.pageSize } },
    );
    return unwrap<Message[]>(res);
  },

  /**
   * 发送消息（Alias，兼容旧调用方式）
   *
   * 实际流式逻辑请使用 streamChat。
   * 本方法仅维护接口完整性，内部委托给 streamChat 需由调用方自行处理。
   */
  sendMessage(_params: SendMessageParams): Promise<AbortController> {
    throw new Error('请使用 streamChat 进行流式调用');
  },

  /**
   * 停止 AI 生成
   * @param conversationId 会话 ID
   */
  async stopGeneration(conversationId: string): Promise<void> {
    const res = await request.post(`/chat/conversations/${conversationId}/stop`);
    return unwrap<void>(res);
  },

  // ==========================================================================
  // 问答核心接口
  // ==========================================================================

  /**
   * 同步问答
   *
   * POST /api/chat — 向 RAG + DeepSeek 链路提交问题并同步等待完整答案返回。
   * 支持多轮对话上下文，通过 chat_history 字段维护会话状态。
   *
   * 后端处理流程:
   *   1. 知识库语义检索（VectorService，Top3 召回）
   *   2. 组装系统提示词 + 知识库上下文 + 多轮历史 + 当前问题
   *   3. 调用 ChatDeepSeek 生成答案
   *   4. 审计留痕 → 统一响应返回
   *
   * @param params 请求参数（question / session_id / chat_history）
   * @returns 完整问答响应（answer / session_id / sources / retrieval_count）
   */
  async chatSync(params: ChatSyncParams): Promise<ChatSyncResponse> {
    const res = await request.post('/chat', {
      question: params.question,
      session_id: params.session_id,
      chat_history: params.chat_history,
    });
    return unwrap<ChatSyncResponse>(res);
  },

  /**
   * SSE 流式问答
   *
   * GET /api/chat/stream — 基于原生 fetch 实现标准 SSE 流式请求。
   * 自动注入 Bearer 令牌，逐行解析 text/event-stream 格式的响应数据，
   * 通过 onMessage 回调实时返回结构化事件，onError / onComplete 处理异常与结束。
   *
   * SSE 事件类型（与后端 SSE 事件生成器完全对齐）:
   *   - retrieval   → 知识库检索完成 { retrieval_count, sources }
   *   - token       → LLM 逐 token 增量输出 { token }
   *   - final       → 最终完整答案 { answer, session_id, sources }
   *   - sources     → 溯源来源列表 { sources }（含完整片段内容）
   *   - done        → 流传输结束标记 data: [DONE]
   *   - error       → 异常终止 { error }
   *
   * @param params    请求参数（question / session_id）
   * @param callbacks 回调集合（onMessage / onError / onComplete）
   * @returns AbortController 用于中断流式输出
   */
  streamChat(params: StreamChatParams, callbacks: StreamChatCallbacks): AbortController {
    const controller = new AbortController();
    const token = localStorage.getItem('token');

    // 构造 SSE 流式请求 URL
    // 通过 VITE_API_BASE_URL 统一拼接 API 路径前缀，适配所有环境
    const apiBase = import.meta.env.VITE_API_BASE_URL || '/api';
    const url = new URL(`${apiBase}/chat/stream`, window.location.origin);
    url.searchParams.set('question', params.question);
    if (params.session_id) {
      url.searchParams.set('session_id', params.session_id);
    }

    // 发起原生 fetch 请求（异步执行，不阻塞 AbortController 返回）
    fetch(url.toString(), {
      method: 'GET',
      headers: {
        Authorization: token ? `Bearer ${token}` : '',
      },
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }

        const reader = response.body?.getReader();
        if (!reader) {
          throw new Error('浏览器不支持 ReadableStream');
        }

        const decoder = new TextDecoder();
        let buffer = '';
        let currentEventType = 'message';
        let finalSessionId = '';
        let completed = false; // 防止 onComplete 重复调用

        // 安全触发 onComplete（最多调用一次）
        const safeComplete = () => {
          if (!completed) {
            completed = true;
            callbacks.onComplete?.(finalSessionId);
          }
        };

        try {
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            // 增量解码
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            // 最后一行可能不完整，保留到下次处理
            buffer = lines.pop() || '';

            for (const line of lines) {
              // 空行 = SSE 事件分隔符，重置事件类型
              if (line === '') {
                currentEventType = 'message';
                continue;
              }

              // 注释行（以冒号开头）→ 跳过（SSE 标准 keep-alive）
              if (line.startsWith(':')) {
                continue;
              }

              // event 字段 → 更新当前事件类型
              if (line.startsWith('event: ')) {
                currentEventType = line.slice(7).trim();
                continue;
              }

              // data 字段 → 解析 JSON 并触发回调
              if (line.startsWith('data: ')) {
                const jsonStr = line.slice(6);

                // done 事件：data: [DONE]（非 JSON，流结束标记）
                if (currentEventType === 'done' && jsonStr === '[DONE]') {
                  safeComplete();
                  continue;
                }

                try {
                  const parsed = JSON.parse(jsonStr);

                  // 触发 onMessage 回调，传递结构化事件数据
                  callbacks.onMessage({ event: currentEventType, data: parsed });

                  // 独立触发 sources 回调（供调用方直接获取完整来源列表）
                  if (currentEventType === 'sources' && parsed.sources) {
                    callbacks.onSources?.(parsed.sources);
                  }

                  // 记录 final 事件中的 session_id，供 onComplete 使用
                  if (currentEventType === 'final' && parsed.session_id) {
                    finalSessionId = parsed.session_id;
                  }
                } catch {
                  // JSON 解析失败时跳过，不中断流
                }
                continue;
              }

              // id / retry 等其他 SSE 字段 → 忽略
            }
          }

          // Stream 自然结束（reader done），兜底触发完成回调
          safeComplete();
        } catch (err: unknown) {
          // reader 读取中断（通常由 abort 触发）
          const error = err as Error | undefined;
          if (error?.name !== 'AbortError') {
            callbacks.onError?.(error ?? new Error(String(err)));
          }
        }
      })
      .catch((err: Error) => {
        // fetch 层面异常（网络中断、abort 等，不视为错误）
        if (err.name !== 'AbortError') {
          callbacks.onError?.(err);
        }
      });

    return controller;
  },
};

export default chatApi;
