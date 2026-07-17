import { useEffect, useState } from 'react';
import { Form, Input, Button, Typography, message, Divider } from 'antd';
import { UserOutlined, LockOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import authApi, { LoginParams } from '../../api/auth';
import { BusinessError } from '../../types/common';

const { Title, Text } = Typography;

// ============================================================================
// 类型定义
// ============================================================================

/**
 * 后端登录接口的实际返回结构
 *
 * 后端 success() 返回 { code: 200, message: "success", data: { access_token, ... } }，
 * Axios 响应拦截器剥离 HTTP 层后返回 response.data 即此结构。
 */
interface LoginResponseBody {
  code: number;
  message: string;
  data: {
    access_token: string;
    token_type?: string;
    expires_in?: number;
    role?: string;
  };
}

// ============================================================================
// 样式常量
// ============================================================================

/** 全屏背景：低饱和度渐变 */
const WRAPPER_STYLE: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'center',
  alignItems: 'center',
  minHeight: '100vh',
  background:
    'linear-gradient(160deg, #f0f5ff 0%, #e6f4ff 30%, #f5f5f5 60%, #fafafa 100%)',
  position: 'relative',
  overflow: 'hidden',
};

/** 背景装饰圆 */
const DECORATION_STYLE: React.CSSProperties = {
  position: 'absolute',
  borderRadius: '50%',
  opacity: 0.06,
  pointerEvents: 'none',
};

/** 卡片：大圆角 + 柔和投影 + hover 上浮 */
const CARD_STYLE: React.CSSProperties = {
  width: 420,
  borderRadius: 12,
  padding: '40px 36px',
  background: '#fff',
  boxShadow:
    '0 4px 24px 0 rgba(0, 0, 0, 0.06), 0 1px 4px 0 rgba(0, 0, 0, 0.04)',
  transition: 'transform 0.3s ease, box-shadow 0.3s ease',
  position: 'relative',
  zIndex: 1,
};

/** 页脚文案 */
const FOOTER_STYLE: React.CSSProperties = {
  textAlign: 'center',
  color: '#bfbfbf',
  fontSize: 12,
  marginTop: 24,
};

// ============================================================================
// 组件
// ============================================================================

/**
 * 登录页面组件
 *
 * 基于 Ant Design Form 组件，实现企业级登录体验：
 * - 低饱和度渐变背景 + 装饰元素，提升视觉质感
 * - 卡片大圆角 + 柔和阴影 + hover 上浮微动效
 * - 标题与副标题层级分明，字号字重区分明显
 * - 输入框聚焦效果统一，按钮加载动画与 hover 效果
 * - 底部账号提示浅灰色小字，排版整齐不突兀
 * - 已登录用户自动跳转首页
 */
