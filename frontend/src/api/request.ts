import axios, { AxiosInstance, AxiosResponse, InternalAxiosRequestConfig } from 'axios';
import { message } from 'antd';
import { BusinessError } from '@/types/common';

// ============================================================================
// 重复请求拦截 —— 相同请求 pending 时取消前一次重复提交
// ============================================================================

/** 存储 pending 状态的请求映射：唯一标识 → AbortController */
const pendingRequests = new Map<string, AbortController>();

/**
 * 生成请求唯一标识
 *
 * 按 method + url + params + data 组合为唯一 key，
 * 确保仅当请求方法、路径、参数完全一致时才视为重复。
 */
function generateRequestKey(config: InternalAxiosRequestConfig): string {
  const { method, url, params, data, headers } = config;
  // FormData 无法 JSON 序列化，跳过上传请求的去重（由浏览器控制并发）
  if (data instanceof FormData) {
    return `${method}&${url}&${JSON.stringify(params)}&upload_${Date.now()}`;
  }
  return [method, url, JSON.stringify(params), JSON.stringify(data)].join('&');
}

/**
 * 添加 pending 请求
 *
 * 若检测到相同请求已处于 pending 状态，则取消前一次请求，
 * 并用新的 AbortController 替换，确保只有最新的请求生效。
 */
function addPending(config: InternalAxiosRequestConfig): void {
  const key = generateRequestKey(config);
  if (pendingRequests.has(key)) {
    pendingRequests.get(key)!.abort();
  }
  const controller = new AbortController();
  // eslint-disable-next-line no-param-reassign
  config.signal = controller.signal;
  pendingRequests.set(key, controller);
}

/**
 * 移除 pending 请求（请求完成 / 异常时调用）
 */
function removePending(config: InternalAxiosRequestConfig): void {
  const key = generateRequestKey(config);
  pendingRequests.delete(key);
}

// ============================================================================
// 401 防重复跳转
// ============================================================================

/** 标记是否正在执行登录页跳转，避免多个 401 响应同时触发重复跳转 */
let isRedirecting = false;

// ============================================================================
// 创建 Axios 实例
// ============================================================================

/**
 * 创建 Axios 实例
 *
 * baseURL 由环境变量 VITE_API_BASE_URL 控制，开发 / 生产环境均使用 /api 前缀，
 * 通过 Vite proxy（开发）或 Nginx 反向代理（生产）转发至后端。
 */
const request: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 120000,
});

// ============================================================================
// 请求拦截器
// ============================================================================

/**
 * 请求拦截器
 *
 * - 自动附加 Authorization token
 * - 重复请求拦截：相同请求 pending 时取消前一次提交
 */
request.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    // ── 重复请求拦截 ──
    addPending(config);

    // ── 附加 Token ──
    const token = localStorage.getItem('token');
    if (token && token !== 'undefined' && token !== 'null') {
      config.headers.Authorization = `Bearer ${token}`;
    }

    return config;
  },
  (error) => {
    return Promise.reject(error);
  },
);

// ============================================================================
// 响应拦截器
// ============================================================================

/**
 * 响应拦截器
 *
 * - 请求完成（成功/失败）后移除 pending 记录
 * - 统一处理业务错误码，弹出 Message 提示
 * - 401 → 清空 token 并跳转登录页（防重复跳转）
 * - 403 / 500 → 统一友好提示
 * - 网络异常 / 超时 → 友好提示，不暴露原始报错
 * - 响应数据解包（提取 data 字段）
 */
request.interceptors.response.use(
  // ==========================================================================
  // 成功回调 —— HTTP 2xx
  // ==========================================================================
  (response: AxiosResponse) => {
    removePending(response.config);

    const body = response.data;

    // ── 统一处理业务错误码 ──
    // 后端统一响应格式：{ code: number, message: string, data: T }
    // code === 0 或 code === 200 视为业务成功，其余为业务异常
    if (body && typeof body === 'object' && 'code' in body) {
      if (body.code !== 0 && body.code !== 200) {
        const errorMsg = body.message || '请求失败';
        message.error(errorMsg);

        // 构造业务错误实例，避免调用方再次弹窗
        return Promise.reject(new BusinessError(errorMsg));
      }
    }

    // 正常响应：统一剥离外层 AxiosResponse，返回 response.data
    return body;
  },

  // ==========================================================================
  // 失败回调 —— HTTP 非 2xx / 网络异常 / 超时
  // ==========================================================================
  (error) => {
    if (error.config) {
      removePending(error.config);
    }

    // 若错误已在成功回调中处理（业务错误），直接透传，不重复弹窗
    if (error instanceof BusinessError) {
      return Promise.reject(error);
    }

    // ── 区分错误类型，提供友好提示 ──

    if (error.response) {
      // 服务器返回了非 2xx 响应
      const { status } = error.response;

      switch (status) {
        case 401: {
          // 未授权：清空 token 并跳转登录页（防重复跳转）
          if (!isRedirecting) {
            isRedirecting = true;
            localStorage.removeItem('token');
            localStorage.removeItem('userRole');
            localStorage.removeItem('username');
            message.error('登录已过期，请重新登录');
            // 使用 replace 避免 history 堆叠
            window.location.replace('/login');
          }
          break;
        }

        case 403:
          message.error('权限不足，请联系管理员');
          break;

        case 404:
          message.error('请求的资源不存在');
          break;

        case 500:
          message.error('服务器异常，请稍后重试');
          break;

        case 502:
        case 503:
        case 504:
          message.error('服务暂时不可用，请稍后重试');
          break;

        default:
          message.error(
            error.response.data?.message || `请求失败 (${status})`,
          );
          break;
      }
    } else if (error.code === 'ECONNABORTED') {
      // 请求超时
      message.error('请求超时，请稍后重试');
    } else if (error.code === 'ERR_CANCELED') {
      // 请求被取消（由重复请求拦截器触发），静默处理，不弹窗
      // 注意：需要区别于其他取消场景，此处仅记录日志
      console.warn('[Request Canceled] 重复请求已被取消:', error.message);
    } else if (!error.response) {
      // 无 response 且非超时/取消 → 网络异常
      message.error('网络连接异常，请检查网络后重试');
    } else {
      // 其余未知错误
      message.error('请求异常，请稍后重试');
    }

    return Promise.reject(error);
  },
);

export default request;
