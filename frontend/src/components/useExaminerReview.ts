import { useCallback, useEffect, useRef, useState } from "react";
import { CallDetail, ReplayData } from "./AgentReplay";
import { AssessmentData, AssessmentResponse, CodeScore, REVIEW_MODELS } from "./ExaminerSettlement";

export interface ReviewTransport {
    replay: () => Promise<ReplayData>;
    assessment: (model: string) => Promise<AssessmentResponse>;
    summarize: (model: string) => Promise<ReplayData>;
    assess: (model: string) => Promise<AssessmentResponse>;
    call: (id: string) => Promise<CallDetail>;
}
export function useExaminerReview(transport: ReviewTransport) {
    const [data, setData] = useState<ReplayData | null>(null);
    const [assessment, setAssessment] = useState<AssessmentData | null>(null);
    const [countedScore, setCountedScore] = useState<number | null>();
    const [codeScore, setCodeScore] = useState<CodeScore>();
    const [model, setModel] = useState(REVIEW_MODELS[0]);
    const [error, setError] = useState("");
    const [assessing, setAssessing] = useState(false);
    const [summarizing, setSummarizing] = useState(false);
    const [assessmentLoading, setAssessmentLoading] = useState(false);
    const [revision, setRevision] = useState(0);
    const epoch = useRef(0);
    useEffect(() => {
        let alive = true; epoch.current += 1; setData(null); setCodeScore(undefined); setError(""); setAssessing(false); setSummarizing(false);
        transport.replay().then(result => { if (alive) setData(result); })
            .catch(reason => { if (alive) setError(reason.message); });
        return () => { alive = false; epoch.current += 1; };
    }, [transport]);
    const applyResult = useCallback((result: AssessmentResponse) => {
        setAssessment(result.assessment);
        setCountedScore(result.countedScore);
        setCodeScore(result.codeScore);
    }, []);
    useEffect(() => {
        let alive = true; setAssessment(null); setAssessmentLoading(true);
        transport.assessment(model).then(result => { if (alive) applyResult(result); })
            .catch(reason => { if (alive) setError(reason.message); })
            .finally(() => { if (alive) setAssessmentLoading(false); });
        return () => { alive = false; };
    }, [transport, model, revision, applyResult]);
    const onModelChange = useCallback((value: string) => { setError(""); setModel(value); }, []);
    const onAssess = () => {
        const current = epoch.current; setAssessing(true); setError("");
        transport.assess(model).then(result => { if (current === epoch.current) applyResult(result); })
            .catch(reason => { if (current === epoch.current) setError(reason.message); })
            .finally(() => { if (current === epoch.current) setAssessing(false); });
    };
    const onSummarize = () => {
        const current = epoch.current; setSummarizing(true); setError("");
        transport.summarize(data?.summaryModel || "GLM-5.3").then(result => { if (current === epoch.current) {
            setData(result); setRevision(value => value + 1);
        } }).catch(async reason => {
            if (current !== epoch.current) return;
            setError(reason.message);
            // 修改概述独立缓存。即使对话概述失败，也显示已经生成的部分。
            if (data?.edits?.some(edit => !edit.brief)) {
                const partial = await transport.replay().catch(() => null);
                if (current === epoch.current && partial) setData(partial);
            }
        }).finally(() => { if (current === epoch.current) setSummarizing(false); });
    };
    const onRefresh = () => { setError(""); setRevision(value => value + 1); };
    return { data, error, assessment, codeScore, countedScore, onRefresh, model, onModelChange, onAssess, onSummarize,
        assessing, summarizing, assessmentLoading, loadCall: transport.call };
}
