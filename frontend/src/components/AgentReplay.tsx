import React, { useEffect, useRef, useState } from "react";
import "./AgentReplay.css";
import { ReviewMetrics } from "./ExaminerSettlement";

export interface ReplayCall {
    id: string; code: string; kind: string; model: string; summary: string;
    status: string; issues: Array<{ code: string }>; source: string;
}
export interface ReplayTurn {
    id: string; number: number; userSeq: number | null; userText: string; action: string;
    jobResult?: { status: string; reply: string; error: string };
    brief: string; expanded: string; summaryStatus: string; calls: ReplayCall[];
}
export interface ReplayData {
    schemaVersion: number; session: { id: number | string; student?: string; problemTitle?: string; level?: string };
    inputHash: string; turns: ReplayTurn[]; issues: Array<{ code: string; message?: string }>;
    summaryModel?: string; summaryVersion?: string;
    metrics?: ReviewMetrics;
}
export interface CallDetail {
    id: string; kind: string; model?: string; request: Record<string, unknown>;
    response: Record<string, unknown>; error?: string; toolResults?: unknown[];
    issues?: Array<{ code: string }>; source?: string; payloadHash?: string;
}

function formatted(value: unknown): string {
    return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

function CallDrawer({ call, load, close }: {
    call: ReplayCall; load: (id: string) => Promise<CallDetail>; close: () => void;
}) {
    const [data, setData] = useState<CallDetail | null>(null);
    const [error, setError] = useState("");
    const [tab, setTab] = useState("request");
    const [copyState, setCopyState] = useState("");
    const closeButton = useRef<HTMLButtonElement>(null);
    useEffect(() => {
        let alive = true;
        const previous = document.activeElement as HTMLElement;
        closeButton.current?.focus();
        load(call.id).then(result => { if (alive) setData(result); })
            .catch(reason => { if (alive) setError(String(reason.message || reason)); });
        const key = (event: KeyboardEvent) => {
            if (event.key === "Escape") close();
            if (event.key === "Tab") {
                const dialog = closeButton.current?.closest("[role=dialog]");
                const buttons = dialog?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)");
                if (!buttons || !buttons.length) return;
                const first = buttons[0], last = buttons[buttons.length - 1];
                if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
                else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
            }
        };
        document.addEventListener("keydown", key);
        return () => { alive = false; document.removeEventListener("keydown", key); previous?.focus(); };
    }, [call.id, load, close]);
    const payload = !data ? null : tab === "request" ? data.request : tab === "response" ? data.response
        : tab === "tools" ? data.toolResults || [] : data;
    return <div className="replay-overlay" onMouseDown={event => { if (event.target === event.currentTarget) close(); }}>
        <section className="replay-drawer" role="dialog" aria-modal="true" aria-labelledby="replay-call-title">
            <header><div><h3 id="replay-call-title">{call.code} · {call.summary}</h3><span>{call.kind} · {call.model || "记录载荷"}</span></div>
                <button ref={closeButton} type="button" onClick={close} aria-label="关闭调用详情">关闭</button></header>
            <nav aria-label="原始载荷类型">{[["request", "原始输入"], ["response", "原始输出"], ["tools", "工具回执"], ["all", "完整记录"]].map(([key, title]) =>
                <button type="button" key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{title}</button>)}
                <button type="button" disabled={!data} onClick={() => {
                    if (!navigator.clipboard) { setCopyState("可选择文本复制"); return; }
                    navigator.clipboard.writeText(formatted(payload)).then(() => setCopyState("已复制"))
                        .catch(() => setCopyState("复制失败，可选择文本复制"));
                }}>复制当前载荷</button><span role="status">{copyState}</span></nav>
            {error && <p role="alert">{error}</p>}
            {!data && !error && <p role="status">正在读取完整记录…</p>}
            {data?.error && <p className="replay-record-error">调用异常：{data.error}</p>}
            {!!data?.issues?.length && <p className="replay-record-issues">记录问题：{data.issues.map(issue => issue.code).join("、")}</p>}
            {data && <pre className="replay-payload" tabIndex={0}>{formatted(payload)}</pre>}
        </section>
    </div>;
}

