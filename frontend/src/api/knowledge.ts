import request from './request';

// ============================================================================
// 类型定义 —— 严格对齐后端知识库接口的请求参数与响应数据结构
// ============================================================================

/** 通用 API 响应包装（后端 response.py success() / error() 返回格式） */
interface ApiResponse<T = unknown> {
  code: number;
  message: string;
  data: T;
}

/**
 * 知识库文档记录（对应后端 ChromaDB metadata）
 */
export interface DocumentItem {
  /** 文档唯一标识 */
  doc_id: string;
  /** 原始文件名 */
  filename: string;
  /** 上传者用户名（对应后端 ChromaDB metadata.uploader） */
  uploader?: string;
  /** 文件类型（pdf / docx / markdown 等） */
  file_type?: string;
  /** 文件大小（字节） */
  file_size?: number;
  /** 文档分块数量 */
  chunk_count?: number;
  /** 上传时间（ISO 8601） */
  upload_time: string;
  /** 处理状态（processing / ready / failed） */
  status?: string;
  /** 文档内容摘要（前 200 字符） */
  summary?: string;
}

/**
 * 文档列表查询参数
 */
export interface DocumentListParams {
  /** 页码（从 1 开始，默认 1） */
  page?: number;
  /** 每页条数（默认 10，最大 200） */
  page_size?: number;
  /** 按文件名或内容模糊搜索（预留） */
  keyword?: string;
  /** 按文件类型筛选（预留） */
  file_type?: string;
  /** 按处理状态筛选（预留） */
  status?: string;
}

/**
 * 文档列表响应 data 字段（对应后端 /list 返回）
 *
 * 后端 success() 返回:
 *   { items, total, page, page_size }
 */
export interface DocumentListData {
  /** 当前页文档列表 */
  items: DocumentItem[];
  /** 符合查询条件的总记录数 */
  total: number;
  /** 当前页码 */
  page: number;
  /** 每页条数 */
  page_size: number;
}

/**
 * 上传响应 data 字段（严格对齐后端 /upload 实际返回）
 */
export interface UploadData {
  /** 入库后生成的文档唯一标识 */
  doc_id: string;
  /** 原始文件名 */
  filename: string;
  /** 文档解析后的分块数量 */
  chunk_count: number;
  /** 上传者用户名 */
  uploader: string;
  /** 上传时间（ISO 8601） */
  upload_time: string;
}

/**
 * 文档详情响应 data 字段（对应后端 GET /{doc_id} 返回）
 *
 * 后端 success() 返回:
 *   { doc_id, filename, uploader, upload_time, chunk_count }
 */
export interface DocumentDetailData {
  /** 文档唯一标识 */
  doc_id: string;
  /** 原始文件名 */
  filename: string;
  /** 上传者用户名 */
  uploader: string;
  /** 上传时间（ISO 8601） */
  upload_time: string;
  /** 文档解析后的分块数量 */
  chunk_count: number;
}

/**
 * 删除响应 data 字段（对应后端 /delete/{doc_id} 返回）
 */
export interface DeleteData {
  /** 被删除的文档 ID */
  deleted: string;
}

/**
 * 批量删除请求体（对应后端 POST /batch-delete）
 */
export interface BatchDeleteRequest {
  /** 待删除的文档 ID 列表 */
  doc_ids: string[];
}

/**
 * 批量删除单条失败明细
 */
export interface BatchDeleteFailedItem {
  /** 文档 ID */
  doc_id: string;
  /** 失败原因 */
  reason: string;
}

/**
 * 批量删除响应 data 字段（对应后端 POST /batch-delete 返回）
 *
 * 后端 success() 返回:
 *   { deleted, failed, total_requested }
 */
export interface BatchDeleteData {
  /** 成功删除的文档 ID 列表 */
  deleted: string[];
  /** 删除失败的文档及原因明细 */
  failed: BatchDeleteFailedItem[];
  /** 请求删除的文档总数 */
  total_requested: number;
}

// ============================================================================
// 内部工具：统一从响应中提取业务数据
// ============================================================================

