"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { PageHeading } from "@/components/PageHeading";
import { Skeleton } from "@/components/Skeleton";
import { ErrorState, ForbiddenState } from "@/components/States";
import {
  getSimulationState,
  importWmsPoLine,
  resetSimulation,
  setCheckDate,
  simulateSync,
} from "@/lib/endpoints";
import { errorText, isForbidden } from "@/lib/errorText";
import { formatDate, formatDateTime } from "@/lib/format";
import { useApiData } from "@/lib/useApiData";

/** 业务时区：模拟时间都按北京时间 +08:00（契约示例 2026-12-07T06:00:00+08:00） */
const BUSINESS_TZ = "+08:00";

type Feedback = { tone: "success" | "danger"; text: string } | null;

/** 执行一次操作并给出成功或失败提示 */
function useAction(onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setFeedback(null);
    try {
      setFeedback({ tone: "success", text: await action() });
      onDone();
    } catch (cause) {
      setFeedback({ tone: "danger", text: errorText(cause, "操作没有完成，请稍后重试") });
    } finally {
      setBusy(false);
    }
  }
  return { busy, feedback, run };
}

function FeedbackAlert({ feedback, testId }: { feedback: Feedback; testId: string }) {
  if (!feedback) return null;
  return (
    <Alert tone={feedback.tone} testId={testId}>
      {feedback.text}
    </Alert>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="qm-card">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

function SyncSection({ initial, onDone }: { initial: string; onDone: () => void }) {
  const [value, setValue] = useState(initial.slice(0, 16));
  const { busy, feedback, run } = useAction(onDone);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      const result = await simulateSync(`${value}:00${BUSINESS_TZ}`);
      const voided = result?.voided_drafts;
      return voided === undefined ? "已同步" : `已同步，作废了 ${voided} 张草稿`;
    });
  }

  return (
    <Section title="1 模拟数据同步">
      <form className="qm-row" onSubmit={handleSubmit} style={{ alignItems: "flex-end" }}>
        <div className="qm-field">
          <label htmlFor="sim-sync-at">同步到（北京时间）</label>
          <input
            id="sim-sync-at"
            className="qm-input"
            type="datetime-local"
            autoFocus
            required
            value={value}
            onChange={(event) => setValue(event.target.value)}
            data-testid="simulation-sync-input"
          />
        </div>
        <Button
          type="submit"
          busy={busy}
          busyText="正在同步"
          disabled={!value}
          testId="simulation-sync-button"
        >
          执行同步
        </Button>
      </form>
      <p className="qm-note">前一天没确认的草稿会作废；已录入 WMS 的行进入在途。</p>
      <FeedbackAlert feedback={feedback} testId="simulation-sync-feedback" />
    </Section>
  );
}

function CheckDateSection({ initial, onDone }: { initial: string; onDone: () => void }) {
  const [value, setValue] = useState(initial);
  const { busy, feedback, run } = useAction(onDone);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      await setCheckDate(value);
      return `检查日已设为 ${value}`;
    });
  }

  return (
    <Section title="2 设置检查日">
      <form className="qm-row" onSubmit={handleSubmit} style={{ alignItems: "flex-end" }}>
        <div className="qm-field">
          <label htmlFor="sim-check-date">检查日</label>
          <input
            id="sim-check-date"
            className="qm-input"
            type="date"
            required
            value={value}
            onChange={(event) => setValue(event.target.value)}
            data-testid="simulation-check-date-input"
          />
        </div>
        <Button
          type="submit"
          busy={busy}
          busyText="正在设置"
          disabled={!value}
          testId="simulation-check-date-button"
        >
          设置
        </Button>
      </form>
      <FeedbackAlert feedback={feedback} testId="simulation-check-date-feedback" />
    </Section>
  );
}

