import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Button, Result, Typography } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';

const { Text, Paragraph } = Typography;

// ============================================================================
// 类型定义
// ============================================================================

export interface ErrorBoundaryProps {
  /** 子组件 */
  children: ReactNode;
  /** 降级 UI 的自定义标题 */
  fallbackTitle?: string;
  /** 降级 UI 的自定义副标题 */
  fallbackSubTitle?: string;
  /** 发生错误时的回调（用于上报监控） */
  onError?: (error: Error, errorInfo: ErrorInfo) => void;
}

interface ErrorBoundaryState {
  hasError: boolean;
  error: Error | null;
}

// ============================================================================
// 样式常量
// ============================================================================

const WRAPPER_STYLE: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'center',
  alignItems: 'center',
  minHeight: 360,
  padding: 40,
};

const ERROR_DETAIL_STYLE: React.CSSProperties = {
  maxWidth: 480,
  margin: '0 auto',
  padding: '12px 16px',
  background: '#fafafa',
  borderRadius: 6,
  border: '1px solid #f0f0f0',
  textAlign: 'left' as const,
};

// ============================================================================
// 组件
// ============================================================================

/**
 * 全局错误边界组件
 *
 * 当子组件树中发生未捕获的 JavaScript 错误时：
 * - 捕获错误，展示友好的降级 UI（而非白屏）
 * - 提供「重新加载」按钮，允许用户刷新页面恢复
 * - 支持自定义降级文案与错误回调（便于接入监控系统）
 *
 * 使用方式：
 *   <ErrorBoundary>
 *     <YourComponent />
 *   </ErrorBoundary>
 */
export default class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo): void {
    // 输出到控制台供开发调试
    console.error('[ErrorBoundary]', error.message, errorInfo.componentStack);
    // 调用外部错误回调（可用于接入前端监控）
    this.props.onError?.(error, errorInfo);
  }

  handleReload = (): void => {
    window.location.reload();
  };

  render(): ReactNode {
    if (this.state.hasError) {
      const title = this.props.fallbackTitle ?? '页面发生异常';
      const subTitle =
        this.props.fallbackSubTitle ??
        '请尝试刷新页面，或联系系统管理员获取帮助';

      return (
        <div style={WRAPPER_STYLE}>
          <Result
            status="error"
            title={
              <Text style={{ fontSize: 18, fontWeight: 600, color: '#262626' }}>
                {title}
              </Text>
            }
            subTitle={
              <Paragraph style={{ color: '#8c8c8c', marginBottom: 0 }}>
                {subTitle}
              </Paragraph>
            }
            extra={
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16 }}>
                <Button
                  type="primary"
                  icon={<ReloadOutlined />}
                  onClick={this.handleReload}
                  style={{
                    borderRadius: 6,
                    fontWeight: 500,
                    height: 40,
                    paddingInline: 24,
                  }}
                >
                  刷新页面
                </Button>

                {/* 仅开发环境展示错误详情，生产环境不暴露技术信息 */}
                {import.meta.env.DEV && this.state.error && (
                  <div style={ERROR_DETAIL_STYLE}>
                    <Text
                      style={{
                        fontSize: 12,
                        color: '#ff4d4f',
                        fontFamily: 'monospace',
                        wordBreak: 'break-all',
                      }}
                    >
                      {this.state.error.name}: {this.state.error.message}
                    </Text>
                  </div>
                )}
              </div>
            }
          />
        </div>
      );
    }

    return this.props.children;
  }
}
