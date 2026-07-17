// ============================================================================
// 共享类型定义
//
// 项目级通用类型、错误类型、响应包装类型等集中管理。
// ============================================================================

// ============================================================================
// 业务错误
// ============================================================================

/**
 * 业务错误类
 *
 * 在请求拦截器中统一抛出，携带 __businessNotified 标记，
 * 供视图层 catch 块判断是否已在拦截器中弹窗，避免重复 Message 提示。
 */
export class BusinessError extends Error {
  /** 标记是否已在拦截器中弹出过 Message 提示 */
  readonly __businessNotified = true;

  constructor(message: string) {
    super(message);
    this.name = 'BusinessError';
    // 确保 instanceof 在跨帧场景下正常工作
    Object.setPrototypeOf(this, BusinessError.prototype);
  }
}

// ============================================================================
// 后端统一响应格式
// ============================================================================

/**
 * 后端统一响应包装
 *
 * 对应 backend/app/common/response.py
 *   - success()          → { code: 200, message: "success", data: T }
 *   - paginated_response → { code: 0,   message: "success", data: { items, total, page, page_size } }
 *   - error()            → { code: 4xx/5xx, message: string, data: null }
 */
export interface ApiResponse<T = unknown> {
  /** 业务状态码：0 或 200 表示成功，其余为异常 */
  code: number;
  /** 提示信息 */
  message: string;
  /** 业务数据 */
  data: T;
}

// ============================================================================
// 分页通用类型
// ============================================================================

/**
 * 分页查询通用参数
 */
export interface PaginationParams {
  /** 页码（从 1 开始） */
  page?: number;
  /** 每页条数 */
  page_size?: number;
}

/**
 * 分页响应 data 字段
 */
export interface PaginatedData<T> {
  /** 当前页数据列表 */
  items: T[];
  /** 符合查询条件的总记录数 */
  total: number;
  /** 当前页码 */
  page: number;
  /** 每页条数 */
  page_size: number;
}

// ============================================================================
// 流式事件类型（可复用的 SSE 事件联合类型）
// ============================================================================

/**
 * 未知结构的 SSE 事件数据（用于未预定义的 event 类型）
 * 替代 any，提供类型安全的同时保留灵活性
 */
export type UnknownEventData = Record<string, unknown>;
