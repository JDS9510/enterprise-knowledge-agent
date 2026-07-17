import request from './request';

// ============================================================================
// 类型定义
// ============================================================================

/**
 * 审计日志操作类型常量
 *
 * 与后端 AuditLogEntry.operation_type 对齐，用于筛选下拉框。
 */
export const AUDIT_OPERATION_TYPES = [
  'CREATE',
  'READ',
  'UPDATE',
  'DELETE',
  'LOGIN',
  'LOGOUT',
  'EXPORT',
  'UPLOAD',
  'DOWNLOAD',
] as const;

/** 审计日志操作类型联合类型 */
export type AuditOperationType = (typeof AUDIT_OPERATION_TYPES)[number];

/**
 * 审计日志记录（与后端 AuditLogItem Pydantic 模型字段完全对齐）
 *
 * 对应后端: backend/app/api/audit.py → class AuditLogItem(BaseModel)
 */
export interface AuditLogItem {
  /** 日志唯一标识 */
  log_id: string;
  /** 操作人用户标识 */
  user_id: string;
  /** 操作人用户名 */
  username: string;
  /** 操作类型（CREATE / READ / UPDATE / DELETE / LOGIN / EXPORT 等） */
  operation_type: string;
  /** 操作内容摘要 */
  operation_content: string;
  /** 目标资源类型 */
  resource_type: string;
  /** 目标资源标识 */
  resource_id: string;
  /** 请求来源 IP */
  request_ip: string;
  /** 操作时的用户角色 */
  role: string;
  /** 操作时间（ISO 8601） */
  operation_time: string | null;
  /** 操作结果（SUCCESS / FAILURE） */
  status: string;
}

/**
 * 审计日志查询参数（与后端 GET /logs 查询参数完全对齐）
 *
 * 对应后端: backend/app/api/audit.py → query_audit_logs() 函数签名
 */
export interface AuditLogListParams {
  /** 页码（从 1 开始，默认 1） */
  page: number;
  /** 每页条数（1-200，默认 20） */
  page_size: number;
  /** 按用户名模糊筛选 */
  username?: string;
  /** 按用户 ID 精确筛选 */
  user_id?: string;
  /** 按操作类型筛选（CREATE / READ / UPDATE / DELETE / LOGIN 等） */
  operation_type?: string;
  /** 按目标资源类型筛选 */
  resource_type?: string;
  /** 按目标资源 ID 筛选 */
  resource_id?: string;
  /** 按操作状态筛选（SUCCESS / FAILURE） */
  status?: string;
  /** 操作时间起始（ISO 8601，如 2024-01-01T00:00:00） */
  start_time?: string;
  /** 操作时间截止（ISO 8601，如 2024-01-01T23:59:59） */
  end_time?: string;
  /** 是否按时间倒序排列（默认 true） */
  sort_desc?: boolean;
}

/**
 * 审计日志分页响应 data 字段
 *
 * 对应后端: backend/app/common/response.py → paginated_response()
 *   data: { items, total, page, page_size }
 */
export interface AuditLogListResult {
  /** 当前页日志列表 */
  items: AuditLogItem[];
  /** 符合查询条件的总记录数 */
  total: number;
  /** 当前页码 */
  page: number;
  /** 每页条数 */
  page_size: number;
}

// ============================================================================
// 统一响应解包
// ============================================================================

/**
 * 后端统一响应格式：{ code: number, message: string, data: T }
 *
 * Axios 响应拦截器已剥离外层 AxiosResponse，返回 response.data 即此结构。
 * 本函数进一步解包 data 字段，若 code 异常则抛出错误。
 *
 * 对应后端 response.py：
 *   - success() → { code: 200, message: "success", data: ... }
 *   - paginated_response() → { code: 0, message: "success", data: { items, total, page, page_size } }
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
// 审计日志模块接口
// ============================================================================

const auditApi = {
  /**
   * 分页条件查询审计日志
   *
   * GET /api/audit/logs — 按用户名、操作类型、资源类型、时间范围、状态等
   * 多维度组合筛选，分页返回审计日志列表。后端要求 admin 角色。
   *
   * 后端处理流程:
   *   1. require_admin 依赖注入校验 admin 权限
   *   2. 解析时间参数（ISO 8601 格式校验）
   *   3. 组装 AuditLogQuery 查询条件
   *   4. 调用 AuditLogService.query_logs() 执行查询
   *   5. 若提供 username 参数，应用层二次筛选 + 本地分页
   *   6. 将 AuditLogEntry 列表转换为 AuditLogItem 响应模型
   *   7. 组装分页响应
   *
   * @param params 查询参数（page / page_size / username / operation_type /
   *               resource_type / resource_id / status / start_time / end_time / sort_desc）
   * @returns     分页日志数据（items + total + page + page_size）
   */
  async getAuditLogs(params: AuditLogListParams): Promise<AuditLogListResult> {
    const res = await request.get('/audit/logs', {
      params: {
        page: params.page,
        page_size: params.page_size,
        username: params.username || undefined,
        user_id: params.user_id || undefined,
        operation_type: params.operation_type || undefined,
        resource_type: params.resource_type || undefined,
        resource_id: params.resource_id || undefined,
        status: params.status || undefined,
        start_time: params.start_time || undefined,
        end_time: params.end_time || undefined,
        sort_desc: params.sort_desc,
      },
    });
    return unwrap<AuditLogListResult>(res);
  },
};

export default auditApi;