function WmsImportSection({ onDone }: { onDone: () => void }) {
  const [sourceRef, setSourceRef] = useState("");
  const [sku, setSku] = useState("");
  const [qty, setQty] = useState("");
  const { busy, feedback, run } = useAction(onDone);
  const qtyNumber = Number(qty);
  const valid =
    sourceRef.trim() !== "" && sku.trim() !== "" && Number.isInteger(qtyNumber) && qtyNumber > 0;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid) return;
    void run(async () => {
      await importWmsPoLine({ source_ref: sourceRef.trim(), sku: sku.trim(), qty: qtyNumber });
      return `已导入：${sourceRef.trim()} ${sku.trim()} ${qtyNumber} 件`;
    });
  }

  return (
    <Section title="3 导入 WMS 采购单行">
      <form className="qm-row" onSubmit={handleSubmit} style={{ alignItems: "flex-end" }}>
        <div className="qm-field">
          <label htmlFor="sim-wms-source-ref">外部单号</label>
          <input
            id="sim-wms-source-ref"
            className="qm-input"
            placeholder="QM-20261207-0001"
            value={sourceRef}
            onChange={(event) => setSourceRef(event.target.value)}
            data-testid="simulation-wms-source-ref-input"
          />
        </div>
        <div className="qm-field">
          <label htmlFor="sim-wms-sku">商品编号</label>
          <input
            id="sim-wms-sku"
            className="qm-input"
            placeholder="P0101"
            value={sku}
            onChange={(event) => setSku(event.target.value)}
            data-testid="simulation-wms-sku-input"
          />
        </div>
        <div className="qm-field">
          <label htmlFor="sim-wms-qty">数量</label>
          <input
            id="sim-wms-qty"
            className="qm-input"
            type="number"
            min={1}
            step={1}
            value={qty}
            onChange={(event) => setQty(event.target.value)}
            data-testid="simulation-wms-qty-input"
          />
        </div>
        <Button
          type="submit"
          busy={busy}
          busyText="正在导入"
          disabled={!valid}
          testId="simulation-wms-import-button"
        >
          导入
        </Button>
      </form>
      <FeedbackAlert feedback={feedback} testId="simulation-wms-feedback" />
    </Section>
  );
}

function ResetSection({ onDone }: { onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const { busy, feedback, run } = useAction(onDone);

  function handleConfirm() {
    void run(async () => {
      await resetSimulation();
      setOpen(false);
      return "已恢复初始数据，采购单和审计记录已清空";
    });
  }

  return (
    <Section title="4 恢复初始数据">
      <div>
        <Button variant="danger" onClick={() => setOpen(true)} testId="simulation-reset-button">
          恢复到初始数据
        </Button>
      </div>
      <FeedbackAlert feedback={feedback} testId="simulation-reset-feedback" />
      <Dialog
        open={open}
        title="恢复初始数据"
        onClose={() => setOpen(false)}
        testId="simulation-reset-dialog"
        actions={
          <>
            <Button
              variant="secondary"
              onClick={() => setOpen(false)}
              testId="simulation-reset-cancel-button"
            >
              取消
            </Button>
            <Button
              variant="danger"
              onClick={handleConfirm}
              busy={busy}
              busyText="正在恢复"
              testId="simulation-reset-confirm-button"
            >
              确认恢复
            </Button>
          </>
        }
      >
        <p>所有采购单和审计记录会被清空，主数据恢复到初始数据。</p>
      </Dialog>
    </Section>
  );
}

/** S7 模拟入口（FR13，只给管理员测试账号）。 */
export function SimulationView() {
  const { data, error, loading, reload } = useApiData(getSimulationState);

  return (
    <>
      <PageHeading
        section="管理员工具"
        title="模拟入口"
        description="演示与测试专用。以下操作仅修改演示数据，不连接实际 WMS。"
      />
      {loading && !data ? <Skeleton count={2} height={120} /> : null}
      {!loading && error && isForbidden(error) ? <ForbiddenState /> : null}
      {!loading && error && !isForbidden(error) ? (
        <ErrorState
          message={errorText(error, "模拟状态没有加载出来，请刷新重试")}
          onRetry={reload}
        />
      ) : null}
      {data ? (
        <>
          <dl className="qm-action-panel qm-sim-state" data-testid="simulation-state">
            <div>
              <dt>当前数据截至（北京时间）</dt>
              <dd>{formatDateTime(data.data_synced_at)}</dd>
            </div>
            <div>
              <dt>业务检查日</dt>
              <dd>{formatDate(data.check_date)}</dd>
            </div>
          </dl>
          <div className="qm-sim-grid">
            <SyncSection initial={data.data_synced_at} onDone={reload} />
            <CheckDateSection initial={data.check_date} onDone={reload} />
            <WmsImportSection onDone={reload} />
            <ResetSection onDone={reload} />
          </div>
        </>
      ) : null}
    </>
  );
}