function Login() {
  const navigate = useNavigate();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);

  // 卡片 hover 上浮状态
  const [cardHovered, setCardHovered] = useState(false);

  // 已登录用户直接跳转首页
  useEffect(() => {
    const token = localStorage.getItem('token');
    if (token && token !== 'undefined' && token !== 'null') {
      navigate('/chat', { replace: true });
    }
  }, [navigate]);

  /**
   * 表单提交处理
   */
  const handleFinish = async (values: LoginParams) => {
    setLoading(true);
    try {
      // Axios 响应拦截器已剥离 HTTP 层，返回 response.data（即后端 JSON body）
      const result = await authApi.login(values) as unknown as LoginResponseBody;

      const token = result?.data?.access_token;
      if (!token) {
        throw new Error('登录响应中未包含有效令牌');
      }

      localStorage.setItem('token', token);
      localStorage.setItem('userRole', result.data.role || '');
      localStorage.setItem('username', values.username || '');

      navigate('/chat', { replace: true });
    } catch (error: unknown) {
      // 业务错误已在请求拦截器中统一弹窗，避免重复提示
      if (error instanceof BusinessError) return;
      const errorMessage =
        error instanceof Error ? error.message : '登录失败，请检查用户名和密码';
      message.error(errorMessage);
    } finally {
      setLoading(false);
    }
  };

  // ==========================================================================
  // 渲染
  // ==========================================================================

  return (
    <div style={WRAPPER_STYLE}>
      {/* ── 背景装饰元素 ── */}
      <div
        style={{
          ...DECORATION_STYLE,
          width: 500,
          height: 500,
          background: '#1677ff',
          top: -120,
          right: -120,
        }}
      />
      <div
        style={{
          ...DECORATION_STYLE,
          width: 360,
          height: 360,
          background: '#1677ff',
          bottom: -80,
          left: -60,
        }}
      />

      {/* ── 登录卡片 ── */}
      <div
        style={{
          ...CARD_STYLE,
          transform: cardHovered ? 'translateY(-2px)' : 'translateY(0)',
          boxShadow: cardHovered
            ? '0 8px 32px 0 rgba(0, 0, 0, 0.08), 0 2px 8px 0 rgba(0, 0, 0, 0.04)'
            : CARD_STYLE.boxShadow,
        }}
        onMouseEnter={() => setCardHovered(true)}
        onMouseLeave={() => setCardHovered(false)}
      >
        {/* ── 标题区 ── */}
        <div style={{ textAlign: 'center', marginBottom: 36 }}>
          {/* Logo 图标 */}
          <div
            style={{
              width: 52,
              height: 52,
              borderRadius: 12,
              background: 'linear-gradient(135deg, #1677ff 0%, #4096ff 100%)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              margin: '0 auto 16px',
              boxShadow: '0 4px 12px 0 rgba(22, 119, 255, 0.25)',
            }}
          >
            <svg
              width="28"
              height="28"
              viewBox="0 0 24 24"
              fill="none"
              stroke="#fff"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
              <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
              <line x1="8" y1="7" x2="16" y2="7" />
              <line x1="8" y1="11" x2="14" y2="11" />
            </svg>
          </div>

          <Title
            level={3}
            style={{
              marginBottom: 8,
              fontWeight: 600,
              letterSpacing: 0.5,
            }}
          >
            企业知识库管理系统
          </Title>
          <Text
            type="secondary"
            style={{
              fontSize: 14,
              color: '#8c8c8c',
            }}
          >
            基于 AI 的智能知识管理与问答平台
          </Text>
        </div>

        {/* ── 登录表单 ── */}
        <Form
          form={form}
          name="login"
          autoComplete="off"
          onFinish={handleFinish}
          size="large"
          style={{ marginTop: 8 }}
        >
          <Form.Item
            name="username"
            rules={[
              { required: true, message: '请输入用户名' },
            ]}
          >
            <Input
              prefix={<UserOutlined style={{ color: '#bfbfbf' }} />}
              placeholder="请输入用户名"
              style={{
                borderRadius: 8,
                height: 44,
              }}
            />
          </Form.Item>

          <Form.Item
            name="password"
            rules={[
              { required: true, message: '请输入密码' },
            ]}
            style={{ marginBottom: 28 }}
          >
            <Input.Password
              prefix={<LockOutlined style={{ color: '#bfbfbf' }} />}
              placeholder="请输入密码"
              style={{
                borderRadius: 8,
                height: 44,
              }}
            />
          </Form.Item>

          <Form.Item style={{ marginBottom: 0 }}>
            <Button
              type="primary"
              htmlType="submit"
              block
              loading={loading}
              style={{
                height: 44,
                borderRadius: 8,
                fontSize: 15,
                fontWeight: 500,
                letterSpacing: 1,
                boxShadow:
                  '0 2px 8px 0 rgba(22, 119, 255, 0.25)',
              }}
            >
              {loading ? '登录中…' : '登 录'}
            </Button>
          </Form.Item>
        </Form>

        {/* ── 底部提示 ── */}
        <div style={FOOTER_STYLE}>
          <Divider
            style={{ margin: '20px 0 12px' }}
            plain
          >
            <Text style={{ fontSize: 12, color: '#d9d9d9' }}>
              提示
            </Text>
          </Divider>
          <Text style={{ fontSize: 12, color: '#bfbfbf' }}>
            初始账号请联系系统管理员获取
          </Text>
        </div>
      </div>
    </div>
  );
}

export default Login;