/**
 * 检查后端响应 code 并提取 data 字段
 *
 * 后端 response.py：
 *   - success()  → { code: 200, message: "success", data: ... }
 *   - error()    → { code: 4xx/5xx, message: "...", data: null }
 *
 * code 为 200（success）或 0（success_response）时视为成功，返回 data；
 * 否则抛出带有后端 message 的错误，由调用方的 catch 块统一处理。
 */
function unwrap<T>(response: ApiResponse<T>): T {
  if (response.code === 200 || response.code === 0) {
    return response.data;
  }
  throw new Error(response.message || '请求失败');
}

// ============================================================================
// 接口实现
// ============================================================================

const knowledgeApi = {
  /**
   * 上传文档
   *
   * POST /api/knowledge/upload
   * Content-Type: multipart/form-data（由 Axios + FormData 自动设置）
   *
   * @param file       - 待上传的文件对象
   * @param onProgress - 上传进度回调（0-100）
   * @returns           上传结果（文档 ID、文件名、分块数、上传者、上传时间）
   */
  async uploadDocument(
    file: File,
    onProgress?: (percent: number) => void,
  ): Promise<UploadData> {
    const formData = new FormData();
    formData.append('file', file);
    const res = await request.post<ApiResponse<UploadData>>('/knowledge/upload', formData, {
      timeout: 300000,  // 上传超时 5 分钟（首次需下载嵌入模型，大文件需向量化）
      onUploadProgress: (progressEvent) => {
        if (onProgress && progressEvent.total) {
          const percent = Math.round((progressEvent.loaded * 100) / progressEvent.total);
          onProgress(percent);
        }
      },
    });
    return unwrap(res as unknown as ApiResponse<UploadData>);
  },

  /**
   * 获取文档列表（分页）
   *
   * GET /api/knowledge/list
   *
   * @param params - 查询参数（分页、筛选、搜索）
   * @returns      分页文档列表
   */
  async getDocumentList(params: DocumentListParams = {}): Promise<DocumentListData> {
    const res = await request.get<ApiResponse<DocumentListData>>('/knowledge/list', {
      params,
    });
    return unwrap(res as unknown as ApiResponse<DocumentListData>);
  },

  /**
   * 获取文档详情
   *
   * GET /api/knowledge/{id}
   *
   * @param id - 文档唯一标识
   * @returns   文档详情（元数据与分块数量）
   */
  async getDocumentDetail(id: string): Promise<DocumentDetailData> {
    const res = await request.get<ApiResponse<DocumentDetailData>>(
      `/knowledge/${encodeURIComponent(id)}`,
    );
    return unwrap(res as unknown as ApiResponse<DocumentDetailData>);
  },

  /**
   * 删除文档
   *
   * DELETE /api/knowledge/delete/{docId}
   *
   * @param docId - 待删除的文档唯一标识
   * @returns     删除结果（包含被删除的文档 ID）
   */
  async deleteDocument(docId: string): Promise<DeleteData> {
    const res = await request.delete<ApiResponse<DeleteData>>(
      `/knowledge/delete/${encodeURIComponent(docId)}`,
    );
    return unwrap(res as unknown as ApiResponse<DeleteData>);
  },

  /**
   * 批量删除文档
   *
   * POST /api/knowledge/batch-delete
   *
   * @param docIds - 待删除的文档 ID 列表
   * @returns      批量删除结果（成功/失败明细）
   */
  async batchDeleteDocument(docIds: string[]): Promise<BatchDeleteData> {
    const res = await request.post<ApiResponse<BatchDeleteData>>(
      '/knowledge/batch-delete',
      { doc_ids: docIds },
    );
    return unwrap(res as unknown as ApiResponse<BatchDeleteData>);
  },

  // --------------------------------------------------------------------------
  // 预留接口（后端尚未实现，后续扩展用）
  // --------------------------------------------------------------------------

  /**
   * 重新处理文档（预留）
   * POST /api/knowledge/{id}/reprocess
   */
  async reprocess(id: string): Promise<null> {
    const res = await request.post<ApiResponse<null>>(
      `/knowledge/${encodeURIComponent(id)}/reprocess`,
    );
    return unwrap(res as unknown as ApiResponse<null>);
  },
};

export default knowledgeApi;
