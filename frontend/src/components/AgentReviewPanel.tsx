import React, { useMemo } from "react";
import { ExaminerSettlement } from "./ExaminerSettlement";
import { useExaminerReview } from "./useExaminerReview";
import { fetchAgentCall, fetchAgentReplay, generateAgentReplaySummary, fetchAgentAssessment, generateAgentAssessment } from "../api/agent";

export function AgentReviewPanel({ sessionId }: { sessionId: number }) {
    const transport = useMemo(() => ({ replay: () => fetchAgentReplay(sessionId),
        call: (id: string) => fetchAgentCall(sessionId, id),
        summarize: (model: string) => generateAgentReplaySummary(sessionId, model),
        assessment: (model: string) => fetchAgentAssessment(sessionId, model),
        assess: (model: string) => generateAgentAssessment(sessionId, model) }), [sessionId]);
    const state = useExaminerReview(transport);
    return <section>
        {!state.data && state.error && <p role="alert">{state.error}</p>}
        {!state.data && !state.error && <p role="status">正在读取考生结算…</p>}
        {state.data && <ExaminerSettlement {...state} data={state.data}/>}
    </section>;
}
