import { createBrowserRouter, Navigate, useLocation } from 'react-router-dom';

import Layout from '../components/Layout';
import Login from '../views/Login';
import Knowledge from '../views/Knowledge';
import Chat from '../views/Chat';
import Audit from '../views/Audit';

// ============================================================================
// 路由守卫
// ============================================================================

/**
 * 路由鉴权守卫组件
 *
 * - 无 token（或 token 为无效值 "undefined"/"null"）时，重定向至 /login
 * - 有有效 token 时，正常渲染子路由
 * - 登录页 /login 为公开路由，不经过此守卫
 */
function AuthGuard({ children }: { children: React.ReactNode }) {
  const location = useLocation();
  const token = localStorage.getItem('token');

  if (!token || token === 'undefined' || token === 'null') {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  return <>{children}</>;
}

// ============================================================================
// 路由配置
// ============================================================================

/**
 * 应用路由配置（react-router-dom v6.4+ Data Router）
 *
 * 路由表：
 *   /login        登录页（独立路由，无全局布局，公开访问）
 *   /              根路径默认重定向至 /chat
 *   /chat         智能问答（需登录，包裹在 Layout 布局内）
 *   /knowledge    知识库管理（需登录，包裹在 Layout 布局内）
 *   /audit        审计日志（需登录，包裹在 Layout 布局内）
 */
const router = createBrowserRouter([
  // --------------------------------------------------------------------------
  // 登录页（独立路由，无 Layout 包裹）
  // --------------------------------------------------------------------------
  {
    path: '/login',
    element: <Login />,
  },

  // --------------------------------------------------------------------------
  // 业务路由（Layout 布局包裹 + AuthGuard 权限校验）
  // --------------------------------------------------------------------------
  {
    path: '/',
    element: (
      <AuthGuard>
        <Layout />
      </AuthGuard>
    ),
    children: [
      // 根路径 → 默认重定向至智能问答
      {
        index: true,
        element: <Navigate to="/chat" replace />,
      },
      // 智能问答
      {
        path: 'chat',
        element: <Chat />,
      },
      // 知识库管理
      {
        path: 'knowledge',
        element: <Knowledge />,
      },
      // 审计日志
      {
        path: 'audit',
        element: <Audit />,
      },
    ],
  },
]);

export default router;
