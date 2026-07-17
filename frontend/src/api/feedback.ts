import request from './request';

// ============================================================================
// 问答反馈 API 客户端
//
// 对应后端: backend/app/api/feedback.py → POST /api/feedback/submit
// ============================================================================

/** 反馈提交请求参数 */
export interface FeedbackSubmitParams {
  /** 用户原始问题文本 */
  question: string;
  /** 关联的问答会话标识（对应 chat 接口的 session_id） */
  answer_id: string;
  /** 反馈类型：positive=正向（有用）/ negative=负向（无用） */
  feedback_type: 'positive' | 'negative';
}

/** 反馈提交成功响应 */
export interface FeedbackSubmitResponse {
  /** 反馈记录唯一标识 */
  feedback_id: string;
}

const feedbackApi = {
  /**
   * 提交问答反馈
   *
   * POST /api/feedback/submit — 对某次问答结果提交正向或负向反馈。
   * 需要登录态（自动携带 JWT 令牌）。
   *
   * @param params 反馈参数（question / answer_id / feedback_type）
   * @returns 反馈提交结果（含 feedback_id）
   */
  async submit(params: FeedbackSubmitParams): Promise<FeedbackSubmitResponse> {
    const res = await request.post('/feedback/submit', params);
    // request 拦截器已解包 AxiosResponse → { code, message, data }
    if (res && typeof res === 'object' && 'code' in res) {
      const body = res as Record<string, unknown>;
      if (body.code === 200) {
        return body.data as FeedbackSubmitResponse;
      }
      throw new Error(String(body.message || '反馈提交失败'));
    }
    return res as unknown as FeedbackSubmitResponse;
  },
};

export default feedbackApi;
