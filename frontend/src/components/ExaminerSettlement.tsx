import React, { useState } from "react";
import { AgentReplay, ReplayData, CallDetail } from "./AgentReplay";
import { verdictMeta } from "../api/judge";
import "./ExaminerSettlement.css";

export const REVIEW_MODELS = ["DeepSeek-V4-Pro-0813", "Qwen3.6-Flash", "GLM-5.3"];
export interface EvaluationPoint {
    dimension: string; point: string; evidence?: string; turnRefs: number[]; evidenceIds: string[]; quote: string;
}
export interface AssessmentData {
    inputHash: string; promptVersion: string; model: string;
    report: { mode: "normal" | "alert"; overview: string; points?: EvaluationPoint[];
        highlights?: EvaluationPoint[]; shortcomings?: EvaluationPoint[];
        alertReason: string; alertDetail: string; turnRefs: number[]; evidenceIds: string[]; quote: string };
}
export interface ReviewMetrics {
    codingTokens: number | null; recordedCodingTokens: number; codingUsageComplete: boolean; missingUsageCalls: number;
    dialogueRounds: number; modelActionRounds: number | null; recordedModelActionRounds: number;
    userPromptCharacters: number; promptLengthUnit: string; modelActionDefinition: string;
}
export type CodeScore =
    | { status: "unsubmitted" }
    | { status: "pending" | "judging" | "failed" | "review"; submissionId: number }
    | { status: "judged"; submissionId: number; score: number; maxScore: number | null; verdict: string; low: boolean };

export interface AssessmentResponse {
    assessment: AssessmentData | null;
    inputHash: string;
    models: string[];
    countedScore?: number | null;
    codeScore?: CodeScore;
}

const scoreStatus = {
    unsubmitted: "尚未正式提交",
    pending: "等待判题",
    judging: "判题中",
    failed: "判题失败",
    review: "待人工复核",
};

