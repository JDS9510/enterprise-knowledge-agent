import request from './request';

// ============================================================================
// 类型定义
// ============================================================================

/**
 * 登录请求参数
 */
export interface LoginParams {
  /** 用户名 */
  username: string;
  /** 密码 */
  password: string;
}

/**
 * 登录响应数据
 *
 * 注意：Axios 响应拦截器已剥离 HTTP 包装层，
 * 实际返回值为后端 response.data 的内容。
 */
export interface LoginResult {
  /** JWT 访问令牌 */
  accessToken: string;
  /** 令牌类型 */
  tokenType: string;
  /** 过期时间（秒） */
  expiresIn: number;
}

/**
 * 用户信息
 */
export interface UserInfo {
  /** 用户唯一标识 */
  id: string;
  /** 用户名 */
  username: string;
  /** 角色 */
  role: string;
  /** 头像地址 */
  avatar?: string;
}

// ============================================================================
// 类型辅助：Axios 响应拦截器返回 response.data，而非 AxiosResponse<T>
// 使用 as unknown as 桥接类型以反映运行时实际行为
// ============================================================================

/**
 * 认证模块接口
 *
 * 所有方法均经过 Axios 响应拦截器处理：
 * - HTTP 2xx → 返回 response.data（已剥离 AxiosResponse 包装）
 * - 业务异常 → 抛出 BusinessError（已统一弹窗）
 * - HTTP 异常 / 网络错误 → 抛出 Error（已统一弹窗）
 */
const authApi = {
  /**
   * 用户登录
   * @param params 登录凭据
   * @returns 登录结果（含 token）
   */
  login(params: LoginParams): Promise<LoginResult> {
    return request.post<LoginResult>('/auth/login', params) as unknown as Promise<LoginResult>;
  },

  /**
   * 退出登录
   */
  logout(): Promise<void> {
    return request.post<void>('/auth/logout') as unknown as Promise<void>;
  },

  /**
   * 获取当前登录用户信息
   * @returns 用户信息
   */
  getUserInfo(): Promise<UserInfo> {
    return request.get<UserInfo>('/auth/user/info') as unknown as Promise<UserInfo>;
  },

  /**
   * 刷新访问令牌
   * @returns 新的令牌信息
   */
  refreshToken(): Promise<LoginResult> {
    return request.post<LoginResult>('/auth/refresh') as unknown as Promise<LoginResult>;
  },
};

export default authApi;
