// 运行记录页面测试用的接口样例，类型与 lib/types.ts 一致。
import type { AgentRunDetail, AgentRunList, AgentRunSession } from "@/lib/types";

export function makeSession(overrides: Partial<AgentRunSession> = {}): AgentRunSession {
  return {
    session_id: "sess-1",
    user_id: "B01",
    user_role: "buyer",
    mode: "agentcore",
    prompt_version: "v3",
    model_id: "us.amazon.nova-2-lite-v1:0",
    started_at: "2026-12-08T10:00:00+08:00",
    last_active_at: "2026-12-08T10:01:00+08:00",
    turn_count: 2,
    total_input_tokens: 6400,
    total_output_tokens: 800,
    status: "ok",
    ...overrides,
  };
}

export function makeRunList(overrides: Partial<AgentRunList> = {}): AgentRunList {
  return { items: [makeSession()], page: 1, page_size: 50, total: 1, ...overrides };
}

export function makeRunDetail(): AgentRunDetail {
  return {
    session: makeSession(),
    turns: [
      {
        turn_id: 12,
        turn_no: 2,
        user_message: "那就生成草稿",
        reply: "已生成草稿 QM-20261207-0001，请本人确认。",
        may_draft: true,
        po_no: "QM-20261207-0001",
        trace_id: "1-trace-2",
        status: "ok",
        error: null,
        duration_ms: 3200,
        input_tokens: 3300,
        output_tokens: 300,
        created_at: "2026-12-08T10:01:00+08:00",
        steps: [
          {
            step_id: 22,
            seq: 2,
            type: "tool",
            name: "create_draft",
            input_summary: '{"supplier_id": "S01"}',
            output_summary: "QM-20261207-0001 合计 8060.00",
            started_at: "2026-12-08T10:01:01+08:00",
            duration_ms: 300,
            input_tokens: null,
            output_tokens: null,
            error: null,
          },
          {
            step_id: 21,
            seq: 1,
            type: "model",
            name: "us.amazon.nova-2-lite-v1:0",
            input_summary: "那就生成草稿",
            output_summary: "调用 create_draft",
            started_at: "2026-12-08T10:01:00+08:00",
            duration_ms: 1500,
            input_tokens: 1600,
            output_tokens: 40,
            error: null,
          },
        ],
      },
      {
        turn_id: 11,
        turn_no: 1,
        user_message: "北岸布艺怎么凑单？",
        reply: "合计 8,060 元",
        may_draft: false,
        po_no: null,
        trace_id: null,
        status: "error",
        error: "工具超时",
        duration_ms: 900,
        input_tokens: 3100,
        output_tokens: 500,
        created_at: "2026-12-08T10:00:00+08:00",
        steps: [],
      },
    ],
  };
}
