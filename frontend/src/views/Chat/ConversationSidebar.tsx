import { useState } from 'react';
import { Button, Typography, Popconfirm, Tooltip } from 'antd';
import {
  PlusOutlined,
  MessageOutlined,
  DeleteOutlined,
} from '@ant-design/icons';

const { Text } = Typography;

// ============================================================================
// 类型定义
// ============================================================================

/** localStorage 持久化的会话数据结构 */
export interface StoredConversation {
  /** 会话唯一标识（本地生成，与后端 session_id 独立） */
  id: string;
  /** 会话标题（首条用户消息前 30 字） */
  title: string;
  /** 创建时间（ISO 时间戳） */
  createdAt: string;
  /** 最后更新时间（ISO 时间戳） */
  updatedAt: string;
  /** 后端 SSE 返回的 session_id（用于多轮对话上下文） */
  sessionId?: string;
}

export interface ConversationSidebarProps {
  conversations: StoredConversation[];
  activeId: string;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onCreate: () => void;
}

// ============================================================================
// 样式常量
// ============================================================================

const SIDEBAR_WIDTH = 260;

const SIDEBAR_STYLE: React.CSSProperties = {
  width: SIDEBAR_WIDTH,
  minWidth: SIDEBAR_WIDTH,
  height: '100%',
  display: 'flex',
  flexDirection: 'column',
  borderRight: '1px solid #f0f0f0',
  background: '#fafafa',
  overflow: 'hidden',
};

const HEADER_STYLE: React.CSSProperties = {
  padding: '16px',
  borderBottom: '1px solid #f0f0f0',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
};

const LIST_STYLE: React.CSSProperties = {
  flex: 1,
  overflowY: 'auto',
  padding: '8px 0',
};

const ITEM_BASE_STYLE: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  padding: '10px 12px 10px 16px',
  cursor: 'pointer',
  transition: 'all 0.15s ease',
  borderLeft: '3px solid transparent',
  position: 'relative',
  gap: 8,
};

const EMPTY_STYLE: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'center',
  justifyContent: 'center',
  height: '100%',
  gap: 8,
  padding: 24,
};

// ============================================================================
// 工具函数
// ============================================================================

/** 格式化时间为简短展示（当天显示时间，非当天显示日期） */
function formatConvTime(iso: string): string {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    const now = new Date();
    const isToday =
      d.getFullYear() === now.getFullYear() &&
      d.getMonth() === now.getMonth() &&
      d.getDate() === now.getDate();

    if (isToday) {
      return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
    }
    return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  } catch {
    return '';
  }
}

// ============================================================================
// 组件
// ============================================================================

/**
 * 会话侧边栏组件
 *
 * 提供多会话管理能力：
 *  - 顶部新建会话按钮
 *  - 会话列表（按更新时间倒序）
 *  - 点击切换会话（选中态蓝色左边框 + 浅蓝背景）
 *  - hover 显示删除按钮（Popconfirm 二次确认）
 *  - 空列表居中引导文案
 */
function ConversationSidebar({
  conversations,
  activeId,
  onSelect,
  onDelete,
  onCreate,
}: ConversationSidebarProps) {
  // ---- hover 追踪（用于控制删除按钮显隐） ----
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  // ---- 按更新时间倒序 ----
  const sorted = [...conversations].sort((a, b) => {
    if (!a.updatedAt) return 1;
    if (!b.updatedAt) return -1;
    return b.updatedAt.localeCompare(a.updatedAt);
  });

  // ==========================================================================
  // 渲染
  // ==========================================================================

  return (
    <div style={SIDEBAR_STYLE}>
      {/* ================================================================ */}
      {/* 顶部：新建会话                                                    */}
      {/* ================================================================ */}
      <div style={HEADER_STYLE}>
        <Text style={{ fontSize: 14, fontWeight: 600, color: '#262626' }}>
          会话列表
        </Text>
        <Tooltip title="新建会话" placement="right">
          <Button
            type="primary"
            size="small"
            icon={<PlusOutlined />}
            onClick={onCreate}
            style={{
              borderRadius: 6,
              fontSize: 12,
              fontWeight: 500,
            }}
          >
            新建
          </Button>
        </Tooltip>
      </div>

      {/* ================================================================ */}
      {/* 会话列表                                                        */}
      {/* ================================================================ */}
      {sorted.length === 0 ? (
        <div style={EMPTY_STYLE}>
          <MessageOutlined
            style={{ fontSize: 32, color: '#d9d9d9', marginBottom: 4 }}
          />
          <Text style={{ fontSize: 13, color: '#bfbfbf' }}>
            暂无会话
          </Text>
          <Text style={{ fontSize: 12, color: '#d9d9d9' }}>
            点击上方「新建」开始对话
          </Text>
        </div>
      ) : (
        <div style={LIST_STYLE}>
          {sorted.map((conv) => {
            const isActive = conv.id === activeId;
            const isHovered = hoveredId === conv.id;

            return (
              <div
                key={conv.id}
                style={{
                  ...ITEM_BASE_STYLE,
                  background: isActive ? '#e6f4ff' : 'transparent',
                  borderLeftColor: isActive ? '#1677ff' : 'transparent',
                }}
                onClick={() => onSelect(conv.id)}
                onMouseEnter={() => setHoveredId(conv.id)}
                onMouseLeave={() => setHoveredId(null)}
              >
                {/* 图标 */}
                <MessageOutlined
                  style={{
                    fontSize: 14,
                    color: isActive ? '#1677ff' : '#8c8c8c',
                    flexShrink: 0,
                    transition: 'color 0.15s ease',
                  }}
                />

                {/* 标题 + 时间 */}
                <div
                  style={{
                    flex: 1,
                    minWidth: 0,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 2,
                  }}
                >
                  <Text
                    ellipsis={{ tooltip: conv.title }}
                    style={{
                      fontSize: 13,
                      color: isActive ? '#1677ff' : '#262626',
                      fontWeight: isActive ? 500 : 400,
                      lineHeight: '20px',
                      transition: 'color 0.15s ease',
                    }}
                  >
                    {conv.title || '新会话'}
                  </Text>
                  <Text style={{ fontSize: 11, color: '#bfbfbf', lineHeight: '16px' }}>
                    {formatConvTime(conv.updatedAt || conv.createdAt)}
                  </Text>
                </div>

                {/* 删除按钮（hover 可见） */}
                {isHovered && (
                  <Popconfirm
                    title="删除会话"
                    description="确定要删除该会话吗？此操作不可撤销。"
                    onConfirm={(e) => {
                      e?.stopPropagation();
                      onDelete(conv.id);
                    }}
                    onCancel={(e) => {
                      e?.stopPropagation();
                    }}
                    okText="删除"
                    cancelText="取消"
                    okButtonProps={{ danger: true, size: 'small' }}
                    placement="right"
                  >
                    <Button
                      type="text"
                      size="small"
                      danger
                      icon={<DeleteOutlined />}
                      onClick={(e) => e.stopPropagation()}
                      style={{
                        flexShrink: 0,
                        opacity: 0.6,
                        borderRadius: 4,
                      }}
                    />
                  </Popconfirm>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default ConversationSidebar;
