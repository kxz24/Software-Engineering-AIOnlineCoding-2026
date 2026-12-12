import React, { useEffect, useMemo, useState } from "react";
import { ExaminerSettlement } from "../../components/ExaminerSettlement";
import { useExaminerReview } from "../../components/useExaminerReview";
interface DemoCase { id: string; title: string; }
async function read(path: string, body?: object) {
    const response = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
    const result = await response.json();
    if (!response.ok) throw new Error(result.message || "记录读取失败");
    return result;
}
function DemoCaseView({ caseId }: { caseId: string }) {
    const transport = useMemo(() => ({ replay: () => read(`/review-demo/${caseId}?model=GLM-5.3`),
        call: (id: string) => read(`/review-demo/${caseId}/calls/${encodeURIComponent(id)}`),
        summarize: (model: string) => read(`/review-demo/${caseId}/summary`, { model }),
        assessment: (model: string) => read(`/review-demo/${caseId}/assessment?model=${encodeURIComponent(model)}`),
        assess: (model: string) => read(`/review-demo/${caseId}/assessment`, { model }) }), [caseId]);
    const state = useExaminerReview(transport);
    return <>{!state.data && <p role={state.error ? "alert" : "status"}>{state.error || "正在读取案例…"}</p>}
        {state.data && <ExaminerSettlement {...state} data={state.data}/>}</>;
}
export function AgentReviewDemoPage() {
    const [cases, setCases] = useState<DemoCase[]>([]);
    const [caseId, setCaseId] = useState("");
    const [error, setError] = useState("");
    useEffect(() => {
        read("/review-demo/index").then(result => { setCases(result.cases); setCaseId(result.cases[0]?.id || ""); })
            .catch(reason => setError(reason.message));
    }, []);
    return <main style={{ maxWidth: 1180, margin: "32px auto", padding: "0 24px 48px" }}>
        <label style={{ display: "block", marginBottom: 24 }}>演示案例 <select aria-label="选择回放案例" value={caseId} onChange={event => setCaseId(event.target.value)}>
            {cases.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>
        {error && <p role="alert">{error}</p>}{caseId && <DemoCaseView key={caseId} caseId={caseId}/>}
    </main>;
}