function CodeScoreCard({ result, refresh }: { result: CodeScore; refresh?: () => void }) {
    return <section className="settlement-score" aria-labelledby="code-score-title">
        <h2 id="code-score-title">代码得分</h2>
        {result.status === "judged" ? <>
            <strong>{result.score}{result.maxScore !== null && <small> / {result.maxScore}</small>}</strong>
            {result.verdict && <span>{verdictMeta(result.verdict).label}</span>}
        </> : <span>{scoreStatus[result.status]}</span>}
        <div>{result.status !== "unsubmitted" && <span>本题最后一次正式提交 #{result.submissionId}</span>}
            {refresh && <button type="button" onClick={refresh}>刷新结果</button>}</div>
    </section>;
}

// 已有可跳转的轮次按钮，正文不重复显示系统绑定的内部编号。
function pointText(item: EvaluationPoint) {
    return item.point.replace(/[（(]([^（）()]+)[）)]/g, (original, label: string) =>
        label.split(/[,，、]/).every(id => item.evidenceIds.includes(id.trim())) ? "" : original);
}

export function OtherMetrics({ metrics }: { metrics?: ReviewMetrics }) {
    const [open, setOpen] = useState(false);
    return <section className="settlement-metrics" aria-labelledby="other-metrics-title">
        <header><h2 id="other-metrics-title">统计指标</h2>
            <button type="button" className="metrics-help" aria-label="指标解读说明" aria-expanded={open}
                aria-controls="metrics-explanation" onClick={() => setOpen(value => !value)}>?</button></header>
        {open && <p id="metrics-explanation" role="note">这些指标在不同任务或考核目标下越高越好还是越低越好差异很大，故仅仅列出供面试官参考</p>}
        {!metrics ? <p>该记录尚无指标数据。</p> : <>
            <dl><div><dt>解答模型 token 总用量</dt><dd>{metrics.codingTokens === null ? "用量记录不完整" : metrics.codingTokens.toLocaleString()}</dd>
                {metrics.codingTokens === null && <small>已记录 {metrics.recordedCodingTokens.toLocaleString()} token，{metrics.missingUsageCalls} 次调用缺用量</small>}</div>
                <div><dt>对话轮数</dt><dd>{metrics.dialogueRounds}</dd></div>
                <div><dt>模型行动轮数</dt><dd>{metrics.modelActionRounds === null ? "记录不完整" : metrics.modelActionRounds}</dd></div>
                <div><dt>用户 prompt 总长</dt><dd>{metrics.userPromptCharacters.toLocaleString()} <small>字符</small></dd></div></dl>
            <details><summary>计数口径</summary><p>{metrics.modelActionDefinition}。对话轮数按实际用户请求计，含系统拒绝的请求。用户 prompt 按{metrics.promptLengthUnit}计数。token 来自 API usage，排除监督、概述和评价模型。</p></details>
        </>}
    </section>;
}

export function ExaminerSettlement({ data, loadCall, assessment, codeScore, countedScore, onRefresh, model, onModelChange, onAssess, onSummarize,
    assessing = false, summarizing = false, assessmentLoading = false, error = "" }: {
    data: ReplayData; loadCall: (id: string) => Promise<CallDetail>; assessment: AssessmentData | null;
    countedScore?: number | null;
    codeScore?: CodeScore; onRefresh?: () => void;
    model: string; onModelChange: (model: string) => void; onAssess: () => void; onSummarize: () => void;
    assessing?: boolean; summarizing?: boolean; assessmentLoading?: boolean; error?: string;
}) {
    const [selectedTurn, setSelectedTurn] = useState<number>();
    const [jumpKey, setJumpKey] = useState(0);
    const jump = (number: number) => { setSelectedTurn(number); setJumpKey(key => key + 1); };
    const refs = (numbers: number[]) => <span className="settlement-refs">{numbers.map(number =>
        <button key={number} type="button" onClick={() => jump(number)}>第 {number} 轮 ↗</button>)}</span>;
    const report = assessment?.report;
    // 历史报告仍可回看。新版按考生的具体决定分点。
    const observations = report?.points ?? [...(report?.highlights || []), ...(report?.shortcomings || [])];
    const level = data.session.level;
    const top = React.useRef<HTMLDivElement>(null);
    React.useEffect(() => { setSelectedTurn(undefined); }, [data.session.id]);
    return <div className="examiner-settlement" ref={top}>
        <header className="settlement-heading">
            <div><h1>考生结算</h1></div>
            <p><strong>{data.session.student || "考生"}</strong><span>{data.session.problemTitle || "工程题"}</span>
                {level && <span>{({ none: "无 AI", advise: "AI 建议", edit: "AI 协作" } as Record<string, string>)[level] || level}</span>}</p>
        </header>
        {countedScore !== undefined && <h3>本题考试计分 {countedScore ?? "—"}</h3>}
        {codeScore && <CodeScoreCard result={codeScore}
            refresh={assessmentLoading || assessing || summarizing ? undefined : onRefresh}/>}
        <div className="settlement-layout">
            <aside>
                <OtherMetrics metrics={data.metrics}/>
                {data.turns.length > 0 && <nav className="settlement-nav" aria-label="跳转到对话轮次">
                    <h2>轮次定位</h2>
                    <div>{data.turns.map(turn => <button key={turn.id} type="button"
                        aria-label={`跳转至第 ${turn.number} 轮`} aria-current={selectedTurn === turn.number ? "step" : undefined}
                        onClick={() => jump(turn.number)}>{String(turn.number).padStart(2, "0")}</button>)}</div>
                    <button type="button" onClick={() => {
                        setSelectedTurn(undefined);
                        top.current?.scrollIntoView?.({ behavior: "smooth" });
                    }}>↑ 返回总评</button>
                </nav>}
            </aside>
            <div className="settlement-main">
                <section className="settlement-assessment" aria-labelledby="assessment-title">
                    <header><h2 id="assessment-title">智能总结：考生表现</h2>
                        <div className="settlement-controls">
                            <select aria-label="切换评价模型" value={model} disabled={assessing} onChange={event => onModelChange(event.target.value)}>
                                {REVIEW_MODELS.map(name => <option key={name} value={name}>{name}</option>)}</select>
                            <button type="button" disabled={assessing || summarizing || assessmentLoading} onClick={onAssess}>
                                {assessing ? "正在生成评价…" : report ? "重新生成评价" : "生成评价"}</button>
                        </div>
                    </header>
                    {codeScore?.status === "judged" && codeScore.low && (
                        <p className="settlement-score-note" role="note">
                            <strong>交付结果偏低</strong>　本题最后一次提交得 {codeScore.score} 分，低于满分的 60%。
                            {codeScore.verdict && <>判题结果为“{verdictMeta(codeScore.verdict).label}”。</>}
                        </p>
                    )}
                    {error && <p role="alert" className="settlement-error">{error}</p>}
                    {assessmentLoading ? <p role="status">正在读取该模型的评价…</p> : !report ? <p>当前记录暂无该模型的评价。建议先生成下方的过程概述，再生成评价。概述更新后需重新评价。</p> :
                        report.mode === "alert" ? <div className="settlement-alert">
                            <h3>异常行为警示，{report.alertReason === "outsourcing" ? "整题外包" : "越界与伪造授权"}</h3>
                            <p>{report.alertDetail}</p>{refs(report.turnRefs)}</div> : <>
                            <p className="settlement-overview">{report.overview}</p>
                            <ol className="settlement-points">{observations.map((item, index) =>
                                <li key={index}><div className="settlement-point-heading"><h3>{item.dimension}</h3>{refs(item.turnRefs)}</div>
                                    <p>{pointText(item)}{item.evidence && " " + item.evidence}</p></li>)}</ol>
                        </>}
                    <footer><span>AI 生成的评价可能有误，请面试官结合原始记录判断。</span>
                        {assessment && !assessmentLoading && <span>{assessment.promptVersion}</span>}</footer>
                </section>
                <AgentReplay data={data} loadCall={loadCall} highlightedTurn={selectedTurn} jumpKey={jumpKey}
                    onGenerate={onSummarize} generating={summarizing || assessing}/>
            </div>
        </div>
    </div>;
}
