import { useState, useEffect, useCallback, useMemo } from 'react';
import { Layout as AntLayout, Menu, Avatar, Dropdown, Typography, Breadcrumb } from 'antd';
import {
  BookOutlined,
  MessageOutlined,
  AuditOutlined,
  UserOutlined,
  LogoutOutlined,
  DownOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
} from '@ant-design/icons';
import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import type { MenuProps } from 'antd';
import authApi from '../../api/auth';

const { Header, Sider, Content } = AntLayout;
const { Text } = Typography;

// ============================================================================
// 侧边导航菜单项配置
// ============================================================================

interface MenuItemConfig {
  key: string;
  icon: React.ReactNode;
  label: string;
}

const menuItems: MenuItemConfig[] = [
  {
    key: '/chat',
    icon: <MessageOutlined />,
    label: '智能问答',
  },
  {
    key: '/knowledge',
    icon: <BookOutlined />,
    label: '知识库管理',
  },
  {
    key: '/audit',
    icon: <AuditOutlined />,
    label: '审计日志',
  },
];

// ============================================================================
// 路由 → 面包屑名称映射
// ============================================================================

const breadcrumbNameMap: Record<string, string> = {
  '/chat': '智能问答',
  '/knowledge': '知识库管理',
  '/audit': '审计日志',
};

// ============================================================================
// 侧边栏宽度常量
// ============================================================================

const SIDER_WIDTH = 240;
const SIDER_COLLAPSED_WIDTH = 64;

// ============================================================================
// 组件
// ============================================================================

/**
 * 全局布局组件
 *
 * 基于 Ant Design Layout 组件，包含四部分：
 *   - 左侧侧边栏（Sider）：可折叠，折叠后仅显示图标，菜单项带图标与文字对齐，
 *     高亮态使用主题色，hover 效果柔和
 *   - 顶部头部栏（Header）：左侧面包屑导航（自动同步当前路由），
 *     右侧用户信息区（头像 + 用户名 + 下拉箭头），下拉菜单样式规范
 *   - 主内容区（Content）：白色卡片容器带柔和阴影，背景浅灰色，通过 <Outlet /> 承载业务页面
 *   - 整体适配不同屏幕宽度，无横向滚动条与布局偏移
 */
