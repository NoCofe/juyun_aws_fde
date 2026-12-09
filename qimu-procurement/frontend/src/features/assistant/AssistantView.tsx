"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { askAssistant } from "@/lib/endpoints";
import { errorText } from "@/lib/errorText";
import type { AssistantChatResponse } from "@/lib/types";
import { formatDuration, toolLabel } from "../agent-runs/runLabels";
import { McpAccess } from "./McpAccess";
import { safeAssistantHref, safeSourceHref, type AssistantRole } from "./safeHref";

const MAX_MESSAGE_LENGTH = 1000;
const MAX_CONTEXT_LENGTH = 128;
const SESSION_ID = /^[A-Za-z0-9_-]{1,128}$/;
const DATA_TIME = /数据截至\s*(\d{4}-\d{2}-\d{2}\s*\d{2}:\d{2})/;
const DRAFT_HREF = /^\/orders\/[A-Za-z0-9][A-Za-z0-9_-]*$/;
const FALLBACK_PAGES = {
  buyer: [
    { href: "/replenishment", label: "今日补货", testId: "assistant-fallback-replenishment-link" },
    { href: "/orders", label: "我的采购单", testId: "assistant-fallback-orders-link" },
  ],
  manager: [{ href: "/approvals", label: "待审批", testId: "assistant-fallback-approvals-link" }],
} as const;
const suggestionsByRole = {
  buyer: [
    { title: "今日补货", prompt: "今天该补哪些货？", hint: "查看负责供应商的补货建议" },
    { title: "凑单方案", prompt: "北岸布艺怎么凑单？", hint: "了解补货明细和选品理由" },
    {
      title: "采购知识 · 起订门槛",
      prompt: "MOQ 和 MOA 有什么区别？",
      hint: "区分最低订购量和起订金额",
    },
    { title: "审批规则", prompt: "多少钱的采购单要经理批？", hint: "查看公司制度和出处" },
    { title: "采购单进度", prompt: "我的采购单批了没有？", hint: "查询订单和录入状态" },
  ],
  manager: [
    { title: "待审批采购单", prompt: "今天有哪些单等我批？", hint: "查看单号、供应商和判定金额" },
    {
      title: "采购知识 · 三单匹配",
      prompt: "什么是三单匹配？",
      hint: "了解订单、收货和发票如何核对",
    },
    { title: "审批规则", prompt: "多少钱的采购单要经理批？", hint: "查看公司制度和出处" },
  ],
} as const;

type Message =
  | { id: number; kind: "user"; content: string }
  | { id: number; kind: "assistant"; answer: AssistantChatResponse };

