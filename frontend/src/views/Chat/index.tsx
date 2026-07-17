import { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import { Input, Button, Typography, message, Popconfirm, Space, Tooltip } from 'antd';
import { SendOutlined, DeleteOutlined, CommentOutlined, SettingOutlined, FileTextOutlined, BulbOutlined, SwapOutlined, LikeOutlined, DislikeOutlined } from '@ant-design/icons';
import chatApi from '../../api/chat';
import feedbackApi from '../../api/feedback';
import type { StreamEvent, TokenEventData, FinalEventData, RetrievalEventData, SourcesEventData, ErrorEventData, ChatSource } from '../../api/chat';
import ConversationSidebar from './ConversationSidebar';
import type { StoredConversation } from './ConversationSidebar';
import RAGConfigDrawer from '../../components/RAGConfigDrawer';

const { Text, Title } = Typography;

// ============================================================================
// localStorage 持久化
// ============================================================================

const CONVERSATIONS_KEY = 'chat_conversations';
const MSG_PREFIX = 'chat_msgs_';

function loadConversations(): StoredConversation[] {
  try {
    const raw = localStorage.getItem(CONVERSATIONS_KEY);
    if (raw) {
      const parsed: unknown = JSON.parse(raw);
      // 类型守卫：必须是数组，且每项至少有 id 字段
      if (Array.isArray(parsed) && parsed.every((item): item is StoredConversation =>
        typeof item === 'object' && item !== null && typeof (item as StoredConversation).id === 'string'
      )) {
        return parsed;
      }
    }
  } catch { /* 数据损坏则回退到空列表 */ }
  return [];
}

function saveConversations(list: StoredConversation[]): void {
  try {
    localStorage.setItem(CONVERSATIONS_KEY, JSON.stringify(list));
  } catch { /* 存储满则静默 */ }
}

function loadMessages(convId: string): ChatMessage[] {
  try {
    const raw = localStorage.getItem(MSG_PREFIX + convId);
    if (raw) {
      const parsed: unknown = JSON.parse(raw);
      // 类型守卫：必须是数组，且每项至少有 id 和 role 字段
      if (Array.isArray(parsed) && parsed.every((item): item is ChatMessage =>
        typeof item === 'object' && item !== null &&
        typeof (item as ChatMessage).id === 'string' &&
        typeof (item as ChatMessage).role === 'string'
      )) {
        return parsed;
      }
    }
  } catch { /* 数据损坏则回退到空列表 */ }
  return [];
}

function saveMessages(convId: string, msgs: ChatMessage[]): void {
  try {
    localStorage.setItem(MSG_PREFIX + convId, JSON.stringify(msgs));
  } catch { /* 存储满则静默 */ }
}

function removeStoredConversation(convId: string): void {
  try {
    localStorage.removeItem(MSG_PREFIX + convId);
  } catch { /* 静默 */ }
}

// ============================================================================
// 类型定义
// ============================================================================

/** 对话消息 */
interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  /** 检索命中数量（retrieval 事件回填） */
  retrievalCount?: number;
  /** 溯源引用来源列表（sources 事件回填） */
  sources?: ChatSource[];
  /** 用户反馈类型（positive=有用 / negative=无用），未反馈时为 undefined */
  feedback?: 'positive' | 'negative';
}

// ============================================================================
// 样式常量
// ============================================================================

const PAGE_STYLE: React.CSSProperties = {
  display: 'flex',
  height: 'calc(100vh - 56px - 48px - 48px)',
  margin: -24,
};

const CHAT_AREA_STYLE: React.CSSProperties = {
  flex: 1,
  display: 'flex',
  flexDirection: 'column',
  minWidth: 0,
  background: '#fff',
};

const MESSAGE_LIST_STYLE: React.CSSProperties = {
  flex: 1,
  overflowY: 'auto',
  padding: '24px 24px 8px',
};

const MESSAGE_ROW_STYLE: React.CSSProperties = {
  display: 'flex',
  marginBottom: 18,
};

const BUBBLE_BASE_STYLE: React.CSSProperties = {
  maxWidth: '72%',
  padding: '14px 18px',
  borderRadius: 14,
  lineHeight: 1.7,
  wordBreak: 'break-word',
  whiteSpace: 'pre-wrap',
  fontSize: 14,
};

const USER_BUBBLE_STYLE: React.CSSProperties = {
  ...BUBBLE_BASE_STYLE,
  background: '#1677ff',
  color: '#fff',
  borderBottomRightRadius: 6,
  boxShadow: '0 2px 6px 0 rgba(22, 119, 255, 0.2)',
};

const ASSISTANT_BUBBLE_STYLE: React.CSSProperties = {
  ...BUBBLE_BASE_STYLE,
  background: '#f5f5f5',
  color: '#262626',
  borderBottomLeftRadius: 6,
  boxShadow: '0 1px 3px 0 rgba(0, 0, 0, 0.04)',
};

const ROLE_LABEL_STYLE: React.CSSProperties = {
  display: 'block',
  fontSize: 12,
  marginBottom: 6,
  fontWeight: 500,
};

const TIME_LABEL_STYLE: React.CSSProperties = {
  display: 'block',
  fontSize: 11,
  marginTop: 8,
  opacity: 0.45,
  textAlign: 'right' as const,
};

const INPUT_AREA_STYLE: React.CSSProperties = {
  display: 'flex',
  gap: 12,
  padding: '16px 24px',
  borderTop: '1px solid #f0f0f0',
  background: '#fff',
  alignItems: 'flex-end',
};

// ============================================================================
// 轻量 Agent 工具集 — 快捷工具按钮 & 专属优化 Prompt
// ============================================================================

/** 工具按钮配置项 */
interface AgentTool {
  key: string;
  label: string;
  icon: React.ReactNode;
  /** 按钮悬浮提示 */
  tooltip: string;
  /** 工具对应的专属优化 Prompt，自动拼接发起提问 */
  prompt: string;
  /** 按钮主题色 */
  color: string;
}

