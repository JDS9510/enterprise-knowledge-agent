import { useState, useEffect, useCallback } from 'react';
import {
  Table,
  Typography,
  Form,
  Input,
  Button,
  Space,
  DatePicker,
  Select,
  Result,
  Spin,
  Tag,
  message,
} from 'antd';
import { SearchOutlined, ReloadOutlined, LockOutlined } from '@ant-design/icons';
import type { ColumnsType, TablePaginationConfig } from 'antd/es/table';
import type { Dayjs } from 'dayjs';
import auditApi, { AUDIT_OPERATION_TYPES } from '../../api/audit';
import type { AuditLogItem, AuditLogListParams } from '../../api/audit';
import { BusinessError } from '../../types/common';

const { Title } = Typography;
const { RangePicker } = DatePicker;

// ============================================================================
// 操作类型 → Tag 颜色映射
// ============================================================================

/**
 * 根据操作类型文本返回对应的 Tag 颜色
 * - 上传 → green（绿色）
 * - 提问/问答/查询 → blue（蓝色）
 * - 删除 → red（红色）
 * - 登录 → cyan（青色）
 * - 其他 → default（灰色）
 */
function getOperationTypeColor(type: string): string {
  if (!type) return 'default';
  if (type.includes('上传')) return 'green';
  if (type.includes('提问') || type.includes('问答') || type.includes('查询')) return 'blue';
  if (type.includes('删除')) return 'red';
  if (type.includes('登录')) return 'cyan';
  if (type.includes('修改') || type.includes('更新')) return 'orange';
  return 'default';
}

// ============================================================================
// 表格列定义（严格按需求：日志ID、操作人、操作类型、操作内容、操作时间、IP地址）
// ============================================================================

const columns: ColumnsType<AuditLogItem> = [
  {
    title: '日志 ID',
    dataIndex: 'log_id',
    key: 'log_id',
    width: 150,
    ellipsis: true,
  },
  {
    title: '操作人',
    dataIndex: 'username',
    key: 'username',
    width: 120,
  },
  {
    title: '操作类型',
    dataIndex: 'operation_type',
    key: 'operation_type',
    width: 120,
    render: (type: string) => (
      <Tag color={getOperationTypeColor(type)}>{type || '-'}</Tag>
    ),
  },
  {
    title: '操作内容',
    dataIndex: 'operation_content',
    key: 'operation_content',
    ellipsis: true,
  },
  {
    title: '操作时间',
    dataIndex: 'operation_time',
    key: 'operation_time',
    width: 180,
    defaultSortOrder: 'descend',
    sorter: (a, b) => {
      if (!a.operation_time) return 1;
      if (!b.operation_time) return -1;
      return a.operation_time.localeCompare(b.operation_time);
    },
  },
  {
    title: 'IP 地址',
    dataIndex: 'request_ip',
    key: 'request_ip',
    width: 150,
    render: (ip: string) => ip || '-',
  },
];

// ============================================================================
// 默认分页配置
// ============================================================================

const DEFAULT_PAGE_SIZE = 10;

// ============================================================================
// 权限状态枚举
// ============================================================================

type AuthStatus = 'checking' | 'authorized' | 'forbidden';

// ============================================================================
// 样式常量
// ============================================================================

const FILTER_FORM_STYLE: React.CSSProperties = {
  marginBottom: 20,
  padding: '20px 24px 4px',
  background: '#fafafa',
  borderRadius: 8,
  border: '1px solid #f0f0f0',
};

// ============================================================================
// 组件
// ============================================================================

/**
 * 审计日志页面组件
 *
 * 基于 Ant Design 组件实现标准中后台列表页：
 *   - 页面级 admin 角色权限校验，与后端 require_admin 依赖注入完全匹配
 *   - 顶部筛选区：操作人输入框、操作类型下拉选择、时间范围选择器、查询/重置按钮
 *   - 主体表格区：日志 ID、操作人、操作类型（彩色 Tag）、操作内容、操作时间、IP 地址
 *   - 按操作时间倒序排列，分页展示（默认每页 10 条），查询/翻页自动刷新
 *   - 所有操作通过 message 组件反馈
 */
