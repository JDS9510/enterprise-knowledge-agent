import { useState, useEffect, useCallback } from 'react';
import {
  Upload,
  Button,
  Table,
  Typography,
  Popconfirm,
  message,
  Space,
  Tag,
  Progress,
  Tooltip,
} from 'antd';
import {
  DeleteOutlined,
  InboxOutlined,
  UploadOutlined,
  FileTextOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import type { UploadProps } from 'antd';
import type { RcFile } from 'antd/es/upload';

import knowledgeApi from '@/api/knowledge';
import type { DocumentItem } from '@/api/knowledge';
import { BusinessError } from '@/types/common';

// ============================================================================
// 常量
// ============================================================================

/** 允许上传的文件扩展名 */
const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.md', '.txt'];

/** 允许上传的 MIME 类型（用于 accept 属性） */
const ACCEPT_MIME = '.pdf,.docx,.md,.txt';

/** 最大文件大小 (MB) */
const MAX_FILE_SIZE_MB = 50;

/** 文件类型到颜色的映射（用于 Tag 展示） */
const FILE_TYPE_COLOR_MAP: Record<string, string> = {
  pdf: 'red',
  docx: 'blue',
  md: 'green',
  txt: 'default',
  markdown: 'green',
};

/** 获取当前用户角色（从 localStorage 读取，登录时由 Login 页面写入） */
function getUserRole(): string {
  try {
    return localStorage.getItem('userRole') || '';
  } catch {
    return '';
  }
}

/** 判断当前用户是否为管理员 */
function isAdminUser(): boolean {
  return getUserRole() === 'admin';
}

// ============================================================================
// 工具函数
// ============================================================================

/** 格式化 ISO 时间字符串为友好的展示格式 */
function formatTime(iso: string): string {
  if (!iso) return '-';
  try {
    return new Date(iso).toLocaleString('zh-CN', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

/** 获取文件扩展名（小写，含点号前缀） */
function getFileExtension(filename: string): string {
  const idx = filename.lastIndexOf('.');
  if (idx === -1) return '';
  return filename.substring(idx).toLowerCase();
}

// ============================================================================
// 样式常量
// ============================================================================

/** 空状态容器 */
const EMPTY_STATE_STYLE: React.CSSProperties = {
  padding: '60px 0',
  textAlign: 'center',
};

/** 空状态图标外圈 */
const EMPTY_ICON_WRAPPER_STYLE: React.CSSProperties = {
  width: 80,
  height: 80,
  borderRadius: '50%',
  background: 'linear-gradient(135deg, #f0f5ff 0%, #e6f4ff 100%)',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  margin: '0 auto 20px',
};

// ============================================================================
// 组件
// ============================================================================

/**
 * 知识库管理页面
 *
 * 功能：
 * - 拖拽 / 点击上传 PDF、DOCX、MD 格式文档
 * - 分页展示已入库文档列表（文档ID、文件名、上传人、上传时间）
 * - 单文档删除 + 批量删除（均需 Popconfirm 二次确认）
 * - 表格多选 Checkbox，选中后显示批量删除按钮
 * - 底部分页器对接后端分页接口
 * - 操作成功/失败统一 Message 提示，自动刷新列表
 * - 空状态图标引导，提示用户上传第一个文档
 */
function Knowledge() {
  // ---- 状态 ----
  const [dataSource, setDataSource] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadPercent, setUploadPercent] = useState<number>(0);
  const [pagination, setPagination] = useState({
    current: 1,
    pageSize: 10,
    total: 0,
  });
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);

  // ==========================================================================
  // 数据获取
  // ==========================================================================

  /**
   * 获取文档列表（分页）
   *
   * 对接后端 GET /list 分页接口，返回 page / page_size / items / total。
   */
  const fetchList = useCallback(
    async (page: number = pagination.current, pageSize: number = pagination.pageSize) => {
      setLoading(true);
      try {
        const data = await knowledgeApi.getDocumentList({ page, page_size: pageSize });
        setDataSource(data.items);
        setPagination({
          current: data.page ?? page,
          pageSize: data.page_size ?? pageSize,
          total: data.total,
        });
      } catch (err: unknown) {
        // 业务错误已在请求拦截器中统一弹窗，避免重复提示
        if (err instanceof BusinessError) return;
        const msg =
          err instanceof Error
            ? err.message
            : (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
              '获取文档列表失败，请检查网络连接';
        message.error(msg);
      } finally {
        setLoading(false);
      }
    },
    [pagination.current, pagination.pageSize],
  );

  /** 页面初始化时自动加载文档列表 */
  useEffect(() => {
    fetchList(1, pagination.pageSize);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ==========================================================================
  // 上传
  // ==========================================================================

  const uploadProps: UploadProps = {
    name: 'file',
    accept: ACCEPT_MIME,
    maxCount: 1,
    showUploadList: false,

    /** 上传前校验文件格式与大小 */
    beforeUpload: (file: RcFile): boolean | typeof Upload.LIST_IGNORE => {
      const ext = getFileExtension(file.name);
      if (!ext || !ALLOWED_EXTENSIONS.includes(ext)) {
        const supported = ALLOWED_EXTENSIONS.map(e => e.toUpperCase().replace('.', '')).join('、');
        message.error(`不支持的文件格式「${ext || '未知'}」，仅支持 ${supported} 格式`);
        return Upload.LIST_IGNORE;
      }
      // 文件大小校验（默认最大 50MB）
      const maxBytes = MAX_FILE_SIZE_MB * 1024 * 1024;
      if ((file as RcFile).size && (file as RcFile).size! > maxBytes) {
        message.error(`文件过大（${((file as RcFile).size! / 1024 / 1024).toFixed(1)}MB），最大允许 ${MAX_FILE_SIZE_MB}MB`);
        return Upload.LIST_IGNORE;
      }
      return true;
    },

    /** 自定义上传逻辑：调用 knowledgeApi.uploadDocument，含进度回调 */
    customRequest: async (options) => {
      const { file, onSuccess, onError } = options;
      setUploading(true);
      setUploadPercent(0);
      try {
        const data = await knowledgeApi.uploadDocument(
          file as RcFile,
          (percent) => setUploadPercent(percent),
        );
        setUploadPercent(100);
        message.success(`文档「${data.filename}」上传成功，共 ${data.chunk_count} 个分块`);
        fetchList(1, pagination.pageSize);
        onSuccess?.(data);
      } catch (err: unknown) {
        // 业务错误已在请求拦截器中统一弹窗，避免重复提示
        if (err instanceof BusinessError) return;
        const msg =
          err instanceof Error
            ? err.message
            : (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
              '上传失败，请重试';
        message.error(msg);
        onError?.(err as Error);
      } finally {
        setUploading(false);
        // 延迟重置进度，让用户看到 100% 完成态
        setTimeout(() => setUploadPercent(0), 800);
      }
    },
  };

  // ==========================================================================
  // 删除
  // ==========================================================================

  const handleDelete = async (docId: string) => {
    try {
      await knowledgeApi.deleteDocument(docId);
      message.success('文档删除成功');
      // 若当前页仅剩 1 条且非首页，删除后回退到上一页
      const targetPage =
        dataSource.length === 1 && pagination.current > 1
          ? pagination.current - 1
          : pagination.current;
      fetchList(targetPage, pagination.pageSize);
    } catch (err: unknown) {
      // 业务错误已在请求拦截器中统一弹窗，避免重复提示
      if (err instanceof BusinessError) return;
      const msg =
        err instanceof Error
          ? err.message
          : (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
            '删除失败，请重试';
      message.error(msg);
    }
  };

  // ==========================================================================
  // 批量删除
  // ==========================================================================

  const handleBatchDelete = async () => {
    if (selectedRowKeys.length === 0) return;

    const docIds = selectedRowKeys as string[];
    try {
      const result = await knowledgeApi.batchDeleteDocument(docIds);
      const successCount = result.deleted.length;
      const failCount = result.failed.length;

      if (failCount === 0) {
        message.success(`成功删除 ${successCount} 个文档`);
      } else if (successCount === 0) {
        message.error(`删除失败：${failCount} 个文档均未能删除`);
      } else {
        message.warning(
          `成功删除 ${successCount} 个文档，${failCount} 个失败：${result.failed.map((f) => f.reason).join('；')}`,
        );
      }

      setSelectedRowKeys([]);
      fetchList(1, pagination.pageSize);
    } catch (err: unknown) {
      // 业务错误已在请求拦截器中统一弹窗，避免重复提示
      if (err instanceof BusinessError) return;
      const msg =
        err instanceof Error
          ? err.message
          : (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
            '批量删除失败，请重试';
      message.error(msg);
    }
  };

  // ==========================================================================
  // 表格列定义 —— 严格对齐需求：文档ID、文件名、上传人、上传时间、操作
  // ==========================================================================

  const columns: ColumnsType<DocumentItem> = [
    {
      title: '文档ID',
      dataIndex: 'doc_id',
      key: 'doc_id',
      width: 280,
      ellipsis: true,
      render: (value: string) => (
        <Typography.Text copyable={{ text: value }} style={{ fontSize: 13, fontFamily: 'monospace' }}>
          {value}
        </Typography.Text>
      ),
    },
    {
      title: '文件名',
      dataIndex: 'filename',
      key: 'filename',
      ellipsis: true,
      render: (value: string, record: DocumentItem) => (
        <Space size={8}>
          <FileTextOutlined style={{ color: '#8c8c8c' }} />
          <Tooltip title={value || '—'} mouseEnterDelay={0.5}>
            <span>{value || '-'}</span>
          </Tooltip>
          {record.file_type ? (
            <Tag
              color={FILE_TYPE_COLOR_MAP[record.file_type] || 'default'}
              style={{ fontSize: 11, lineHeight: '18px' }}
            >
              {record.file_type.toUpperCase()}
            </Tag>
          ) : null}
        </Space>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: string) => {
        const statusConfig: Record<string, { color: string; label: string }> = {
          processing: { color: 'processing', label: '解析中' },
          ready: { color: 'success', label: '已完成' },
          failed: { color: 'error', label: '解析失败' },
        };
        const config = statusConfig[value] || { color: 'default', label: value || '-' };
        return <Tag color={config.color}>{config.label}</Tag>;
      },
    },
    {
      title: '上传人',
      dataIndex: 'uploader',
      key: 'uploader',
      width: 120,
      render: (value: string) => value || '-',
    },
    {
      title: '上传时间',
      dataIndex: 'upload_time',
      key: 'upload_time',
      width: 180,
      sorter: (a, b) => new Date(a.upload_time).getTime() - new Date(b.upload_time).getTime(),
      defaultSortOrder: 'descend',
      render: (_: unknown, record: DocumentItem) => formatTime(record.upload_time),
    },
    {
      title: '操作',
      key: 'actions',
      width: 80,
      fixed: 'right',
      render: (_: unknown, record: DocumentItem) =>
        isAdminUser() ? (
          <Popconfirm
            title="确认删除"
            description={`确定要删除文档「${record.filename}」吗？此操作不可撤销。`}
            onConfirm={() => handleDelete(record.doc_id)}
            okText="确认删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            placement="topRight"
          >
            <Button
              type="text"
              danger
              icon={<DeleteOutlined />}
              size="small"
              className="knowledge-delete-btn"
            >
              删除
            </Button>
          </Popconfirm>
        ) : (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            仅查看
          </Typography.Text>
        ),
    },
  ];

  // ==========================================================================
  // 分页
  // ==========================================================================

  const handleTableChange = (page: number, pageSize: number) => {
    fetchList(page, pageSize);
  };

  // ==========================================================================
  // 空状态
  // ==========================================================================

  const emptyState = (
    <div style={EMPTY_STATE_STYLE}>
      <div style={EMPTY_ICON_WRAPPER_STYLE}>
        <InboxOutlined className="knowledge-empty-icon" style={{ fontSize: 36, color: '#1677ff', opacity: 0.6 }} />
      </div>
      <div style={{ fontSize: 15, color: '#595959', marginBottom: 8, fontWeight: 500 }}>
        暂无文档
      </div>
      <div style={{ fontSize: 13, color: '#bfbfbf', lineHeight: 1.8 }}>
        请点击上方或拖拽文件至上传区域
        <br />
        支持 PDF、DOCX、Markdown（.md）格式
      </div>
    </div>
  );

  // ==========================================================================
  // 渲染
  // ==========================================================================

  return (
    <>
      {/* ── 自定义拖拽样式注入 ── */}
      <style>{`
        .knowledge-upload-dragger .ant-upload-drag {
          border: 2px dashed #d9d9d9 !important;
          border-radius: 8px !important;
          transition: all 0.3s ease !important;
          background: #fafafa;
        }
        .knowledge-upload-dragger .ant-upload-drag:hover {
          border-color: #91caff !important;
          background: #fafafa;
        }
        .knowledge-upload-dragger .ant-upload.ant-upload-drag-hover .ant-upload-drag {
          border-color: #1677ff !important;
          background: #f0f5ff !important;
        }

        /* 删除按钮：默认半透明，hover 时高亮 */
        .knowledge-delete-btn {
          opacity: 0.65;
          transition: opacity 0.2s ease;
          border-radius: 6px;
        }
        .knowledge-delete-btn:hover {
          opacity: 1 !important;
          color: #ff4d4f !important;
        }

        /* 表格行 hover 微动效 */
        .knowledge-table-row {
          transition: background-color 0.15s ease;
        }

        /* 空状态微动效 */
        .knowledge-empty-icon {
          animation: knowledge-float 3s ease-in-out infinite;
        }
        @keyframes knowledge-float {
          0%, 100% { transform: translateY(0); }
          50% { transform: translateY(-6px); }
        }
      `}</style>

      {/* ────── 顶部：标题 + 拖拽上传（左右布局）────── */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          marginBottom: 24,
          gap: 24,
        }}
      >
        {/* 左侧：页面标题 + 批量删除 */}
        <Space size={16}>
          <Typography.Title level={4} style={{ margin: 0, whiteSpace: 'nowrap' }}>
            知识库管理
          </Typography.Title>
          {isAdminUser() && selectedRowKeys.length > 0 && (
            <Popconfirm
              title="批量删除确认"
              description={`确定要删除选中的 ${selectedRowKeys.length} 个文档吗？此操作不可撤销。`}
              onConfirm={handleBatchDelete}
              okText="确认删除"
              cancelText="取消"
              okButtonProps={{ danger: true }}
              placement="bottomLeft"
            >
              <Button danger icon={<DeleteOutlined />}>
                批量删除（{selectedRowKeys.length}）
              </Button>
            </Popconfirm>
          )}
        </Space>

        {/* 右侧：拖拽上传组件 */}
        <Upload.Dragger
          {...uploadProps}
          disabled={uploading}
          className="knowledge-upload-dragger"
          style={{
            flex: '0 0 340px',
          }}
        >
          {uploading ? (
            <div style={{ padding: '8px 16px', width: '100%' }}>
              <Space direction="vertical" size={8} style={{ width: '100%' }}>
                <Space size={8}>
                  <UploadOutlined spin style={{ color: '#1677ff', fontSize: 16 }} />
                  <Typography.Text style={{ fontSize: 14, color: '#262626' }}>
                    正在上传…
                  </Typography.Text>
                  <Typography.Text style={{ fontSize: 13, color: '#8c8c8c' }}>
                    {uploadPercent}%
                  </Typography.Text>
                </Space>
                <Progress
                  percent={uploadPercent}
                  showInfo={false}
                  strokeColor={{
                    '0%': '#1677ff',
                    '100%': '#52c41a',
                  }}
                  size="small"
                  style={{ marginBottom: 0 }}
                />
              </Space>
            </div>
          ) : (
            <Space direction="vertical" size={4} style={{ width: '100%', textAlign: 'center' }}>
              <p className="ant-upload-drag-icon" style={{ marginBottom: 4 }}>
                <InboxOutlined style={{ color: '#8c8c8c' }} />
              </p>
              <p className="ant-upload-text" style={{ marginBottom: 0, color: '#262626' }}>
                点击或拖拽文件到此区域上传
              </p>
              <p className="ant-upload-hint" style={{ marginBottom: 0, color: '#bfbfbf' }}>
                支持 PDF、DOCX、Markdown（.md）格式，单文件上传
              </p>
            </Space>
          )}
        </Upload.Dragger>
      </div>

      {/* ────── 主体：文档列表表格 ────── */}
      <Table<DocumentItem>
        rowSelection={
          isAdminUser()
            ? {
                selectedRowKeys,
                onChange: (keys) => setSelectedRowKeys(keys),
                columnWidth: 48,
              }
            : undefined
        }
        columns={columns}
        dataSource={dataSource}
        rowKey="doc_id"
        loading={loading}
        scroll={{ x: 1080 }}
        pagination={{
          current: pagination.current,
          pageSize: pagination.pageSize,
          total: pagination.total,
          showSizeChanger: true,
          showQuickJumper: true,
          pageSizeOptions: ['10', '20', '50'],
          showTotal: (total: number) => `共 ${total} 条文档`,
          onChange: handleTableChange,
        }}
        locale={{ emptyText: emptyState }}
        rowClassName={() => 'knowledge-table-row'}
      />
    </>
  );
}

export default Knowledge;