const AGENT_TOOLS: AgentTool[] = [
  {
    key: 'summary',
    label: '文档总结',
    icon: <FileTextOutlined />,
    tooltip: '对知识库文档进行结构化总结',
    color: '#1677ff',
    prompt:
      '请对知识库中的文档进行全面总结，按以下结构输出：\n\n' +
      '## 一、文档主题与目的\n' +
      '- 概述文档的核心主题\n' +
      '- 说明文档的目的与背景\n\n' +
      '## 二、核心内容梳理\n' +
      '- 关键章节与主要内容\n' +
      '- 重要概念与定义\n\n' +
      '## 三、关键结论与要点\n' +
      '- 核心发现与结论\n' +
      '- 重要数据与指标\n\n' +
      '## 四、总结建议\n' +
      '- 基于文档内容的行动建议\n\n' +
      '请确保输出格式规范、条理清晰、内容完整。',
  },
  {
    key: 'extract',
    label: '要点提取',
    icon: <BulbOutlined />,
    tooltip: '从知识库文档中提取关键要点',
    color: '#fa8c16',
    prompt:
      '请从知识库文档中提取关键要点，按以下格式规范输出：\n\n' +
      '### 🔑 核心要点\n' +
      '- 要点1：...\n' +
      '- 要点2：...\n' +
      '- 要点3：...\n\n' +
      '### 📊 关键数据\n' +
      '- 数据项1：...\n' +
      '- 数据项2：...\n\n' +
      '### ⚠️ 重要事项\n' +
      '- 事项1：...\n' +
      '- 事项2：...\n\n' +
      '### ✅ 行动建议\n' +
      '- 建议1：...\n' +
      '- 建议2：...\n\n' +
      '请以精炼的条目式输出，每条要点控制在1-2行，确保信息密度高、易于快速阅读。',
  },
  {
    key: 'compare',
    label: '内容对比',
    icon: <SwapOutlined />,
    tooltip: '对比分析知识库中的相关内容',
    color: '#52c41a',
    prompt:
      '请对比分析知识库中的相关内容，按以下维度规范输出：\n\n' +
      '## 📋 对比对象\n' +
      '- 对象A：[请说明]\n' +
      '- 对象B：[请说明]\n\n' +
      '## 🔄 相同点\n' +
      '| 序号 | 对比维度 | 共同特征 |\n' +
      '|------|----------|----------|\n' +
      '| 1    | ...      | ...      |\n\n' +
      '## ⚡ 差异点\n' +
      '| 序号 | 对比维度 | 对象A | 对象B |\n' +
      '|------|----------|-------|-------|\n' +
      '| 1    | ...      | ...   | ...   |\n\n' +
      '## 🎯 适用场景分析\n' +
      '- 对象A适用场景：...\n' +
      '- 对象B适用场景：...\n\n' +
      '## 📝 综合结论\n' +
      '- ...\n\n' +
      '请确保对比维度全面、分析客观、结论明确。',
  },
];

/** 工具按钮条容器 */
const TOOL_BAR_STYLE: React.CSSProperties = {
  display: 'flex',
  gap: 10,
  padding: '10px 24px 4px',
  borderTop: '1px solid #fafafa',
  background: '#fff',
  flexWrap: 'wrap',
};

/** 单个工具按钮基础样式 */
const TOOL_BUTTON_BASE_STYLE: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 6,
  padding: '6px 14px',
  borderRadius: 20,
  fontSize: 13,
  fontWeight: 500,
  cursor: 'pointer',
  border: '1px solid transparent',
  transition: 'all 0.25s ease',
  userSelect: 'none',
  background: '#fafafa',
  color: '#595959',
};

const RETRIEVAL_HINT_STYLE: React.CSSProperties = {
  fontSize: 12,
  color: '#8c8c8c',
  marginBottom: 8,
  paddingBottom: 8,
  borderBottom: '1px dashed #e8e8e8',
};

// ============================================================================
// 引用来源区样式
// ============================================================================

const SOURCES_SECTION_STYLE: React.CSSProperties = {
  marginTop: 12,
  paddingTop: 10,
  borderTop: '1px solid #e8e8e8',
};

const SOURCES_HEADER_STYLE: React.CSSProperties = {
  fontSize: 12,
  fontWeight: 500,
  color: '#8c8c8c',
  marginBottom: 8,
};

const SOURCE_ITEM_STYLE: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'center',
  padding: '6px 8px',
  fontSize: 12,
  color: '#595959',
  cursor: 'pointer',
  borderRadius: 4,
  lineHeight: 1.6,
};

const SOURCE_CONTENT_STYLE: React.CSSProperties = {
  marginTop: 4,
  marginBottom: 8,
  marginLeft: 8,
  padding: '8px 12px',
  background: '#fff',
  border: '1px solid #e8e8e8',
  borderRadius: 6,
  fontSize: 12,
  color: '#595959',
  lineHeight: 1.7,
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-word',
  maxHeight: 160,
  overflowY: 'auto',
};

// ============================================================================
// 反馈按钮区样式
// ============================================================================

const FEEDBACK_ROW_STYLE: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  gap: 8,
  marginTop: 10,
  paddingTop: 8,
  borderTop: '1px solid #e8e8e8',
};

const FEEDBACK_BTN_STYLE: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 4,
  padding: '3px 12px',
  fontSize: 12,
  borderRadius: 14,
  cursor: 'pointer',
  border: '1px solid #e0e0e0',
  background: '#fff',
  color: '#8c8c8c',
  transition: 'all 0.2s ease',
  userSelect: 'none' as const,
  lineHeight: '20px',
};

const FEEDBACK_DONE_STYLE: React.CSSProperties = {
  fontSize: 12,
  color: '#1677ff',
  fontWeight: 500,
  display: 'inline-flex',
  alignItems: 'center',
  gap: 4,
};

// ============================================================================
// 召回预览面板样式
// ============================================================================

const RECALL_PANEL_STYLE: React.CSSProperties = {
  marginTop: 12,
  padding: '14px 16px',
  background: '#fafcff',
  border: '1px solid #d6e4ff',
  borderRadius: 8,
  maxHeight: 360,
  overflowY: 'auto',
};

const RECALL_HEADER_STYLE: React.CSSProperties = {
  fontSize: 12,
  fontWeight: 500,
  color: '#1677ff',
  marginBottom: 12,
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'center',
};

const RECALL_CHUNK_CARD_STYLE: React.CSSProperties = {
  padding: '10px 12px',
  marginBottom: 8,
  background: '#fff',
  border: '1px solid #e8e8e8',
  borderRadius: 6,
  fontSize: 12,
  lineHeight: 1.7,
  color: '#595959',
};

const RECALL_CHUNK_META_STYLE: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  gap: 8,
  marginBottom: 6,
  fontSize: 11,
  color: '#8c8c8c',
};

const RECALL_INDEX_BADGE_STYLE: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  minWidth: 20,
  height: 20,
  padding: '0 6px',
  background: '#1677ff',
  color: '#fff',
  borderRadius: 10,
  fontSize: 11,
  fontWeight: 600,
};

const RECALL_TOGGLE_BTN_STYLE: React.CSSProperties = {
  fontSize: 12,
  color: '#1677ff',
  cursor: 'pointer',
  userSelect: 'none',
  padding: '2px 6px',
  borderRadius: 4,
  display: 'inline-flex',
  alignItems: 'center',
  gap: 4,
};