function AssistantAnswer({ answer, role }: { answer: AssistantChatResponse; role: AssistantRole }) {
  const sources = (Array.isArray(answer.sources) ? answer.sources : []).filter(
    (source) => source && typeof source.title === "string" && source.title.trim(),
  );
  const seen = new Set<string>();
  const links = (Array.isArray(answer.links) ? answer.links : []).flatMap((link) => {
    const href = safeAssistantHref(link?.href, role);
    if (!href || typeof link?.label !== "string" || !link.label.trim() || seen.has(href)) return [];
    seen.add(href);
    return [{ href, label: link.label }];
  });

  const dataTime = DATA_TIME.exec(answer.reply)?.[1];
  const stale = answer.reply.includes("数据可能过期");
  const tools = (Array.isArray(answer.steps) ? answer.steps : []).filter(
    (step) => step?.type === "tool" && typeof step.name === "string" && step.name,
  );
  const hasDraft = role === "buyer" && links.some(({ href }) => DRAFT_HREF.test(href));

  return (
    <>
      <p className="qm-assistant-message-text">{answer.reply}</p>
      {dataTime || stale ? (
        <p
          className={`qm-assistant-data-time${stale ? " qm-assistant-data-stale" : ""}`}
          data-testid="assistant-data-time"
        >
          {dataTime ? `数据截至 ${dataTime}` : null}
          {stale ? `${dataTime ? "；" : ""}数据可能过期，请留意同步时间` : null}
        </p>
      ) : null}
      {hasDraft ? (
        <Alert tone="info" testId="assistant-draft-notice">
          草稿已生成，助手不会替你提交。请打开采购单页面核对后本人确认。
        </Alert>
      ) : null}
      {tools.length ? (
        <section
          className="qm-assistant-steps"
          aria-label="本轮用到的工具"
          data-testid="assistant-steps"
        >
          <h3>本轮用到的工具</h3>
          <ul>
            {tools.map((step, i) => (
              <li key={i}>
                <strong>{toolLabel(step.name)}</strong>
                <span>
                  {step.name} · {formatDuration(step.duration_ms)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {sources.length ? (
        <section className="qm-assistant-sources" aria-label="依据">
          <h3>依据</h3>
          <ul>
            {sources.map((source, i) => {
              const href = safeSourceHref(source.url);
              return (
                <li key={i}>
                  <strong>{source.title}</strong>
                  {typeof source.reference === "string" && source.reference ? (
                    <span>{source.reference}</span>
                  ) : null}
                  {href ? (
                    <a
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label={`查看原文：${source.title}（在新标签页打开）`}
                    >
                      查看原文 <span aria-hidden="true">↗</span>
                    </a>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}
      {links.length ? (
        <ul className="qm-assistant-links" aria-label="相关工作页面">
          {links.map(({ href, label }) => (
            <li key={href}>
              <Link href={href} prefetch={false}>
                {label} <span aria-hidden="true">→</span>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </>
  );
}

export function AssistantView({ role }: { role: AssistantRole }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const context = useRef<string | null>(null);
  const sessionId = useRef<string | null>(null);
  const requestInFlight = useRef(false);
  const nextId = useRef(0);
  const transcript = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const log = transcript.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [messages, pending, error]);

  function clearConversation() {
    if (requestInFlight.current) return;
    context.current = null;
    sessionId.current = null;
    setInput("");
    setMessages([]);
    setError(null);
    composer.current?.focus();
  }

  async function send() {
    const question = input.trim();
    if (!question || question.length > MAX_MESSAGE_LENGTH || requestInFlight.current) return;
    requestInFlight.current = true;
    setPending(true);
    setError(null);
    const userId = nextId.current++;
    setMessages((current) => [...current, { id: userId, kind: "user", content: question }]);
    setInput("");
    try {
      const answer = await askAssistant(question, context.current, sessionId.current);
      if (typeof answer?.reply !== "string" || !answer.reply.trim()) {
        throw new Error("Missing assistant reply");
      }
      const { context: nextContext, session_id: nextSession, ...visibleAnswer } = answer;
      context.current =
        typeof nextContext === "string" && nextContext.length <= MAX_CONTEXT_LENGTH
          ? nextContext
          : null;
      if (typeof nextSession === "string" && SESSION_ID.test(nextSession)) {
        sessionId.current = nextSession;
      }
      const assistantId = nextId.current++;
      setMessages((current) => [
        ...current,
        { id: assistantId, kind: "assistant", answer: visibleAnswer },
      ]);
    } catch (cause) {
      setError(errorText(cause, "没有收到答复，请稍后再试。"));
    } finally {
      requestInFlight.current = false;
      setPending(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send();
  }

  function handleKeys(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key !== "Enter" ||
      event.shiftKey ||
      event.nativeEvent.isComposing ||
      event.keyCode === 229
    )
      return;
    event.preventDefault();
    void send();
  }

  function insertQuestion(question: string) {
    setInput(question);
    composer.current?.focus();
  }

  return (
    <div className="qm-assistant">
      <header className="qm-assistant-intro">
        <div>
          <p className="qm-assistant-eyebrow">栖木采购 · 对话工作台</p>
          <h1>采购助手</h1>
          <p className="qm-secondary">用自然语言查数据、看规则，了解下一步怎么做。</p>
        </div>
        <Button
          variant="secondary"
          onClick={clearConversation}
          disabled={pending || (!messages.length && !input)}
          testId="assistant-new-conversation"
        >
          新对话
        </Button>
      </header>

      <div className="qm-assistant-layout">
        <section className="qm-assistant-workspace" aria-label="采购助手对话">
          {/* 构建时写入：线上后端连 AgentCore STAGING 端点时提示用户 */}
          {process.env.NEXT_PUBLIC_QM_AGENT_CHANNEL === "STAGING" ? (
            <Alert tone="warning" testId="assistant-staging-notice">
              预发版本，未通过发布门禁：回答仅供试用，以采购单页面为准。
            </Alert>
          ) : null}
          <div
            ref={transcript}
            className="qm-assistant-transcript"
            tabIndex={0}
            aria-label="对话记录"
          >
            {!messages.length ? (
              <div className="qm-assistant-welcome">
                <span className="qm-assistant-mark">
                  <Icon name="box" size={24} />
                </span>
                <h2>今天想了解什么？</h2>
                <p className="qm-secondary">可以直接提问，也可以从下面选一个问题。</p>
                <div className="qm-assistant-questions" aria-label="推荐问题">
                  {suggestionsByRole[role].map(({ title, hint, prompt }) => (
                    <button key={title} type="button" onClick={() => insertQuestion(prompt)}>
                      <strong>{title}</strong>
                      <span>{hint}</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
            <ol
              className="qm-assistant-log"
              role="log"
              aria-label="消息"
              aria-relevant="additions text"
            >
              {messages.map((message) => (
                <li key={message.id} data-kind={message.kind}>
                  <p className="qm-assistant-message-role">
                    {message.kind === "user" ? "你" : "采购助手"}
                  </p>
                  <div className="qm-assistant-bubble">
                    {message.kind === "assistant" ? (
                      <AssistantAnswer answer={message.answer} role={role} />
                    ) : (
                      <p className="qm-assistant-message-text">{message.content}</p>
                    )}
                  </div>
                </li>
              ))}
            </ol>
            {pending ? (
              <p className="qm-assistant-pending" role="status">
                <Icon name="clock" /> 正在处理问题…
              </p>
            ) : null}
            {error ? (
              <Alert tone="danger" testId="assistant-error">
                <p>{error}</p>
                <p className="qm-assistant-fallback" data-testid="assistant-error-fallback">
                  助手暂时无法回答时，可以直接使用：
                  {FALLBACK_PAGES[role].map(({ href, label, testId }) => (
                    <Link key={href} href={href} prefetch={false} data-testid={testId}>
                      {label}
                    </Link>
                  ))}
                </p>
              </Alert>
            ) : null}
          </div>

          <form className="qm-assistant-composer" onSubmit={handleSubmit}>
            <label htmlFor="assistant-input">你的问题</label>
            <textarea
              ref={composer}
              className="qm-input"
              id="assistant-input"
              value={input}
              placeholder="例如：多少钱的采购单要经理批？"
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={handleKeys}
              maxLength={MAX_MESSAGE_LENGTH}
              rows={2}
              aria-describedby="assistant-input-help"
            />
            <div className="qm-assistant-composer-actions">
              <p className="qm-note" id="assistant-input-help">
                Enter 发送 · Shift + Enter 换行
              </p>
              <Button
                type="submit"
                busy={pending}
                busyText="发送中"
                disabled={!input.trim()}
                testId="assistant-send-button"
              >
                发送
              </Button>
            </div>
          </form>
        </section>

        <aside className="qm-assistant-guide" aria-label="采购助手使用指南">
          <div>
            <span className="qm-assistant-guide-icon">
              <Icon name="info" size={19} />
            </span>
            <h2>使用指南</h2>
          </div>
          <ul>
            <li>助手只在当前账号的权限范围内查询。</li>
            <li>通用采购知识和模拟示例仅供参考，不会改变你的采购单。</li>
            <li>答复会单独列出制度依据和相关页面；公开资料有原文链接时可打开核对。</li>
            <li>
              {role === "buyer"
                ? "可以请助手生成草稿；确认提交必须由本人在采购单页面操作。"
                : "批准和驳回必须由经理在审批页面操作。"}
            </li>
          </ul>
          <Link href={role === "buyer" ? "/orders" : "/approvals"}>
            {role === "buyer" ? "前往我的采购单" : "前往待审批"} <span aria-hidden="true">→</span>
          </Link>
          <McpAccess />
        </aside>
      </div>
    </div>
  );
}
