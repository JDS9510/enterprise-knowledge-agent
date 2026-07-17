import { useEffect, useState, useCallback } from 'react';
import { Drawer, Form, InputNumber, Input, Button, Space, message, Tooltip } from 'antd';
import { SettingOutlined } from '@ant-design/icons';
import configApi from '../../api/config';
import type { RAGConfig } from '../../api/config';
import { BusinessError } from '../../types/common';

// ============================================================================
// 类型定义
// ============================================================================

interface RAGConfigDrawerProps {
  /** 抽屉是否可见 */
  open: boolean;
  /** 关闭抽屉回调 */
  onClose: () => void;
}

// ============================================================================
// 表单字段配置
// ============================================================================

const FIELD_STYLE: React.CSSProperties = { width: '100%' };

/** 表单初始值（展示用，实际数据从后端拉取） */
const INITIAL_VALUES = {
  top_k: 3,
  similarity_threshold: 0.7,
  temperature: 0.1,
  system_prompt: '',
};

// ============================================================================
// 组件
// ============================================================================

function RAGConfigDrawer({ open, onClose }: RAGConfigDrawerProps) {
  const [form] = Form.useForm<RAGConfig>();
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);

  const userRole = localStorage.getItem('userRole') || '';
  const isAdmin = userRole === 'admin';

  // ==========================================================================
  // 拉取后端当前配置
  // ==========================================================================

  const fetchConfig = useCallback(async () => {
    setLoading(true);
    setFetchError(null);
    try {
      const config = await configApi.getConfig();
      form.setFieldsValue(config);
    } catch (err: unknown) {
      if (err instanceof BusinessError) {
        // 拦截器已显示错误消息
        setFetchError('配置加载失败');
      } else {
        const msg = err instanceof Error ? err.message : '配置加载失败';
        setFetchError(msg);
      }
    } finally {
      setLoading(false);
    }
  }, [form]);

  // 抽屉打开时加载配置
  useEffect(() => {
    if (open) {
      fetchConfig();
    }
  }, [open, fetchConfig]);

  // ==========================================================================
  // 提交更新
  // ==========================================================================

  const handleSubmit = useCallback(async () => {
    try {
      const values = await form.validateFields();
      setSubmitting(true);

      // 仅提交有变更的字段（服务端本身支持部分更新，全量提交也无害）
      const updated = await configApi.updateConfig(values);
      form.setFieldsValue(updated);
      message.success('RAG 配置已更新，后续问答将应用新参数');
      onClose();
    } catch (err: unknown) {
      if (err instanceof BusinessError) {
        // 拦截器已显示错误消息（如 403 权限不足）
        return;
      }
      // 表单校验失败不弹 error
      if (err && typeof err === 'object' && 'errorFields' in err) {
        return;
      }
      const msg = err instanceof Error ? err.message : '配置更新失败';
      message.error(msg);
    } finally {
      setSubmitting(false);
    }
  }, [form, onClose]);

  // ==========================================================================
  // 关闭时重置表单
  // ==========================================================================

  const handleClose = useCallback(() => {
    form.resetFields();
    setFetchError(null);
    onClose();
  }, [form, onClose]);

  // ==========================================================================
  // 渲染
  // ==========================================================================

  return (
    <Drawer
      title={
        <Space>
          <SettingOutlined />
          <span>RAG 全局配置</span>
        </Space>
      }
      placement="right"
      width={480}
      open={open}
      onClose={handleClose}
      extra={
        <Space>
          <Button onClick={handleClose} disabled={submitting}>
            取消
          </Button>
          {isAdmin ? (
            <Button
              type="primary"
              onClick={handleSubmit}
              loading={submitting}
              disabled={loading || !!fetchError}
            >
              保存配置
            </Button>
          ) : (
            <Tooltip title="仅管理员可修改 RAG 配置，当前为只读模式">
              <Button type="primary" disabled>
                保存配置
              </Button>
            </Tooltip>
          )}
        </Space>
      }
      destroyOnClose
    >
      {fetchError ? (
        <div
          style={{
            textAlign: 'center',
            padding: '60px 0',
            color: '#8c8c8c',
            fontSize: 14,
            lineHeight: 1.8,
          }}
        >
          <div style={{ fontSize: 48, marginBottom: 16, opacity: 0.3 }}>⚠</div>
          <div>{fetchError}</div>
          <Button
            type="link"
            onClick={fetchConfig}
            style={{ marginTop: 12 }}
          >
            点击重试
          </Button>
        </div>
      ) : (
        <Form
          form={form}
          layout="vertical"
          initialValues={INITIAL_VALUES}
          disabled={loading || submitting}
          style={{ marginTop: 8 }}
        >
          {/* ── 召回数量 ── */}
          <Form.Item
            name="top_k"
            label="召回数量"
            extra="每次问答从知识库中检索的最相关片段数量，推荐值 3～10"
            rules={[
              { required: true, message: '请输入召回数量' },
              { type: 'number', min: 1, max: 50, message: '范围 1-50' },
            ]}
          >
            <InputNumber
              min={1}
              max={50}
              step={1}
              style={FIELD_STYLE}
              placeholder="1-50"
            />
          </Form.Item>

          {/* ── 相似度阈值 ── */}
          <Form.Item
            name="similarity_threshold"
            label="相似度阈值"
            extra="低于此阈值的知识库片段将被过滤，推荐值 0.6～0.8。0 表示不过滤"
            rules={[
              { required: true, message: '请输入相似度阈值' },
              { type: 'number', min: 0, max: 1, message: '范围 0.0-1.0' },
            ]}
          >
            <InputNumber
              min={0}
              max={1}
              step={0.01}
              style={FIELD_STYLE}
              placeholder="0.0-1.0"
            />
          </Form.Item>

          {/* ── 生成温度 ── */}
          <Form.Item
            name="temperature"
            label="生成温度"
            extra="控制答案的随机性与创造性。越低越精确保守（推荐 0.0～0.3），越高越富创造性"
            rules={[
              { required: true, message: '请输入生成温度' },
              { type: 'number', min: 0, max: 2, message: '范围 0.0-2.0' },
            ]}
          >
            <InputNumber
              min={0}
              max={2}
              step={0.01}
              style={FIELD_STYLE}
              placeholder="0.0-2.0"
            />
          </Form.Item>

          {/* ── 系统提示词 ── */}
          <Form.Item
            name="system_prompt"
            label="系统提示词"
            extra={
              <span>
                提示词模板中必须包含 <code>{'{context}'}</code> 占位符，
                用于注入检索到的知识库内容
              </span>
            }
            rules={[
              { required: true, message: '请输入系统提示词' },
              { min: 1, max: 5000, message: '长度 1-5000 字符' },
              {
                validator: (_, value: string) => {
                  if (value && !value.includes('{context}')) {
                    return Promise.reject(
                      new Error('系统提示词必须包含 {context} 占位符'),
                    );
                  }
                  return Promise.resolve();
                },
              },
            ]}
          >
            <Input.TextArea
              rows={12}
              maxLength={5000}
              showCount
              style={{ fontSize: 13, lineHeight: 1.6, fontFamily: 'monospace' }}
              placeholder={`你是企业知识库智能问答助手...

【知识库内容】
{context}`}
            />
          </Form.Item>

          {/* ── 非管理员提示 ── */}
          {!isAdmin && (
            <div
              style={{
                padding: '10px 14px',
                background: '#fffbe6',
                border: '1px solid #ffe58f',
                borderRadius: 6,
                fontSize: 13,
                color: '#ad6800',
                lineHeight: 1.6,
              }}
            >
              ⚠ 您当前为只读模式。如需修改配置，请联系管理员。
            </div>
          )}
        </Form>
      )}
    </Drawer>
  );
}

export default RAGConfigDrawer;
