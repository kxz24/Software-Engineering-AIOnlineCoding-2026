import React, { useEffect, useMemo, useState } from "react";
import { ExaminerSettlement } from "../../components/ExaminerSettlement";
import { useExaminerReview } from "../../components/useExaminerReview";
interface DemoCase { id: string; title: string; summaryModel?: string; }
async function read(path: string, body?: object) {
    const response = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
    const result = await response.json();
    if (!response.ok) throw new Error(result.message || "记录读取失败");
    return result;
}
function DemoCaseView({ id: caseId, summaryModel = "GLM-5.3" }: DemoCase) {
    const transport = useMemo(() => ({ replay: () => read(`/review-demo/${caseId}?model=${encodeURIComponent(summaryModel)}`),
        call: (id: string) => read(`/review-demo/${caseId}/calls/${encodeURIComponent(id)}`),
        summarize: (model: string) => read(`/review-demo/${caseId}/summary`, { model }),
        assessment: (model: string) => read(`/review-demo/${caseId}/assessment?model=${encodeURIComponent(model)}`),
        assess: (model: string) => read(`/review-demo/${caseId}/assessment`, { model }) }), [caseId, summaryModel]);
    const state = useExaminerReview(transport);
    return <>{!state.data && <p role={state.error ? "alert" : "status"}>{state.error || "正在读取案例…"}</p>}
        {state.data && <ExaminerSettlement {...state} data={state.data}/>}</>;
}
export function AgentReviewDemoPage() {
    const [cases, setCases] = useState<DemoCase[]>([]);
    const [caseId, setCaseId] = useState("");
    const [error, setError] = useState("");
    useEffect(() => {
        read("/review-demo/index").then(result => {
            const requested = new URLSearchParams(window.location.search).get("case");
            setCases(result.cases);
            setCaseId(result.cases.find((item: DemoCase) => item.id === requested)?.id || result.cases[0]?.id || "");
        })
            .catch(reason => setError(reason.message));
    }, []);
    const selected = cases.find(item => item.id === caseId);
    return <main className="examiner-demo">
        <label className="demo-case">演示案例 <select aria-label="选择回放案例" value={caseId} onChange={event => {
            const next = event.target.value;
            setCaseId(next);
            const url = new URL(window.location.href);
            url.searchParams.set("case", next);
            window.history.replaceState(window.history.state, "", url.toString());
        }}>
            {cases.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>
        {error && <p role="alert">{error}</p>}{selected && <DemoCaseView key={caseId} {...selected}/>}
    </main>;
}
