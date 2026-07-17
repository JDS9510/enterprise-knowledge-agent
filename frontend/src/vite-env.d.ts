/// <reference types="vite/client" />

/**
 * 自定义环境变量类型声明
 *
 * 扩展 import.meta.env 的 TypeScript 类型，使 IDE 支持智能提示与类型校验。
 * 新增环境变量时需同步更新此接口定义。
 *
 * 安全提醒：所有 VITE_ 前缀变量会被打包进前端 JS 文件，浏览器可直接查看，
 * 切勿在此定义密钥、Token、数据库密码等敏感信息。
 */
interface ImportMetaEnv {
  /** API 基础路径，所有 API 请求统一拼接此前缀（由 Axios baseURL 使用） */
  readonly VITE_API_BASE_URL: string

  /** Vite 开发代理目标地址，指向后端实际监听地址（仅开发环境使用） */
  readonly VITE_API_TARGET?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
