import React, { useEffect, useMemo } from "react";
import { ExaminerSettlement } from "./ExaminerSettlement";
import { useExaminerReview } from "./useExaminerReview";
import { fetchAgentCall, fetchAgentReplay, generateAgentReplaySummary, fetchAgentAssessment, generateAgentAssessment } from "../api/agent";

export function AgentReviewPanel({ sessionId }: { sessionId: number }) {
    const controller = useMemo(() => new AbortController(), []);
    useEffect(() => () => controller.abort(), [controller]);
    const transport = useMemo(() => ({ replay: () => fetchAgentReplay(sessionId),
        call: (id: string) => fetchAgentCall(sessionId, id),
        summarize: (model: string) => generateAgentReplaySummary(sessionId, model, controller.signal),
        assessment: (model: string) => fetchAgentAssessment(sessionId, model),
        assess: (model: string) => generateAgentAssessment(sessionId, model, controller.signal) }), [sessionId, controller]);
    const state = useExaminerReview(transport);
    return <section>
        {(state.assessing || state.summarizing) &&
            <p role="status">正在后台生成，可先离开，稍后重新打开查看结果。</p>}
        {!state.data && state.error && <p role="alert">{state.error}</p>}
        {!state.data && !state.error && <p role="status">正在读取考生结算…</p>}
        {state.data && <ExaminerSettlement {...state} data={state.data}/>}
    </section>;
}