// ============================================================================
// 相关问题推荐样式
// ============================================================================

const RELATED_SECTION_STYLE: React.CSSProperties = {
  padding: '16px 24px 12px',
  borderTop: '1px solid #f0f0f0',
};

const RELATED_HEADER_STYLE: React.CSSProperties = {
  fontSize: 13,
  fontWeight: 500,
  color: '#8c8c8c',
  marginBottom: 10,
};

const RELATED_TAGS_WRAP_STYLE: React.CSSProperties = {
  display: 'flex',
  flexWrap: 'wrap',
  gap: 8,
};

const RELATED_TAG_STYLE: React.CSSProperties = {
  padding: '6px 14px',
  fontSize: 13,
  color: '#1677ff',
  background: '#f0f5ff',
  border: '1px solid #d6e4ff',
  borderRadius: 20,
  cursor: 'pointer',
  transition: 'all 0.2s ease',
  lineHeight: 1.4,
  whiteSpace: 'nowrap',
  maxWidth: '100%',
  overflow: 'hidden',
  textOverflow: 'ellipsis',
};

// ============================================================================
// Markdown 渲染（纯正则实现，无第三方依赖）
// ============================================================================

const CODE_BLOCK_RE = /```(\w*)\n([\s\S]*?)```/g;
const HEADING_RE = /^###\s+(.+)$/;
const UNORDERED_LIST_RE = /^[\-\*]\s+(.+)$/;
const ORDERED_LIST_RE = /^\d+\.\s+(.+)$/;

/** 代码块容器样式 */
const CODE_BLOCK_STYLE: React.CSSProperties = {
  background: '#282c34',
  color: '#abb2bf',
  borderRadius: 8,
  padding: '14px 18px',
  margin: '10px 0',
  overflowX: 'auto',
  fontSize: 13,
  lineHeight: 1.6,
  fontFamily: "'Fira Code', 'Cascadia Code', Consolas, 'Courier New', monospace",
};

/** 行内代码样式 */
const INLINE_CODE_STYLE: React.CSSProperties = {
  background: 'rgba(0,0,0,0.06)',
  borderRadius: 4,
  padding: '1px 6px',
  fontSize: '0.92em',
  fontFamily: "'Fira Code', 'Cascadia Code', Consolas, 'Courier New', monospace",
  wordBreak: 'break-all',
};

/** 列表容器样式 */
const LIST_STYLE: React.CSSProperties = {
  margin: '4px 0 4px 0',
  paddingLeft: 22,
};

/** 列表项样式 */
const LIST_ITEM_STYLE: React.CSSProperties = {
  marginBottom: 2,
  lineHeight: 1.7,
};

/** 标题样式 */
const HEADING_STYLE: React.CSSProperties = {
  fontSize: 15,
  fontWeight: 600,
  margin: '10px 0 6px 0',
  color: '#1a1a1a',
  lineHeight: 1.5,
};

/**
 * 行内格式渲染：处理 **粗体** 与 `行内代码`
 */
function renderInline(text: string): React.ReactNode {
  const parts: React.ReactNode[] = [];
  const regex = /(\*\*(.+?)\*\*)|(`([^`]+)`)/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIdx) {
      parts.push(text.slice(lastIdx, match.index));
    }
    if (match[1]) {
      parts.push(<strong key={key++}>{match[2]}</strong>);
    } else if (match[3]) {
      parts.push(<code key={key++} style={INLINE_CODE_STYLE}>{match[4]}</code>);
    }
    lastIdx = regex.lastIndex;
  }

  if (lastIdx < text.length) {
    parts.push(text.slice(lastIdx));
  }

  if (parts.length === 0) return text;
  if (parts.length === 1) return parts[0];
  return <>{parts}</>;
}

/**
 * 将 AI 回答文本转为 React 节点数组，支持：
 *   代码块（```...```）、无序列表（- / * 开头）、有序列表（1. 开头）、
 *   标题（### 开头）、**粗体**、`行内代码`
 *
 * 代码块内容内的 markdown 语法不会被二次解析。
 */
function renderMarkdown(content: string): React.ReactNode[] {
  // Step A: 提取并保护代码块 → 占位符 __CODE_BLOCK_n__
  const codeBlocks: Array<{ lang: string; code: string }> = [];
  const protectedText = content.replace(CODE_BLOCK_RE, (_, lang, code) => {
    const idx = codeBlocks.length;
    codeBlocks.push({ lang: (lang || '').trim(), code });
    return `\n__CODE_BLOCK_${idx}__\n`;
  });

  // Step B: 按行解析
  const lines = protectedText.split('\n');
  const nodes: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    // 代码块占位符还原
    const codeMatch = line.match(/^__CODE_BLOCK_(\d+)__$/);
    if (codeMatch) {
      const block = codeBlocks[parseInt(codeMatch[1], 10)];
      if (block) {
        nodes.push(
          <pre key={`cb-${i}`} style={CODE_BLOCK_STYLE}>
            <code>{block.code}</code>
          </pre>,
        );
      }
      i++;
      continue;
    }

    // 空行 → 轻微间距
    if (line.trim() === '') {
      nodes.push(<div key={i} style={{ height: 8 }} />);
      i++;
      continue;
    }

    // 无序列表块：连续的 - / * 开头行
    const ulMatch = line.match(UNORDERED_LIST_RE);
    if (ulMatch) {
      const listItems: string[] = [];
      while (i < lines.length) {
        const liMatch = lines[i].match(UNORDERED_LIST_RE);
        if (!liMatch) break;
        listItems.push(liMatch[1]);
        i++;
      }
      nodes.push(
        <ul key={`ul-${i}`} style={LIST_STYLE}>
          {listItems.map((item, idx) => (
            <li key={idx} style={LIST_ITEM_STYLE}>{renderInline(item)}</li>
          ))}
        </ul>,
      );
      continue;
    }

    // 有序列表块：连续的 N. 开头行
    const olMatch = line.match(ORDERED_LIST_RE);
    if (olMatch) {
      const listItems: string[] = [];
      while (i < lines.length) {
        const liMatch = lines[i].match(ORDERED_LIST_RE);
        if (!liMatch) break;
        listItems.push(liMatch[1]);
        i++;
      }
      nodes.push(
        <ol key={`ol-${i}`} style={LIST_STYLE}>
          {listItems.map((item, idx) => (
            <li key={idx} style={LIST_ITEM_STYLE}>{renderInline(item)}</li>
          ))}
        </ol>,
      );
      continue;
    }

    // ### 标题
    const headingMatch = line.match(HEADING_RE);
    if (headingMatch) {
      nodes.push(
        <div key={i} style={HEADING_STYLE}>{renderInline(headingMatch[1])}</div>,
      );
      i++;
      continue;
    }

    // 普通文本行
    nodes.push(
      <div key={i} style={{ minHeight: 4 }}>{renderInline(line)}</div>,
    );
    i++;
  }

  return nodes;
}

// ============================================================================
// 相关问题推荐生成
// ============================================================================

/** 从文本中提取最长的中文短语作为主题关键词 */
function extractTopic(text: string): string {
  const phrases = text.match(/[一-龥]{2,8}/g) || [];
  if (phrases.length === 0) return '';
  return phrases.reduce((a, b) => (a.length >= b.length ? a : b));
}

/**
 * 基于对话上下文生成 3 条推荐追问
 *
 * 取最后一条用户消息或 AI 回答中的中文关键词作为主题，
 * 从预设模板池中确定性选取 3 条——同一主题始终返回相同推荐，
 * 避免每次渲染结果闪烁不一致。
 */
function generateRelatedQuestions(lastUserMsg: string, lastAssistantMsg: string): string[] {
  const topic = extractTopic(lastUserMsg) || extractTopic(lastAssistantMsg) || '该制度';

  const templates = [
    `${topic}的具体内容包括哪些？`,
    `${topic}的适用范围是什么？`,
    `${topic}有哪些关键要求和标准？`,
    `如何落实${topic}中的相关规定？`,
    `${topic}与哪些制度或规范相关联？`,
    `${topic}的执行流程和步骤是怎样的？`,
    `${topic}有哪些常见注意事项？`,
    `请详细解释${topic}的含义和背景`,
  ];

  // 确定性选取（基于 topic 字符串特征，同一主题始终返回相同推荐）
  const seed = topic.length + topic.charCodeAt(0);
  return [
    templates[seed % templates.length],
    templates[(seed + 3) % templates.length],
    templates[(seed + 5) % templates.length],
  ];
}

/** 打字机字符间隔（毫秒），控制逐字渲染速度 */
const TYPEWRITER_INTERVAL = 25;

// ============================================================================
// 工具函数
// ============================================================================

/** 生成唯一会话 ID */
function generateConvId(): string {
  return `conv_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

