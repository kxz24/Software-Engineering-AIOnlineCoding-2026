import React, { useCallback, useEffect, useState } from "react";
import { AgentReplay, ReplayData, CallDetail } from "../../components/AgentReplay";
export function AgentReviewDemoPage() {
    const [cases, setCases] = useState<Array<{ id: string; title: string }>>([]);
    const [caseId, setCaseId] = useState("");
    const [data, setData] = useState<ReplayData | null>(null);
    const [error, setError] = useState("");
    const [generating, setGenerating] = useState(false);
    const loadCall = useCallback(async (id: string): Promise<CallDetail> => {
        const response = await fetch(`/review-demo/${caseId}/calls/${encodeURIComponent(id)}`);
        if (!response.ok) throw new Error("调用记录读取失败");
        return response.json();
    }, [caseId]);
    useEffect(() => {
        fetch("/review-demo/index").then(response => response.json()).then(result => {
            setCases(result.cases); setCaseId(result.cases[0]?.id || "");
        }).catch(reason => setError(reason.message));
    }, []);
    useEffect(() => {
        if (!caseId) return;
        let alive = true; setData(null); setError("");
        fetch(`/review-demo/${caseId}?model=GLM-5.3`).then(response => response.json())
            .then(result => { if (alive) setData(result); }).catch(reason => { if (alive) setError(reason.message); });
        return () => { alive = false; };
    }, [caseId]);
    const generate = () => {
        setGenerating(true); setError("");
        fetch(`/review-demo/${caseId}/summary`, { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ model: "GLM-5.3" }) }).then(async response => {
                const result = await response.json(); if (!response.ok) throw new Error(result.message); setData(result);
            }).catch(reason => setError(reason.message)).finally(() => setGenerating(false));
    };
    return <main style={{ maxWidth: 1180, margin: "32px auto", padding: "0 24px 48px" }}><h1>考官对话回放</h1>
        <label>案例 <select value={caseId} onChange={event => setCaseId(event.target.value)}>
            {cases.map(row => <option key={row.id} value={row.id}>{row.title}</option>)}</select></label>
        {error && <p role="alert">{error}</p>}
        {data && <AgentReplay key={caseId} data={data} loadCall={loadCall} onGenerate={generate} generating={generating}/>}</main>;
}