function Audit() {
  // ---- 权限状态 ----
  const [authStatus, setAuthStatus] = useState<AuthStatus>('checking');

  // ---- 表格数据状态 ----
  const [data, setData] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);

  // ---- 筛选表单实例 ----
  const [form] = Form.useForm();

  // ==========================================================================
  // 权限校验：从 localStorage 读取登录时存入的 userRole，仅 admin 角色可访问
  // ==========================================================================

  useEffect(() => {
    const userRole = localStorage.getItem('userRole');
    if (userRole === 'admin') {
      setAuthStatus('authorized');
    } else {
      setAuthStatus('forbidden');
    }
  }, []);

  // ---- 构建查询参数 ----
  const buildParams = useCallback(
    (overridePage?: number, overridePageSize?: number): AuditLogListParams => {
      const formValues = form.getFieldsValue();
      const params: AuditLogListParams = {
        page: overridePage ?? page,
        page_size: overridePageSize ?? pageSize,
        sort_desc: true, // 按操作时间倒序排列
      };

      // 操作人筛选
      if (formValues.username?.trim()) {
        params.username = formValues.username.trim();
      }

      // 操作类型下拉选择
      if (formValues.operation_type) {
        params.operation_type = formValues.operation_type;
      }

      // 时间范围筛选：RangePicker 值为 [Dayjs, Dayjs] 元组
      const timeRange: [Dayjs, Dayjs] | null = formValues.timeRange ?? null;
      if (timeRange && timeRange[0] && timeRange[1]) {
        params.start_time = timeRange[0].toISOString();
        params.end_time = timeRange[1].toISOString();
      }

      return params;
    },
    [form, page, pageSize],
  );

  // ---- 加载日志列表 ----
  const fetchData = useCallback(
    async (overridePage?: number, overridePageSize?: number) => {
      setLoading(true);
      try {
        const params = buildParams(overridePage, overridePageSize);
        const result = await auditApi.getAuditLogs(params);
        setData(result.items);
        setTotal(result.total);
        // 同步分页状态
        if (overridePage !== undefined) setPage(overridePage);
        if (overridePageSize !== undefined) setPageSize(overridePageSize);
      } catch (error: unknown) {
        // 业务错误已在请求拦截器中统一弹窗，避免重复提示
        if (error instanceof BusinessError) return;
        const errMsg =
          error instanceof Error ? error.message : '查询审计日志失败';
        message.error(errMsg);
      } finally {
        setLoading(false);
      }
    },
    [buildParams],
  );

  // ---- 权限校验通过后自动加载首页数据 ----
  useEffect(() => {
    if (authStatus === 'authorized') {
      fetchData(1, DEFAULT_PAGE_SIZE);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authStatus]);

  // ---- 查询按钮 ----
  const handleSearch = useCallback(() => {
    fetchData(1, pageSize);
  }, [fetchData, pageSize]);

  // ---- 重置按钮 ----
  const handleReset = useCallback(() => {
    form.resetFields();
    fetchData(1, DEFAULT_PAGE_SIZE);
  }, [form, fetchData]);

  // ---- 分页变化 ----
  const handleTableChange = useCallback(
    (pagination: TablePaginationConfig) => {
      const newPage = pagination.current ?? 1;
      const newPageSize = pagination.pageSize ?? DEFAULT_PAGE_SIZE;
      fetchData(newPage, newPageSize);
    },
    [fetchData],
  );

  // ==========================================================================
  // 权限校验中 → 加载状态
  // ==========================================================================

  if (authStatus === 'checking') {
    return (
      <div
        style={{
          display: 'flex',
          justifyContent: 'center',
          alignItems: 'center',
          minHeight: 360,
        }}
      >
        <Spin size="large" tip="验证权限中…">
          <div style={{ padding: 80 }} />
        </Spin>
      </div>
    );
  }

  // ==========================================================================
  // 无权限 → 403 禁止访问提示（与后端 require_admin 权限逻辑完全匹配）
  // ==========================================================================

  if (authStatus === 'forbidden') {
    return (
      <div
        style={{
          display: 'flex',
          justifyContent: 'center',
          alignItems: 'center',
          minHeight: 400,
        }}
      >
        <Result
          status="403"
          icon={
            <div
              style={{
                width: 80,
                height: 80,
                borderRadius: '50%',
                background: 'linear-gradient(135deg, #fff2f0 0%, #fff1f0 100%)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                margin: '0 auto',
              }}
            >
              <LockOutlined style={{ fontSize: 36, color: '#ff4d4f', opacity: 0.8 }} />
            </div>
          }
          title={
            <Title level={4} style={{ color: '#262626', marginBottom: 8 }}>
              无权限访问
            </Title>
          }
          subTitle={
            <span style={{ color: '#8c8c8c', fontSize: 14, lineHeight: 1.8 }}>
              审计日志页面仅限管理员角色访问
              <br />
              如需访问，请联系系统管理员申请 admin 权限
            </span>
          }
        />
      </div>
    );
  }

  // ==========================================================================
  // admin 角色 → 完整审计日志页面
  // ==========================================================================

  return (
    <>
      <Title level={4} style={{ marginBottom: 20 }}>
        审计日志
      </Title>

      {/* ================================================================ */}
      {/* 顶部：筛选条件区域                                                */}
      {/* ================================================================ */}
      <Form
        form={form}
        layout="inline"
        style={FILTER_FORM_STYLE}
      >
        <Form.Item name="username" label="操作人" style={{ marginBottom: 16 }}>
          <Input
            placeholder="请输入用户名"
            allowClear
            prefix={<SearchOutlined style={{ color: '#bfbfbf' }} />}
            style={{ width: 180, borderRadius: 6 }}
          />
        </Form.Item>

        <Form.Item name="operation_type" label="操作类型" style={{ marginBottom: 16 }}>
          <Select
            placeholder="选择操作类型"
            allowClear
            style={{ width: 160, borderRadius: 6 }}
            options={AUDIT_OPERATION_TYPES.map((type) => ({
              label: type,
              value: type,
            }))}
          />
        </Form.Item>

        <Form.Item name="timeRange" label="时间范围" style={{ marginBottom: 16 }}>
          <RangePicker
            showTime
            format="YYYY-MM-DD HH:mm:ss"
            placeholder={['开始时间', '结束时间']}
            style={{ borderRadius: 6 }}
          />
        </Form.Item>

        <Form.Item style={{ marginBottom: 16 }}>
          <Space size={12}>
            <Button
              type="primary"
              icon={<SearchOutlined />}
              onClick={handleSearch}
              loading={loading}
              style={{ borderRadius: 6, fontWeight: 500 }}
            >
              查询
            </Button>
            <Button
              icon={<ReloadOutlined />}
              onClick={handleReset}
              style={{ borderRadius: 6 }}
            >
              重置
            </Button>
          </Space>
        </Form.Item>
      </Form>

      {/* ================================================================ */}
      {/* 主体：审计日志表格（按操作时间倒序）                               */}
      {/* ================================================================ */}
      <Table<AuditLogItem>
        rowKey="log_id"
        columns={columns}
        dataSource={data}
        loading={loading}
        locale={{ emptyText: '暂无审计日志' }}
        onChange={handleTableChange}
        pagination={{
          current: page,
          pageSize: pageSize,
          total: total,
          showSizeChanger: true,
          showQuickJumper: true,
          pageSizeOptions: ['10', '20', '50', '100'],
          showTotal: (total: number) => `共 ${total} 条`,
        }}
        scroll={{ x: 960 }}
        size="middle"
      />
    </>
  );
}

export default Audit;
