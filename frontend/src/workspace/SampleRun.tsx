import React, { useEffect, useRef, useState } from "react";
import { fetchSampleRun, SampleRunResult, startSampleRun, StudentProblem, SubmissionSource } from "../api/client";
import { verdictMeta } from "../api/judge";


const LanguageLabels: Record<string, string> = {
    python: "Python",
    c: "C17",
    cpp: "C++17",
    java: "Java",
};

interface Run {
    examId: number;
    problemId: number;
    code: SubmissionSource | null;
    result: SampleRunResult;
}

interface Props {
    examId: number;
    problem: StudentProblem;
    code: SubmissionSource | null;
    prepareSource?: () => Promise<SubmissionSource>;
    finished: boolean;
}

export function SampleRun({ examId, problem, code, prepareSource, finished }: Props) {
    const [run, setRun] = useState<Run | null>(null);
    const activeRequest = useRef<AbortController | null>(null);
    useEffect(() => () => activeRequest.current?.abort(), []);

    const project = !!problem.bundleOptions?.publicTests;
    if (problem.type !== "algorithm" && !project) {
        return null;
    }

    const result = run?.examId === examId && run.problemId === problem.problemId ? run.result : null;
    const busy = run?.result.status === "queued" || run?.result.status === "running";
    const compileOnly = !project && problem.samples.length === 0;
    const actionLabel = project ? "运行公开测试" : compileOnly ? "检查编译" : "运行公开样例";
    const language = project ? null : LanguageLabels[problem.language];
    const disabledReason = finished ? "考试已结束"
        : !project && (!language || (compileOnly && problem.language === "python")) ? "本题没有可运行的公开样例"
        : !code || (typeof code === "string" && !code.trim()) ? (project ? "请先在工作区创建文件" : "请先编写代码")
        : busy && !result ? "另一题正在运行" : "";

    const runCode = async () => {
        if (activeRequest.current || disabledReason || !code) {
            return;
        }
        const request = new AbortController();
        activeRequest.current = request;
        const snapshot = { examId, problemId: problem.problemId, code };
        const updateResult = (next: SampleRunResult) => setRun({ ...snapshot, result: next });
        updateResult({ status: "queued" });

        const timeout = window.setTimeout(() => {
            if (request.signal.aborted) {
                return;
            }
            updateResult({ status: "failed", message: "等待运行结果超时，请稍后重试。" });
            request.abort();
            activeRequest.current = null;
        }, 195_000);
        try {
            const source = prepareSource ? await prepareSource() : code;
            const { runId } = await startSampleRun(examId, problem.problemId, source, request.signal);
            while (!request.signal.aborted) {
                const next = await fetchSampleRun(examId, problem.problemId, runId, request.signal);
                if (request.signal.aborted) {
                    break;
                }
                updateResult(next);
                if (next.status === "completed" || next.status === "failed") break;
                await new Promise(resolve => window.setTimeout(resolve, 1500));
            }
        } catch (error) {
            if (!request.signal.aborted) {
                updateResult({ status: "failed", message: error.message || "运行失败，请稍后重试。" });
            }
        } finally {
            window.clearTimeout(timeout);
            if (activeRequest.current === request) {
                activeRequest.current = null;
            }
        }
    };

    return <section className="stack" aria-label="代码试运行">
        <div className="actions">
            <button type="button" disabled={!!disabledReason || busy} onClick={runCode}>
                {busy ? "运行中…" : actionLabel}
            </button>
            <span role="status">{disabledReason || (result && run?.code !== code ? "代码已修改，显示上次运行结果" : "不占用提交次数")}</span>
        </div>
        {result?.status === "failed" && <p role="alert">{result.message}</p>}
        {result?.status === "completed" && <>
            <strong>{!result.compileOk ? "编译失败" : !result.cases.length ? "编译通过" :
                "通过 " + result.cases.filter(item => item.verdict === "accepted").length + " / " + result.cases.length}</strong>
            {result.compileOutput && <pre>{result.compileOutput}</pre>}
            {result.cases.map(item => <details key={item.index} open={item.verdict !== "accepted"}>
                <summary>{item.name || "用例 " + item.index} · {verdictMeta(item.verdict).label}
                    {item.maxPoints !== undefined ? ` · ${item.earnedPoints} / ${item.maxPoints} 分` : ` · ${item.timeMs} ms`}</summary>
                {!project && <>期望输出<pre>{item.expectedOutput}</pre>实际输出<pre>{item.outputExcerpt}</pre></>}
                {item.errorExcerpt && <pre>{item.errorExcerpt}</pre>}
            </details>)}
        </>}
    </section>;
}