// ============================================================================
// 三点跳动加载动画组件
// ============================================================================

const dotBase: React.CSSProperties = {
  display: 'inline-block',
  width: 6,
  height: 6,
  borderRadius: '50%',
  backgroundColor: '#8c8c8c',
  marginRight: 4,
};

function ThinkingDots() {
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 4,
        padding: '4px 0',
      }}
    >
      <style>{`
        @keyframes thinking-bounce {
          0%, 80%, 100% { transform: translateY(0); opacity: 0.4; }
          40% { transform: translateY(-6px); opacity: 1; }
        }
        .thinking-dot:nth-child(1) { animation: thinking-bounce 1.2s infinite 0s; }
        .thinking-dot:nth-child(2) { animation: thinking-bounce 1.2s infinite 0.2s; }
        .thinking-dot:nth-child(3) { animation: thinking-bounce 1.2s infinite 0.4s; }
      `}</style>
      <span className="thinking-dot" style={dotBase} />
      <span className="thinking-dot" style={{ ...dotBase, marginRight: 0 }} />
      <span className="thinking-dot" style={{ ...dotBase, marginRight: 0 }} />
    </span>
  );
}

// ============================================================================
// 组件
// ============================================================================

function Chat() {
  // ---- 会话管理状态 ----
  const [conversations, setConversations] = useState<StoredConversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<string>('');

  // ---- 消息状态 ----
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [inputValue, setInputValue] = useState('');
  const [loading, setLoading] = useState(false);

  // ---- 来源展开状态（key 格式: `${msgId}_${sourceIndex}`） ----
  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set());

  // ---- 召回预览展开状态（key 为消息 ID） ----
  const [expandedRecallPreviews, setExpandedRecallPreviews] = useState<Set<string>>(new Set());

  // ---- RAG 配置抽屉可见性 ----
  const [drawerOpen, setDrawerOpen] = useState(false);

  // ---- 引用 ----
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const messageListRef = useRef<HTMLDivElement>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  // 打字机缓冲区
  const pendingTextRef = useRef<string>('');
  const typewriterTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const activeMsgIdRef = useRef<string>('');

  // ---- 来源折叠/展开切换 ----
  const toggleSourceExpand = useCallback((key: string) => {
    setExpandedSources((prev) => {
      const next = new Set(prev);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  }, []);

  // ---- 召回预览折叠/展开切换 ----
  const toggleRecallPreview = useCallback((msgId: string) => {
    setExpandedRecallPreviews((prev) => {
      const next = new Set(prev);
      if (next.has(msgId)) {
        next.delete(msgId);
      } else {
        next.add(msgId);
      }
      return next;
    });
  }, []);

  // ---- 辅助：获取当前会话 ----
  const activeConv = conversations.find((c) => c.id === activeConvId);

  // ==========================================================================
  // 初始化：从 localStorage 加载会话数据
  // ==========================================================================

  useEffect(() => {
    const saved = loadConversations();

    if (saved.length > 0) {
      // 恢复已有会话列表，选中最近更新的
      setConversations(saved);
      const latest = saved.reduce((a, b) =>
        (b.updatedAt || b.createdAt) > (a.updatedAt || a.createdAt) ? b : a,
      );
      setActiveConvId(latest.id);
      setMessages(loadMessages(latest.id));
    } else {
      // 无历史会话 → 自动创建默认会话
      const defaultConv: StoredConversation = {
        id: generateConvId(),
        title: '',
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      };
      setConversations([defaultConv]);
      setActiveConvId(defaultConv.id);
      saveConversations([defaultConv]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ==========================================================================
  // 滚动到底部
  // ==========================================================================

  const scrollToBottom = useCallback((smooth = true) => {
    if (messageListRef.current) {
      messageListRef.current.scrollTo({
        top: messageListRef.current.scrollHeight,
        behavior: smooth ? 'smooth' : 'auto',
      });
    }
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messages, scrollToBottom]);

  // ---- 组件卸载清理 ----
  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
      if (typewriterTimerRef.current) {
        clearInterval(typewriterTimerRef.current);
        typewriterTimerRef.current = null;
      }
    };
  }, []);

  // ==========================================================================
  // 打字机引擎
  // ==========================================================================

  const stopTypewriter = useCallback(() => {
    if (typewriterTimerRef.current) {
      clearInterval(typewriterTimerRef.current);
      typewriterTimerRef.current = null;
    }
  }, []);

  const flushPendingText = useCallback(() => {
    const remaining = pendingTextRef.current;
    if (!remaining) return;
    pendingTextRef.current = '';
    const msgId = activeMsgIdRef.current;
    if (!msgId) return;
    setMessages((prev) => {
      const updated = prev.map((msg) =>
        msg.id === msgId ? { ...msg, content: msg.content + remaining } : msg,
      );
      // 保存到 localStorage
      saveMessages(activeConvId, updated);
      return updated;
    });
  }, [activeConvId]);

  const startTypewriter = useCallback((msgId: string) => {
    activeMsgIdRef.current = msgId;
    if (typewriterTimerRef.current) return;

    typewriterTimerRef.current = setInterval(() => {
      const pending = pendingTextRef.current;
      if (pending.length === 0) return;

      const char = pending[0];
      pendingTextRef.current = pending.slice(1);

      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === msgId ? { ...msg, content: msg.content + char } : msg,
        ),
      );
    }, TYPEWRITER_INTERVAL);
  }, []);

  const pushToken = useCallback(
    (token: string, msgId: string) => {
      pendingTextRef.current += token;
      if (!typewriterTimerRef.current) {
        startTypewriter(msgId);
      }
    },
    [startTypewriter],
  );

  // ==========================================================================
  // 会话操作
  // ==========================================================================

  /** 新建会话 */
  const handleCreateConversation = useCallback(() => {
    // 先保存当前会话消息
    if (activeConvId) {
      saveMessages(activeConvId, messages);
    }

    stopTypewriter();
    pendingTextRef.current = '';
    abortControllerRef.current?.abort();

    const newConv: StoredConversation = {
      id: generateConvId(),
      title: '',
      createdAt: new Date().toISOString(),
      updatedAt: new Date().toISOString(),
    };

    const updated = [newConv, ...conversations];
    setConversations(updated);
    setActiveConvId(newConv.id);
    setMessages([]);
    setInputValue('');
    setLoading(false);
    saveConversations(updated);
  }, [activeConvId, conversations, messages, stopTypewriter]);

  /** 切换会话 */
  const handleSelectConversation = useCallback(
    (id: string) => {
      if (id === activeConvId) return;

      // 保存当前会话消息
      saveMessages(activeConvId, messages);

      stopTypewriter();
      pendingTextRef.current = '';
      abortControllerRef.current?.abort();

      setActiveConvId(id);
      setMessages(loadMessages(id));
      setInputValue('');
      setLoading(false);
    },
    [activeConvId, messages, stopTypewriter],
  );

  /** 删除会话 */
  const handleDeleteConversation = useCallback(
    (id: string) => {
      stopTypewriter();
      pendingTextRef.current = '';
      abortControllerRef.current?.abort();

      removeStoredConversation(id);
      const remaining = conversations.filter((c) => c.id !== id);

      if (remaining.length === 0) {
        // 删除最后一个 → 自动创建新会话
        const newConv: StoredConversation = {
          id: generateConvId(),
          title: '',
          createdAt: new Date().toISOString(),
          updatedAt: new Date().toISOString(),
        };
        setConversations([newConv]);
        setActiveConvId(newConv.id);
        setMessages([]);
        setInputValue('');
        setLoading(false);
        saveConversations([newConv]);
      } else {
        setConversations(remaining);
        saveConversations(remaining);
        // 如果删除的是当前活跃会话，切换到第一个
        if (id === activeConvId) {
          const next = remaining[0];
          setActiveConvId(next.id);
          setMessages(loadMessages(next.id));
          setInputValue('');
          setLoading(false);
        } else {
          setActiveConvId(activeConvId);
        }
      }
    },
    [activeConvId, conversations, stopTypewriter],
  );

  // ==========================================================================
  // 消息内容操作
  // ==========================================================================

  const setMessageContent = useCallback(
    (content: string, msgId: string) => {
      setMessages((prev) => {
        const updated = prev.map((msg) =>
          msg.id === msgId ? { ...msg, content } : msg,
        );
        // final 事件：用完整内容覆盖并持久化
        saveMessages(activeConvId, updated);
        return updated;
      });
    },
    [activeConvId],
  );

  const setMessageRetrieval = useCallback((count: number, msgId: string) => {
    setMessages((prev) =>
      prev.map((msg) =>
        msg.id === msgId ? { ...msg, retrievalCount: count } : msg,
      ),
    );
  }, []);

  const setMessageSources = useCallback(
    (sources: ChatSource[], msgId: string) => {
      setMessages((prev) => {
        const updated = prev.map((msg) =>
          msg.id === msgId ? { ...msg, sources } : msg,
        );
        // sources 就绪后持久化
        saveMessages(activeConvId, updated);
        return updated;
      });
    },
    [activeConvId],
  );

  // ==========================================================================
  // 反馈提交
  // ==========================================================================

  const setMessageFeedback = useCallback(
    (feedbackType: 'positive' | 'negative', msgId: string) => {
      setMessages((prev) => {
        const updated = prev.map((msg) =>
          msg.id === msgId ? { ...msg, feedback: feedbackType } : msg,
        );
        saveMessages(activeConvId, updated);
        return updated;
      });
    },
    [activeConvId],
  );

  const handleFeedback = useCallback(
    async (msgId: string, question: string, feedbackType: 'positive' | 'negative') => {
      const answerId = activeConv?.sessionId;

      if (!question || !answerId) {
        message.warning('无法提交反馈：缺少会话信息');
        return;
      }

      try {
        await feedbackApi.submit({
          question,
          answer_id: answerId,
          feedback_type: feedbackType,
        });
        setMessageFeedback(feedbackType, msgId);
      } catch (err: unknown) {
        const error = err as Error | undefined;
        // 业务错误已在 request 拦截器中弹窗，此处仅处理非业务错误
        if (error && !('__businessNotified' in error)) {
          message.error('反馈提交失败，请稍后重试');
        }
      }
    },
    [activeConv, setMessageFeedback],
  );

  // ==========================================================================
  // SSE 事件分发
  // ==========================================================================

  const handleStreamEvent = useCallback(
    (event: StreamEvent, assistantMsgId: string) => {
      switch (event.event) {
        case 'retrieval': {
          const data = event.data as RetrievalEventData;
          if (data.retrieval_count !== undefined) {
            setMessageRetrieval(data.retrieval_count, assistantMsgId);
          }
          break;
        }

        case 'sources': {
          const data = event.data as SourcesEventData;
          if (data.sources?.length) {
            setMessageSources(data.sources, assistantMsgId);
          }
          break;
        }

        case 'token': {
          const data = event.data as TokenEventData;
          if (data.token) {
            pushToken(data.token, assistantMsgId);
          }
          break;
        }

        case 'final': {
          stopTypewriter();
          const data = event.data as FinalEventData;
          if (data.answer) {
            setMessageContent(data.answer, assistantMsgId);
          }
          // 更新当前会话的 sessionId（用于多轮对话上下文）
          if (data.session_id && activeConvId) {
            setConversations((prev) => {
              const updated = prev.map((c) =>
                c.id === activeConvId ? { ...c, sessionId: data.session_id } : c,
              );
              saveConversations(updated);
              return updated;
            });
          }
          pendingTextRef.current = '';
          setLoading(false);
          break;
        }

        case 'error': {
          stopTypewriter();
          pendingTextRef.current = '';
          const data = event.data as ErrorEventData;
          const errorMsg = data.error || '问答处理异常，请稍后重试';
          setMessageContent(errorMsg, assistantMsgId);
          message.error(errorMsg);
          setLoading(false);
          break;
        }

        default:
          break;
      }
    },
    [pushToken, stopTypewriter, flushPendingText, setMessageContent, setMessageRetrieval, setMessageSources, activeConvId],
  );

  const handleStreamError = useCallback(
    (error: Error, assistantMsgId: string) => {
      console.error('[Stream Error]', error.message);
      stopTypewriter();
      pendingTextRef.current = '';

      setMessages((prev) => {
        const target = prev.find((m) => m.id === assistantMsgId);
        if (target && !target.content) {
          message.error('网络连接异常，请检查网络后重试');
          const updated = prev.map((msg) =>
            msg.id === assistantMsgId
              ? { ...msg, content: '网络异常，请稍后重试' }
              : msg,
          );
          saveMessages(activeConvId, updated);
          return updated;
        }
        return prev;
      });
      setLoading(false);
    },
    [stopTypewriter, activeConvId],
  );

  // ==========================================================================
  // 发送消息
  // ==========================================================================

  const handleSend = useCallback((overrideQuestion?: string) => {
    const question = (overrideQuestion ?? inputValue).trim();
    if (!question || loading || !activeConvId) return;

    setInputValue('');
    setLoading(true);

    pendingTextRef.current = '';
    stopTypewriter();

    const userMsgId = `user_${Date.now()}`;
    const assistantMsgId = `assistant_${Date.now() + 1}`;
    const now = new Date().toISOString();

    const isFirstMessage = messages.length === 0;

    const userMsg: ChatMessage = {
      id: userMsgId,
      role: 'user',
      content: question,
      timestamp: now,
    };
    const assistantMsg: ChatMessage = {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      timestamp: now,
    };

    const updatedMessages = [...messages, userMsg, assistantMsg];
    setMessages(updatedMessages);

    // 立即持久化消息（含占位 assistant 消息）
    saveMessages(activeConvId, updatedMessages);

    // 更新会话标题（首条消息）和时间戳
    setConversations((prev) => {
      const updated = prev.map((c) => {
        if (c.id !== activeConvId) return c;
        return {
          ...c,
          title: isFirstMessage ? (question.length > 30 ? question.slice(0, 30) + '…' : question) : c.title,
          updatedAt: now,
        };
      });
      saveConversations(updated);
      return updated;
    });

    // 获取当前会话的 sessionId（用于多轮对话上下文）
    const currentSessionId = activeConv?.sessionId;

    const controller = chatApi.streamChat(
      { question, session_id: currentSessionId },
      {
        onMessage: (event: StreamEvent) => handleStreamEvent(event, assistantMsgId),
        onError: (error: Error) => handleStreamError(error, assistantMsgId),
        onComplete: () => {
          stopTypewriter();
          flushPendingText();
          setLoading(false);
        },
      },
    );

    abortControllerRef.current = controller;
  }, [inputValue, loading, activeConvId, messages, activeConv, stopTypewriter, flushPendingText, handleStreamEvent, handleStreamError]);

  // ==========================================================================
  // 轻量 Agent 工具 — 快捷工具按钮点击处理
  // ==========================================================================

  /** 点击工具按钮：自动填入专属 Prompt 并发起流式提问 */
  const handleToolClick = useCallback(
    (tool: AgentTool) => {
      if (loading) {
        message.warning('当前正在生成回答，请等待完成后再使用工具');
        return;
      }
      // 直接以工具 Prompt 作为问题发起提问
      handleSend(tool.prompt);
    },
    [loading, handleSend],
  );

  // ==========================================================================
  // 清空当前会话
  // ==========================================================================

  const handleClearChat = useCallback(() => {
    stopTypewriter();
    pendingTextRef.current = '';
    abortControllerRef.current?.abort();
    setMessages([]);
    setInputValue('');
    setLoading(false);
    saveMessages(activeConvId, []);

    // 重置会话标题
    setConversations((prev) => {
      const updated = prev.map((c) =>
        c.id === activeConvId
          ? { ...c, title: '', updatedAt: new Date().toISOString(), sessionId: undefined }
          : c,
      );
      saveConversations(updated);
      return updated;
    });

    message.success('当前对话已清空');
  }, [stopTypewriter, activeConvId]);

  // ---- 键盘 ----
  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        if (!e.nativeEvent.isComposing) {
          handleSend();
        }
      }
    },
    [handleSend],
  );

  // ---- 格式化时间戳 ----
  const formatTime = (iso: string) => {
    try {
      const d = new Date(iso);
      return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
    } catch {
      return '';
    }
  };

  // ---- 相关问题推荐（回答完成后根据上下文生成） ----
  const relatedQuestions = useMemo(() => {
    if (loading || messages.length === 0) return [] as string[];
    const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant');
    const lastUser = [...messages].reverse().find((m) => m.role === 'user');
    if (!lastAssistant?.content || !lastUser?.content) return [] as string[];
    return generateRelatedQuestions(lastUser.content, lastAssistant.content);
  }, [messages, loading]);

  // ==========================================================================
  // 渲染：空状态
  // ==========================================================================

  const renderEmptyState = () => (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        height: '100%',
        gap: 20,
        paddingBottom: 60,
      }}
    >
      <div
        style={{
          width: 88,
          height: 88,
          borderRadius: '50%',
          background: 'linear-gradient(135deg, #f0f5ff 0%, #e6f4ff 100%)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <CommentOutlined
          style={{
            fontSize: 40,
            color: '#1677ff',
            opacity: 0.7,
          }}
        />
      </div>
      <div style={{ textAlign: 'center' }}>
        <Title
          level={4}
          style={{
            marginBottom: 8,
            color: '#595959',
            fontWeight: 500,
          }}
        >
          开始智能问答
        </Title>
        <Text style={{ fontSize: 14, color: '#bfbfbf', lineHeight: 1.8 }}>
          请先在
          <span style={{ color: '#1677ff', fontWeight: 500 }}>知识库管理</span>
          中上传文档，
          <br />
          即可向 AI 提出相关问题，获取精准答案
        </Text>
      </div>
    </div>
  );

  // ==========================================================================
  // 渲染：对话列表
  // ==========================================================================

  // ==========================================================================
  // 渲染：对话列表（含 Markdown 渲染 + 引用来源区）
  // ==========================================================================

  const renderMessages = () =>
    messages.map((msg, i) => {
      const isUser = msg.role === 'user';
      const isStreaming = msg.role === 'assistant' && !msg.content && loading;

      // 获取该 AI 回答对应的用户问题（用于反馈提交）
      const prevMsg = i > 0 ? messages[i - 1] : null;
      const userQuestion = !isUser ? (prevMsg?.role === 'user' ? prevMsg.content : '') : '';

      return (
        <div
          key={msg.id}
          style={{
            ...MESSAGE_ROW_STYLE,
            justifyContent: isUser ? 'flex-end' : 'flex-start',
          }}
        >
          <div style={isUser ? USER_BUBBLE_STYLE : ASSISTANT_BUBBLE_STYLE}>
            <span
              style={{
                ...ROLE_LABEL_STYLE,
                color: isUser ? 'rgba(255,255,255,0.7)' : '#8c8c8c',
              }}
            >
              {isUser ? '我' : 'AI 助手'}
            </span>

            {/* 检索提示 */}
            {!isUser &&
              msg.retrievalCount !== undefined &&
              msg.retrievalCount > 0 && (
                <div style={RETRIEVAL_HINT_STYLE}>
                  📚 已检索到 {msg.retrievalCount} 条相关知识库内容
                </div>
              )}

            {/* 消息正文 */}
            {msg.content ? (
              isUser ? (
                <span>{msg.content}</span>
              ) : (
                <div style={{ whiteSpace: 'normal' }}>
                  {renderMarkdown(msg.content)}
                </div>
              )
            ) : isStreaming ? (
              <ThinkingDots />
            ) : null}

            {/* 召回预览切换按钮（仅在回答完成且有来源时显示） */}
            {!isUser &&
              !isStreaming &&
              msg.sources &&
              msg.sources.length > 0 && (
                <div style={{ marginTop: 10 }}>
                  <span
                    style={RECALL_TOGGLE_BTN_STYLE}
                    onClick={() => toggleRecallPreview(msg.id)}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.background = '#f0f5ff';
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.background = 'transparent';
                    }}
                  >
                    {expandedRecallPreviews.has(msg.id) ? (
                      <>🔍 收起检索原文 ▾</>
                    ) : (
                      <>🔍 查看检索原文 ▸</>
                    )}
                  </span>

                  {/* 召回原文预览面板 */}
                  {expandedRecallPreviews.has(msg.id) && (
                    <div style={RECALL_PANEL_STYLE}>
                      <div style={RECALL_HEADER_STYLE}>
                        <span>
                          📋 知识库检索原文（共 {msg.sources.length} 条）
                        </span>
                        <span
                          style={{ fontSize: 11, color: '#8c8c8c', fontWeight: 400 }}
                        >
                          相似度降序排列
                        </span>
                      </div>
                      {msg.sources.map((src, idx) => (
                        <div key={`${msg.id}_recall_${src.index}`} style={RECALL_CHUNK_CARD_STYLE}>
                          <div style={RECALL_CHUNK_META_STYLE}>
                            <span style={RECALL_INDEX_BADGE_STYLE}>
                              #{idx + 1}
                            </span>
                            <span style={{ fontWeight: 500, color: '#262626' }}>
                              {src.filename}
                            </span>
                            <span style={{ color: '#bfbfbf' }}>
                              匹配序号 [{src.index}]
                            </span>
                          </div>
                          <div
                            style={{
                              fontSize: 12,
                              color: '#595959',
                              lineHeight: 1.7,
                              whiteSpace: 'pre-wrap',
                              wordBreak: 'break-word',
                            }}
                          >
                            {src.content}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

            {/* 引用来源区（仅在回答完成且有来源时显示） */}
            {!isUser &&
              !isStreaming &&
              msg.sources &&
              msg.sources.length > 0 && (
                <div style={SOURCES_SECTION_STYLE}>
                  <div style={SOURCES_HEADER_STYLE}>
                    📎 引用来源 ({msg.sources.length})
                  </div>
                  {msg.sources.map((src) => {
                    const srcKey = `${msg.id}_${src.index}`;
                    const expanded = expandedSources.has(srcKey);
                    return (
                      <div key={srcKey}>
                        <div
                          style={{
                            ...SOURCE_ITEM_STYLE,
                            background: expanded ? '#f0f5ff' : 'transparent',
                          }}
                          onClick={() => toggleSourceExpand(srcKey)}
                          onMouseEnter={(e) => {
                            if (!expanded)
                              e.currentTarget.style.background = '#fafafa';
                          }}
                          onMouseLeave={(e) => {
                            if (!expanded)
                              e.currentTarget.style.background = 'transparent';
                          }}
                        >
                          <span style={{ flex: 1, minWidth: 0 }}>
                            <span
                              style={{
                                color: '#1677ff',
                                fontWeight: 500,
                                marginRight: 4,
                              }}
                            >
                              [{src.index}]
                            </span>
                            {src.filename}
                          </span>
                          <span
                            style={{
                              marginLeft: 8,
                              color: '#bfbfbf',
                              fontSize: 10,
                              flexShrink: 0,
                            }}
                          >
                            {expanded ? '▾' : '▸'}
                          </span>
                        </div>
                        {expanded && (
                          <div style={SOURCE_CONTENT_STYLE}>
                            {src.content}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

            {/* 反馈按钮（仅 AI 回答完成时显示，单条回答仅可提交一次） */}
            {!isUser && !isStreaming && msg.content && (
              <div style={FEEDBACK_ROW_STYLE}>
                {msg.feedback ? (
                  <span style={FEEDBACK_DONE_STYLE}>
                    <LikeOutlined />
                    已反馈 · {msg.feedback === 'positive' ? '有用' : '无用'}
                  </span>
                ) : (
                  <>
                    <span style={{ fontSize: 12, color: '#bfbfbf', marginRight: 2 }}>
                      有帮助吗？
                    </span>
                    <span
                      style={FEEDBACK_BTN_STYLE}
                      onClick={() => handleFeedback(msg.id, userQuestion, 'positive')}
                      onMouseEnter={(e) => {
                        e.currentTarget.style.borderColor = '#1677ff';
                        e.currentTarget.style.color = '#1677ff';
                        e.currentTarget.style.background = '#f0f5ff';
                      }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.borderColor = '#e0e0e0';
                        e.currentTarget.style.color = '#8c8c8c';
                        e.currentTarget.style.background = '#fff';
                      }}
                    >
                      <LikeOutlined /> 有用
                    </span>
                    <span
                      style={FEEDBACK_BTN_STYLE}
                      onClick={() => handleFeedback(msg.id, userQuestion, 'negative')}
                      onMouseEnter={(e) => {
                        e.currentTarget.style.borderColor = '#ff4d4f';
                        e.currentTarget.style.color = '#ff4d4f';
                        e.currentTarget.style.background = '#fff2f0';
                      }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.borderColor = '#e0e0e0';
                        e.currentTarget.style.color = '#8c8c8c';
                        e.currentTarget.style.background = '#fff';
                      }}
                    >
                      <DislikeOutlined /> 无用
                    </span>
                  </>
                )}
              </div>
            )}

            {/* 时间戳 */}
            <span
              style={{
                ...TIME_LABEL_STYLE,
                color: isUser ? 'rgba(255,255,255,0.65)' : '#bfbfbf',
              }}
            >
              {formatTime(msg.timestamp)}
            </span>
          </div>
        </div>
      );
    });

  // ==========================================================================
  // 渲染
  // ==========================================================================

  return (
    <div style={PAGE_STYLE}>
      {/* ================================================================ */}
      {/* 左侧：会话侧边栏                                                  */}
      {/* ================================================================ */}
      <ConversationSidebar
        conversations={conversations}
        activeId={activeConvId}
        onSelect={handleSelectConversation}
        onDelete={handleDeleteConversation}
        onCreate={handleCreateConversation}
      />

      {/* ================================================================ */}
      {/* 右侧：聊天区域                                                    */}
      {/* ================================================================ */}
      <div style={CHAT_AREA_STYLE}>
        {/* 会话标题栏（消息计数 + 设置 + 清空按钮） */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            padding: '12px 24px 8px',
            borderBottom: '1px solid #fafafa',
          }}
        >
          <Text
            style={{
              fontSize: 13,
              color: '#8c8c8c',
              fontWeight: 500,
            }}
          >
            {messages.length > 0 ? `共 ${messages.length} 条消息` : ''}
          </Text>
          <Space size={4}>
            <Button
              type="text"
              size="small"
              icon={<SettingOutlined />}
              style={{
                color: '#8c8c8c',
                fontSize: 13,
                borderRadius: 6,
              }}
              onClick={() => setDrawerOpen(true)}
            >
              RAG 配置
            </Button>
            {messages.length > 0 && (
              <Popconfirm
                title="清空当前对话"
                description="确定要清空当前会话的所有消息吗？此操作不可撤销。"
                onConfirm={handleClearChat}
                okText="确定清空"
                cancelText="取消"
                placement="bottomRight"
              >
                <Button
                  type="text"
                  size="small"
                  icon={<DeleteOutlined />}
                  style={{
                    color: '#8c8c8c',
                    fontSize: 13,
                    borderRadius: 6,
                  }}
                >
                  清空对话
                </Button>
              </Popconfirm>
            )}
          </Space>
        </div>

        {/* 消息列表 */}
        <div ref={messageListRef} style={MESSAGE_LIST_STYLE}>
          {messages.length === 0 ? renderEmptyState() : renderMessages()}

          {/* 相关问题推荐（回答完成后显示） */}
          {!loading && relatedQuestions.length > 0 && (
            <div style={RELATED_SECTION_STYLE}>
              <div style={RELATED_HEADER_STYLE}>
                💡 您可能还想问
              </div>
              <div style={RELATED_TAGS_WRAP_STYLE}>
                {relatedQuestions.map((q, i) => (
                  <span
                    key={i}
                    style={RELATED_TAG_STYLE}
                    onClick={() => setInputValue(q)}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.background = '#e6f4ff';
                      e.currentTarget.style.borderColor = '#91caff';
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.background = '#f0f5ff';
                      e.currentTarget.style.borderColor = '#d6e4ff';
                    }}
                  >
                    {q}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* 轻量 Agent 工具按钮栏 */}
        <div style={TOOL_BAR_STYLE}>
          <span
            style={{
              fontSize: 12,
              color: '#bfbfbf',
              marginRight: 4,
              display: 'inline-flex',
              alignItems: 'center',
              fontWeight: 500,
              letterSpacing: 0.5,
            }}
          >
            ⚡ 快捷工具
          </span>
          {AGENT_TOOLS.map((tool) => (
            <Tooltip key={tool.key} title={tool.tooltip} placement="top">
              <span
                style={TOOL_BUTTON_BASE_STYLE}
                onClick={() => handleToolClick(tool)}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = tool.color;
                  e.currentTarget.style.color = '#fff';
                  e.currentTarget.style.borderColor = tool.color;
                  e.currentTarget.style.boxShadow = `0 2px 8px 0 ${tool.color}33`;
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = '#fafafa';
                  e.currentTarget.style.color = '#595959';
                  e.currentTarget.style.borderColor = 'transparent';
                  e.currentTarget.style.boxShadow = 'none';
                }}
              >
                {tool.icon}
                {tool.label}
              </span>
            </Tooltip>
          ))}
        </div>

        {/* 输入区域 */}
        <div style={INPUT_AREA_STYLE}>
          <Input.TextArea
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="请输入您的问题，按 Enter 发送，Shift+Enter 换行…"
            autoSize={{ minRows: 2, maxRows: 5 }}
            disabled={loading}
            style={{
              flex: 1,
              borderRadius: 8,
              fontSize: 14,
              lineHeight: 1.6,
              resize: 'none',
            }}
          />
          <Button
            type="primary"
            icon={<SendOutlined />}
            onClick={() => handleSend()}
            loading={loading}
            disabled={!inputValue.trim()}
            style={{
              borderRadius: 8,
              minWidth: 80,
              height: 42,
              fontSize: 14,
              fontWeight: 500,
              boxShadow: inputValue.trim()
                ? '0 2px 6px 0 rgba(22, 119, 255, 0.25)'
                : 'none',
              transition: 'all 0.2s ease',
            }}
          >
            发送
          </Button>
        </div>
      </div>

      {/* RAG 全局配置抽屉 */}
      <RAGConfigDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
      />
    </div>
  );
}

export default Chat;