function Layout() {
  const navigate = useNavigate();
  const location = useLocation();

  // ---- 侧边栏折叠状态 ----
  const [collapsed, setCollapsed] = useState(false);

  // ---- 用户信息状态 ----
  const [username, setUsername] = useState<string>('');
  const [userRole, setUserRole] = useState<string>('');

  // ---- 组件挂载时获取当前用户信息 ----
  useEffect(() => {
    authApi
      .getUserInfo()
      .then((res: any) => {
        // 响应拦截器返回 {code, message, data: {user_id, username, role}}
        const userInfo = res.data || res;
        setUsername(userInfo.username);
        setUserRole(userInfo.role || '');
        // 同步到 localStorage（用于 Audit 页面等需要角色的组件）
        localStorage.setItem('userRole', userInfo.role || '');
      })
      .catch(() => {
        // 获取用户信息失败（如未登录），静默处理
        setUsername('');
        setUserRole('');
      });
  }, []);

  // ---- 菜单点击 → 路由跳转 ----
  const handleMenuClick: MenuProps['onClick'] = useCallback(
    (info: { key: string }) => {
      navigate(info.key);
    },
    [navigate],
  );

  // ---- 退出登录 ----
  const handleLogout = useCallback(() => {
    // 调用服务端注销接口（fire-and-forget，不阻塞页面跳转）
    authApi.logout().catch(() => {});
    // 清空 localStorage 中的 token 与用户信息
    localStorage.removeItem('token');
    localStorage.removeItem('userInfo');
    localStorage.removeItem('userRole');
    localStorage.removeItem('username');
    navigate('/login', { replace: true });
  }, [navigate]);

  // ---- 用户下拉菜单 ----
  const userMenuItems: MenuProps['items'] = [
    {
      key: 'logout',
      icon: <LogoutOutlined />,
      label: '退出登录',
      danger: true,
    },
  ];

  const handleUserMenuClick: MenuProps['onClick'] = useCallback(
    (info: { key: string }) => {
      if (info.key === 'logout') {
        handleLogout();
      }
    },
    [handleLogout],
  );

  // ---- 当前路由对应菜单选中 key ----
  const selectedKeys = useMemo(() => [location.pathname], [location.pathname]);

  // ---- 面包屑路径生成 ----
  const breadcrumbItems = useMemo(() => {
    const items = [
      {
        title: (
          <span style={{ cursor: 'default' }}>
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="currentColor"
              style={{ marginRight: 4, verticalAlign: -2 }}
            >
              <path d="M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z" />
            </svg>
            首页
          </span>
        ),
        key: 'home',
      },
    ];

    const pageName = breadcrumbNameMap[location.pathname];
    if (pageName) {
      items.push({
        title: <span style={{ fontWeight: 500 }}>{pageName}</span>,
        key: location.pathname,
      });
    }

    return items;
  }, [location.pathname]);

  // ---- 按角色过滤菜单项：审计日志仅 admin 可见 ----
  const visibleMenuItems = useMemo(() => {
    return menuItems.filter((item) => {
      if (item.key === '/audit') {
        return userRole === 'admin';
      }
      return true;
    });
  }, [userRole]);

  // ---- 构建 Ant Design Menu 的 items 格式 ----
  const antMenuItems: MenuProps['items'] = visibleMenuItems.map((item) => ({
    key: item.key,
    icon: item.icon,
    label: item.label,
  }));

  // ---- 侧边栏 Logo 区域 ----
  const siderLogo = (
    <div
      style={{
        height: 64,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        borderBottom: '1px solid rgba(255,255,255,0.08)',
        transition: 'all 0.2s ease',
        overflow: 'hidden',
        whiteSpace: 'nowrap',
      }}
    >
      {collapsed ? (
        <BookOutlined style={{ fontSize: 22, color: '#fff' }} />
      ) : (
        <Text
          style={{
            color: '#fff',
            fontSize: 18,
            fontWeight: 600,
            letterSpacing: 1,
          }}
        >
          企业知识库
        </Text>
      )}
    </div>
  );

  // ==========================================================================
  // 渲染
  // ==========================================================================

  return (
    <AntLayout style={{ minHeight: '100vh' }}>
      {/* ================================================================ */}
      {/* 左侧：可折叠侧边导航栏                                            */}
      {/* ================================================================ */}
      <Sider
        width={SIDER_WIDTH}
        collapsedWidth={SIDER_COLLAPSED_WIDTH}
        collapsible
        collapsed={collapsed}
        onCollapse={(value) => setCollapsed(value)}
        trigger={null}
        theme="dark"
        style={{
          overflow: 'hidden',
          boxShadow: '2px 0 8px 0 rgba(0, 0, 0, 0.06)',
          zIndex: 10,
        }}
        breakpoint="lg"
        onBreakpoint={(broken) => {
          // 小屏自动折叠，大屏恢复
          if (broken) {
            setCollapsed(true);
          }
        }}
      >
        {/* Logo / 标题区域 */}
        {siderLogo}

        {/* 导航菜单 */}
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={selectedKeys}
          items={antMenuItems}
          onClick={handleMenuClick}
          style={{
            borderInlineEnd: 'none',
            marginTop: 8,
          }}
        />

        {/* 底部折叠/展开按钮 */}
        <div
          style={{
            position: 'absolute',
            bottom: 0,
            left: 0,
            right: 0,
            height: 48,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            borderTop: '1px solid rgba(255,255,255,0.08)',
            cursor: 'pointer',
            color: 'rgba(255,255,255,0.55)',
            transition: 'all 0.2s ease',
            userSelect: 'none',
          }}
          onClick={() => setCollapsed(!collapsed)}
          onMouseEnter={(e) => {
            e.currentTarget.style.color = 'rgba(255,255,255,0.85)';
            e.currentTarget.style.background = 'rgba(255,255,255,0.06)';
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.color = 'rgba(255,255,255,0.55)';
            e.currentTarget.style.background = 'transparent';
          }}
        >
          {collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
        </div>
      </Sider>

      {/* ================================================================ */}
      {/* 右侧：头部 + 内容                                                  */}
      {/* ================================================================ */}
      <AntLayout>
        {/* ============================================================ */}
        {/* 顶部头部栏                                                     */}
        {/* ============================================================ */}
        <Header
          style={{
            background: '#fff',
            padding: '0 24px',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            height: 56,
            lineHeight: '56px',
            borderBottom: '1px solid #f0f0f0',
            boxShadow: '0 1px 3px 0 rgba(0, 0, 0, 0.03)',
            zIndex: 9,
            position: 'sticky',
            top: 0,
          }}
        >
          {/* 左侧：侧边栏折叠按钮 + 面包屑导航 */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            {/* 折叠/展开按钮 */}
            <div
              style={{
                fontSize: 18,
                color: '#595959',
                cursor: 'pointer',
                width: 32,
                height: 32,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                borderRadius: 6,
                transition: 'all 0.2s ease',
                flexShrink: 0,
              }}
              onClick={() => setCollapsed(!collapsed)}
              onMouseEnter={(e) => {
                e.currentTarget.style.background = '#f0f0f0';
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.background = 'transparent';
              }}
            >
              {collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            </div>

            {/* 面包屑导航 */}
            <Breadcrumb
              items={breadcrumbItems}
              style={{ lineHeight: 1 }}
            />
          </div>

          {/* 右侧：用户信息区 */}
          <div style={{ display: 'flex', alignItems: 'center' }}>
            <Dropdown
              menu={{ items: userMenuItems, onClick: handleUserMenuClick }}
              placement="bottomRight"
              trigger={['click']}
            >
              <div
                style={{
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  padding: '4px 12px',
                  borderRadius: 6,
                  transition: 'all 0.2s ease',
                  lineHeight: 'normal',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = '#f5f5f5';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = 'transparent';
                }}
              >
                <Avatar
                  icon={<UserOutlined />}
                  size={32}
                  style={{
                    backgroundColor: '#1677ff',
                    flexShrink: 0,
                  }}
                />
                <span
                  style={{
                    fontSize: 14,
                    color: '#262626',
                    fontWeight: 500,
                    maxWidth: 120,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {username || '用户'}
                </span>
                <DownOutlined
                  style={{
                    fontSize: 10,
                    color: '#8c8c8c',
                    transition: 'transform 0.2s ease',
                  }}
                />
              </div>
            </Dropdown>
          </div>
        </Header>

        {/* ============================================================ */}
        {/* 主内容区：白色卡片容器内承载业务页面                              */}
        {/* ============================================================ */}
        <Content
          style={{
            margin: 24,
            minHeight: 280,
          }}
        >
          {/* 白色卡片容器，带柔和阴影 */}
          <div
            style={{
              background: '#fff',
              borderRadius: 8,
              padding: 24,
              minHeight: 'calc(100vh - 56px - 48px)',
              boxShadow:
                '0 1px 3px 0 rgba(0, 0, 0, 0.04), 0 1px 2px -1px rgba(0, 0, 0, 0.03)',
            }}
          >
            <Outlet />
          </div>
        </Content>
      </AntLayout>
    </AntLayout>
  );
}

export default Layout;