function TurnCard({ turn, openCall, highlighted }: {
    turn: ReplayTurn; openCall: (call: ReplayCall) => void; highlighted: boolean;
}) {
    const [limit, setLimit] = useState(30);
    const [full, setFull] = useState(false);
    return <article className={"replay-turn" + (highlighted ? " replay-highlight" : "")} data-turn-number={turn.number}>
        <header><strong>第 {turn.number} 轮</strong><span>{({answer:"问答",run:"运行",edit:"修改",solve:"实现并验证"} as Record<string,string>)[turn.action] || turn.action}</span><span>{turn.calls.length} 条调用记录</span></header>
        <div className="replay-user"><span className="replay-field-label">用户原话</span><pre className={turn.userText.length > 320 && !full ? "replay-limited" : ""}>{turn.userText}</pre>
            {turn.userText.length > 320 && <button className="replay-show-all" type="button" aria-expanded={full}
                onClick={() => setFull(value => !value)}>{full ? "收起原话" : "显示完整原话"}</button>}</div>
        <div className="replay-brief"><span className="replay-field-label">AI 行动</span>
            <p>{turn.brief || "概述待生成"}</p></div>
        <details className="replay-expanded"><summary><span className="replay-closed-label">展开</span><span className="replay-open-label">收起</span>详细概述</summary>
            <p>{turn.expanded || "生成概述后显示本轮关键阶段与结果。"}</p></details>
        {turn.jobResult && (turn.jobResult.reply || turn.jobResult.error) &&
            <details className="replay-original"><summary>查看工程任务原始答复</summary>
                {turn.jobResult.reply && <pre>{turn.jobResult.reply}</pre>}
                {turn.jobResult.error && <p>{turn.jobResult.error}</p>}
            </details>}
        <details className="replay-calls"><summary><span className="replay-closed-label">展开</span><span className="replay-open-label">收起</span>调用列表 · {turn.calls.length} 条</summary>
            <ol>{turn.calls.slice(0, limit).map(call => <li key={call.id}>
                <button type="button" onClick={() => openCall(call)}>
                    <code>{call.code}</code><span>{call.summary}</span><small>{call.kind}</small>
                    {call.status === "failed" && <span className="replay-error-tag">异常</span>}
                    {!!call.issues.length && <span className="replay-issue-tag">记录缺失</span>}
                    <span className="replay-call-link">查看原始记录</span>
                </button></li>)}</ol>
            {!turn.calls.length && <p>本轮没有已记录的模型或工具调用。</p>}
            {limit < turn.calls.length && <button type="button" onClick={() => setLimit(current => current + 30)}>
                继续显示调用（已显示 {limit}/{turn.calls.length}）</button>}
        </details>
    </article>;
}

export function AgentReplay({ data, loadCall, highlightedTurn, jumpKey, onGenerate, generating = false }: {
    data: ReplayData; loadCall: (id: string) => Promise<CallDetail>; highlightedTurn?: number;
    onGenerate?: () => void; generating?: boolean;
    jumpKey?: number;
}) {
    const [selected, setSelected] = useState<ReplayCall | null>(null);
    const root = useRef<HTMLDivElement>(null);
    const close = React.useCallback(() => setSelected(null), []);
    useEffect(() => { setSelected(null); }, [data.session.id]);
    useEffect(() => {
        const element = root.current?.querySelector<HTMLElement>(`[data-turn-number="${highlightedTurn}"]`);
        if (element && element.scrollIntoView) element.scrollIntoView({ behavior: "smooth", block: "start" });
    }, [highlightedTurn, jumpKey]);
    return <div className="agent-replay" ref={root}>
        <div className="replay-toolbar"><h2>对话与执行过程</h2><span>{data.turns.length} 轮用户消息</span>
            {onGenerate && <button type="button" disabled={generating} onClick={onGenerate}>{generating ? "生成中…" : data.summaryVersion ? "重新生成概述" : "生成概述"}</button>}</div>
        {!!data.issues.length && <details className="replay-data-issues"><summary>数据记录问题 · {data.issues.length}</summary>
            <ul>{data.issues.map((issue, index) => <li key={index}>{issue.message || issue.code}</li>)}</ul></details>}
        {!data.turns.length && <p>该会话还没有用户消息。</p>}
        {data.turns.map(turn => <TurnCard key={`${data.session.id}-${turn.id}`} turn={turn}
            highlighted={turn.number === highlightedTurn} openCall={setSelected}/>)}
        {selected && <CallDrawer key={selected.id} call={selected} load={loadCall} close={close}/>}
    </div>;
}
