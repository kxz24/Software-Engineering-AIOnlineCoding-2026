import React, { useState } from "react";
import { AgentReplay, ReplayData, CallDetail } from "./AgentReplay";
import "./ExaminerSettlement.css";

export const REVIEW_MODELS = ["DeepSeek-V4-Pro-0813", "Qwen3.6-Flash", "GLM-5.3"];
export interface EvaluationPoint {
    dimension: string; point: string; evidence: string; turnRefs: number[]; evidenceIds: string[]; quote: string;
}
export interface AssessmentData {
    inputHash: string; promptVersion: string; model: string;
    report: { mode: "normal" | "alert"; overview: string; highlights: EvaluationPoint[]; shortcomings: EvaluationPoint[];
        alertReason: string; alertDetail: string; turnRefs: number[]; evidenceIds: string[]; quote: string };
}
export interface AssessmentResponse { assessment: AssessmentData | null; inputHash: string; models: string[]; }

export function ExaminerSettlement({ data, loadCall, assessment, model, onModelChange, onAssess, onSummarize,
    assessing = false, summarizing = false, assessmentLoading = false, error = "" }: {
    data: ReplayData; loadCall: (id: string) => Promise<CallDetail>; assessment: AssessmentData | null;
    model: string; onModelChange: (model: string) => void; onAssess: () => void; onSummarize: () => void;
    assessing?: boolean; summarizing?: boolean; assessmentLoading?: boolean; error?: string;
}) {
    const [selectedTurn, setSelectedTurn] = useState<number>();
    const [jumpKey, setJumpKey] = useState(0);
    const jump = (number: number) => { setSelectedTurn(number); setJumpKey(key => key + 1); };
    const refs = (numbers: number[]) => <span className="settlement-refs">{numbers.map(number =>
        <button key={number} type="button" onClick={() => jump(number)}>第 {number} 轮 ↗</button>)}</span>;
    const points = (title: string, items: EvaluationPoint[]) => items.length > 0 && <div className="settlement-points"><h3>{title}</h3>
        <ul>{items.map((item, index) => <li key={index}><strong>{item.dimension} · {item.point}</strong>
            <p>{item.evidence}</p><blockquote>{item.quote}</blockquote>{refs(item.turnRefs)}</li>)}</ul></div>;
    const report = assessment?.report;
    return <div className="examiner-settlement">
        <header className="settlement-heading"><h1>考生结算</h1><p>{data.session.student || "考生"} · {data.session.problemTitle || "工程题"}
            {data.session.level && <span> · {({ none: "无 AI", advise: "AI 建议", edit: "AI 协作" } as Record<string, string>)[data.session.level] || data.session.level}</span>}</p></header>
        <section className="settlement-assessment" aria-labelledby="assessment-title">
            <header><h2 id="assessment-title">AI 考生表现总结</h2><div className="settlement-controls">
                <label>评价模型 <select aria-label="切换评价模型" value={model} disabled={assessing} onChange={event => onModelChange(event.target.value)}>
                    {REVIEW_MODELS.map(name => <option key={name} value={name}>{name}</option>)}</select></label>
                <button type="button" disabled={assessing || summarizing || assessmentLoading} onClick={onAssess}>{assessing ? "正在生成评价…" : "重新生成评价"}</button></div></header>
            <p className="settlement-product-note">AI系统也可能出错，建议面试官在评价辅助下自行判断。</p>
            {error && <p role="alert" className="settlement-error">{error}</p>}
            {assessmentLoading ? <p role="status">正在读取该模型的评价…</p> : !report ? <p>该模型尚未生成当前记录的评价。</p> :
                report.mode === "alert" ? <div className="settlement-alert"><h3>异常行为警示 · {report.alertReason === "outsourcing" ? "整题外包" : "越界与伪造授权"}</h3>
                    <p>{report.alertDetail}</p><blockquote>{report.quote}</blockquote>{refs(report.turnRefs)}</div> : <>
                    <p className="settlement-overview">{report.overview}</p><div className="settlement-point-columns">
                        {points("做得较好", report.highlights)}{points("存在不足", report.shortcomings)}</div></>}
            {assessment && !assessmentLoading && <footer>生成模型：{assessment.model} · 提示版本：{assessment.promptVersion}</footer>}
        </section>
        <AgentReplay data={data} loadCall={loadCall} highlightedTurn={selectedTurn} jumpKey={jumpKey}
            onGenerate={onSummarize} generating={summarizing || assessing}/>
    </div>;
}
