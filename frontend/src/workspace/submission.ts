import { fetchExamStatus, SubmissionSource, submitCode } from "../api/client";

export interface Attempt {
    requestId: string;
    source: SubmissionSource;
    language: string;
}

export function pendingAttempt(key: string): Attempt | null {
    try { return JSON.parse(localStorage.getItem(key) || "null"); }
    catch { return null; }
}

export function acknowledge(key: string, id: string) {
    if (pendingAttempt(key)?.requestId === id) localStorage.removeItem(key);
}

export async function submitOnce(key: string, exam: number, problem: number, language: string,
                                 prepare: () => Promise<SubmissionSource>, retry: Attempt | null) {
    const lookup = async (id: string) => {
        const status = await fetchExamStatus(exam);
        return status.submissions.find(s => s.problemId === problem && s.requestId === id);
    };
    if (retry) {
        const existing = await lookup(retry.requestId);
        if (existing) {
            acknowledge(key, retry.requestId);
            return existing.id;
        }
    }
    const attempt = retry || {
        requestId: Array.from(crypto.getRandomValues(new Uint32Array(4))).map(n => n.toString(16).padStart(8, "0")).join(""),
        source: await prepare(), language,
    };
    if (pendingAttempt(key)?.requestId !== retry?.requestId) throw Error("提交状态已变化，请重新确认");
    localStorage.setItem(key, JSON.stringify(attempt));
    try {
        const result = await submitCode(exam, problem, attempt.source, attempt.language, attempt.requestId);
        const id = result.submission.id;
        acknowledge(key, attempt.requestId);
        return id;
    } catch (error) {
        if ([400, 403, 404, 409, 413].includes(error.status)) {
            acknowledge(key, attempt.requestId);
            throw error;
        }
        const existing = await lookup(attempt.requestId).catch(() => undefined);
        if (!existing) throw Error("提交结果未知，请重试原提交");
        acknowledge(key, attempt.requestId);
        return existing.id;
    }
}
