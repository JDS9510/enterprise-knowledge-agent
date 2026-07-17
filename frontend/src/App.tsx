import { RouterProvider } from 'react-router-dom';
import { ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import router from './router';
import ErrorBoundary from './components/ErrorBoundary';

// ============================================================================
// 全局主题令牌配置
// ============================================================================

/**
 * Ant Design 5 ConfigProvider 全局主题配置
 *
 * 基于企业级中后台设计规范：
 * - 主色调 #1677ff（Ant Design 5 默认蓝）
 * - 统一圆角 6px（组件）/ 8px（容器）
 * - 统一阴影规范
 * - 字体层级：标题 16-24px / 正文 14px / 辅助 12px
 */
const themeConfig = {
  token: {
    // ── 主色调 ──
    colorPrimary: '#1677ff',

    // ── 圆角规范 ──
    borderRadius: 6,          // 通用组件圆角（按钮、输入框、选择器等）
    borderRadiusLG: 8,        // 大容器圆角（卡片、弹窗）
    borderRadiusSM: 4,        // 小元素圆角（标签、徽标）

    // ── 字体层级 ──
    fontSize: 14,             // 正文基准字号
    fontSizeLG: 16,           // 大号正文（卡片标题、表格头）
    fontSizeSM: 12,           // 辅助文字（提示、标签）
    fontSizeHeading1: 24,     // 一级标题
    fontSizeHeading2: 20,     // 二级标题
    fontSizeHeading3: 18,     // 三级标题
    fontSizeHeading4: 16,     // 四级标题
    fontFamily: `-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue',
    Arial, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif`,

    // ── 行高 ──
    lineHeight: 1.5714,       // 正文行高（14 * 1.5714 ≈ 22px）

    // ── 间距基准 ──
    paddingXS: 8,             // 极小间距
    paddingSM: 12,            // 小间距
    padding: 16,              // 中等间距
    paddingMD: 20,            // 中-大间距
    paddingLG: 24,            // 大间距
    marginXS: 8,
    marginSM: 12,
    margin: 16,
    marginMD: 20,
    marginLG: 24,

    // ── 阴影规范 ──
    boxShadow: '0 1px 2px 0 rgba(0, 0, 0, 0.03), 0 1px 6px -1px rgba(0, 0, 0, 0.02), 0 2px 4px 0 rgba(0, 0, 0, 0.02)',
    boxShadowSecondary: '0 6px 16px 0 rgba(0, 0, 0, 0.08), 0 3px 6px -4px rgba(0, 0, 0, 0.05), 0 9px 28px 8px rgba(0, 0, 0, 0.03)',

    // ── 颜色语义 ──
    colorSuccess: '#52c41a',
    colorWarning: '#faad14',
    colorError: '#ff4d4f',
    colorInfo: '#1677ff',

    // ── 中性色 ──
    colorText: '#262626',
    colorTextSecondary: '#8c8c8c',
    colorTextTertiary: '#bfbfbf',
    colorBorder: '#e8e8e8',
    colorBgContainer: '#ffffff',
    colorBgLayout: '#f5f5f5',
  },
  components: {
    // ── 按钮 ──
    Button: {
      borderRadius: 6,
      controlHeight: 36,
      controlHeightLG: 40,
      controlHeightSM: 28,
      paddingContentHorizontal: 16,
    },
    // ── 输入框 ──
    Input: {
      borderRadius: 6,
      controlHeight: 36,
      controlHeightLG: 40,
      controlHeightSM: 28,
    },
    // ── 表格 ──
    Table: {
      borderRadius: 8,
      headerBg: '#fafafa',
      headerColor: '#262626',
      rowHoverBg: '#f0f5ff',
      cellPaddingBlock: 12,
      cellPaddingInline: 16,
    },
    // ── 卡片 ──
    Card: {
      borderRadiusLG: 8,
      paddingLG: 24,
      boxShadow: '0 1px 3px 0 rgba(0, 0, 0, 0.04), 0 1px 2px -1px rgba(0, 0, 0, 0.03)',
    },
    // ── 弹窗 ──
    Modal: {
      borderRadiusLG: 8,
      titleFontSize: 16,
    },
    // ── 菜单 ──
    Menu: {
      itemBorderRadius: 6,
      itemMarginInline: 8,
      itemMarginBlock: 2,
      iconSize: 18,
      collapsedIconSize: 18,
      darkItemBg: 'transparent',
      darkItemSelectedBg: '#1677ff',
      darkItemHoverBg: 'rgba(255, 255, 255, 0.08)',
      darkItemColor: 'rgba(255, 255, 255, 0.75)',
      darkItemSelectedColor: '#ffffff',
    },
    // ── 面包屑 ──
    Breadcrumb: {
      fontSize: 14,
      lastItemColor: '#262626',
      linkColor: '#8c8c8c',
      separatorColor: '#bfbfbf',
    },
    // ── 布局 ──
    Layout: {
      bodyBg: '#f5f5f5',
      headerBg: '#ffffff',
      siderBg: '#001529',
    },
  },
};

// ============================================================================
// 组件
// ============================================================================

/**
 * 应用根组件
 *
 * 通过 ConfigProvider 注入全局主题配置，覆盖 Ant Design 默认设计令牌。
 * 使用 RouterProvider 注入路由配置，将页面渲染交由 react-router-dom 管理。
 */
function App() {
  return (
    <ErrorBoundary>
      <ConfigProvider theme={themeConfig} locale={zhCN}>
        <RouterProvider router={router} />
      </ConfigProvider>
    </ErrorBoundary>
  );
}

export default App;
