import request from './request';

// ============================================================================
// RAG 配置类型定义（与后端 RAGConfigState / config_to_dict 对齐）
// ============================================================================

/**
 * RAG 全局配置项
 *
 * 对应后端: backend/app/api/config_state.py → config_to_dict()
 */
export interface RAGConfig {
  /** 召回数量（1-50） */
  top_k: number;
  /** 相似度阈值（0.0-1.0） */
  similarity_threshold: number;
  /** 大模型生成温度（0.0-2.0） */
  temperature: number;
  /** 系统提示词模板（需包含 {context} 占位符） */
  system_prompt: string;
}

/**
 * RAG 配置更新请求（所有字段可选，仅更新传入的非空字段）
 *
 * 对应后端: backend/app/api/config.py → ConfigUpdateRequest
 */
export interface RAGConfigUpdate {
  /** 召回数量（1-50） */
  top_k?: number;
  /** 相似度阈值（0.0-1.0） */
  similarity_threshold?: number;
  /** 大模型生成温度（0.0-2.0） */
  temperature?: number;
  /** 系统提示词模板（1-5000 字符，需包含 {context} 占位符） */
  system_prompt?: string;
}

// ============================================================================
// 统一响应解包
// ============================================================================

function unwrap<T>(res: unknown): T {
  if (res && typeof res === 'object' && 'code' in res) {
    const body = res as Record<string, unknown>;
    if (body.code === 0 || body.code === 200) {
      return body.data as T;
    }
    throw new Error(String(body.message || '请求失败'));
  }
  return res as T;
}

// ============================================================================
// 配置模块接口
// ============================================================================

const configApi = {
  /**
   * 查询当前 RAG 全局配置
   *
   * GET /api/config — 返回内存中当前生效的 RAG 配置项。
   * 需要登录（user 及以上角色）。
   *
   * @returns 当前 RAG 配置（top_k / similarity_threshold / temperature / system_prompt）
   */
  async getConfig(): Promise<RAGConfig> {
    const res = await request.get('/config');
    return unwrap<RAGConfig>(res);
  },

  /**
   * 更新 RAG 全局配置
   *
   * PUT /api/config — 接收部分或全部配置项，更新内存中的全局 RAG 配置。
   * 仅传入的字段会被更新，未传入的字段保持不变。
   * 需要 admin 角色。
   *
   * @param params 待更新的配置项（所有字段可选）
   * @returns 更新后的完整配置
   */
  async updateConfig(params: RAGConfigUpdate): Promise<RAGConfig> {
    const res = await request.put('/config', params);
    return unwrap<RAGConfig>(res);
  },
};

export default configApi;
