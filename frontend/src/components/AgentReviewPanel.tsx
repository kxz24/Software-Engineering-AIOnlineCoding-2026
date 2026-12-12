import React, { useCallback, useEffect, useState } from "react";
import { AgentReplay, ReplayData } from "./AgentReplay";
import { fetchAgentCall, fetchAgentReplay, generateAgentReplaySummary } from "../api/agent";
export function AgentReviewPanel({ sessionId }: { sessionId: number }) {
    const [data, setData] = useState<ReplayData | null>(null);
    const [error, setError] = useState("");
    const [generating, setGenerating] = useState(false);
    const loadCall = useCallback((id: string) => fetchAgentCall(sessionId, id), [sessionId]);
    useEffect(() => {
        let alive = true; setData(null); setError("");
        fetchAgentReplay(sessionId).then(result => { if (alive) setData(result); })
            .catch(reason => { if (alive) setError(reason.message); });
        return () => { alive = false; };
    }, [sessionId]);
    const generate = () => {
        setGenerating(true); setError("");
        generateAgentReplaySummary(sessionId, "GLM-5.3").then(setData)
            .catch(reason => setError(reason.message)).finally(() => setGenerating(false));
    };
    return <section>{error && <p role="alert">{error}</p>}
        {!data && !error && <p role="status">正在读取对话回放…</p>}
        {data && <AgentReplay data={data} loadCall={loadCall} onGenerate={generate} generating={generating}/>}</section>;
}
