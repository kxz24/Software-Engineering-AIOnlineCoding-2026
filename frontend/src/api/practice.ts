/**
 * 自由练习接口。
 *
 * 后端见 backend/practice/：开放练习的算法题、练习判题与题目评论区。
 */
import { ApiError, getToken } from "./client";

const PracticeBase = "/api/v1/practice";

export interface PracticeProblemSummary {
    id: number;
    title: string;
    difficulty: "easy" | "medium" | "hard";
    language: string;
    type: "algorithm";
    sampleCount: number;
    testCount: number;
    commentCount: number;
    classNames?: string[];
    classIds?: number[];
    updated: string | null;
}

export interface PracticeSample {
    name: string;
    input: string;
    expected: string;
}

export interface PracticeProblemDetail extends PracticeProblemSummary {
    description: string;
    starterCode: string;
    timeLimitMs: number;
    samples: PracticeSample[];
}

export interface PracticeCaseResult {
    index: number;
    name: string;
    isSample: boolean;
    verdict: string;
    timeMs: number;
    memoryKb: number;
    outputExcerpt: string;
    errorExcerpt: string;
}

export type PracticeSubmissionStatus = "pending" | "judging" | "judged" | "failed";

export interface PracticeSubmission {
    id: number;
    problemId: number;
    status: PracticeSubmissionStatus;
    verdict: string;
    passedCount: number;
    totalCount: number;
    samplePassed: number;
    sampleTotal: number;
    hiddenPassed: number;
    hiddenTotal: number;
    timeMs: number;
    memoryKb: number;
    results: PracticeCaseResult[];
    compileOutput: string;
    judgeError: string;
    created: string;
    judgedAt: string | null;
}

export interface PracticeComment {
    id: number;
    username: string;
    nickname: string;
    content: string;
    code: string;
    language: string;
    parentId: number | null;
    likeCount: number;
    replyCount: number;
    likedByMe: boolean;
    canDelete: boolean;
    created: string;
}

export interface PageInfo {
    page: number;
    pageSize: number;
    total: number;
    pageCount: number;
    hasPrevious: boolean;
    hasNext: boolean;
}

export interface CommentReport {
    id: number;
    reason: string;
    reasonLabel: string;
    detail: string;
    status: "pending" | "resolved" | "dismissed";
    statusLabel: string;
    reporter: string;
    reporterUsername: string;
    author: string;
    authorUsername: string;
    problemId: number;
    commentId: number;
    content: string;
    code: string;
    language: string;
    created: string;
    handledBy: string;
    handledAt: string | null;
    resolutionNote: string;
}

async function request<T>(path: string, options: {
    method?: string;
    body?: unknown;
    query?: Record<string, string | number | undefined>;
} = {}): Promise<T> {
    let url = PracticeBase + path;
    if (options.query) {
        const search = new URLSearchParams();
        Object.keys(options.query).forEach(key => {
            const value = options.query ? options.query[key] : undefined;
            if (value !== undefined && value !== "") {
                search.append(key, String(value));
            }
        });
        const suffix = search.toString();
        if (suffix) {
            url += (url.indexOf("?") >= 0 ? "&" : "?") + suffix;
        }
    }
    let response: Response;
    try {
        response = await fetch(url, {
            method: options.method || "GET",
            headers: {
                "Content-Type": "application/json",
                "Authorization": getToken() || "",
            },
            body: options.body === undefined ? undefined : JSON.stringify(options.body),
        });
    } catch (e) {
        throw new ApiError("无法连接后端服务，请确认已启动后端。", 0);
    }
    const json = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new ApiError((json as { message?: string }).message || "请求失败。", response.status);
    }
    return json as T;
}

export function fetchPracticeProblems(query: {
    keyword?: string;
    difficulty?: string;
    language?: string;
} = {}): Promise<{ problems: PracticeProblemSummary[] }> {
    return request("/problems", { query: { ...query } });
}

export function fetchPracticeProblem(problemId: number): Promise<PracticeProblemDetail> {
    return request(`/problems/${problemId}`);
}

export function submitPracticeCode(
    problemId: number,
    code: string,
    language?: string
): Promise<{ submission: PracticeSubmission }> {
    return request(`/problems/${problemId}/submissions`, {
        method: "POST",
        body: { code, language },
    });
}

export function fetchPracticeSubmission(submissionId: number): Promise<{
    submission: PracticeSubmission;
    problemTitle: string;
}> {
    return request(`/submissions/${submissionId}`);
}

export function fetchPracticeSubmissions(
    problemId: number,
    page: number = 1,
    pageSize: number = 8
): Promise<{ submissions: PracticeSubmission[]; pagination: PageInfo }> {
    return request(`/problems/${problemId}/submissions`, {
        query: { page, pageSize },
    });
}

export function fetchPracticeComments(
    problemId: number,
    page: number = 1,
    pageSize: number = 10
): Promise<{
    comments: PracticeComment[];
    pagination: PageInfo;
    commentTotal: number;
}> {
    return request(`/problems/${problemId}/comments`, {
        query: { page, pageSize },
    });
}

export function createPracticeComment(
    problemId: number,
    payload: { content: string; code: string; language: string; parentId?: number }
): Promise<{ comment: PracticeComment }> {
    return request(`/problems/${problemId}/comments`, { method: "POST", body: payload });
}

export function deletePracticeComment(commentId: number): Promise<{ message: string }> {
    return request(`/comments/${commentId}`, { method: "DELETE" });
}

export function togglePracticeCommentLike(
    commentId: number
): Promise<{ likeCount: number; likedByMe: boolean }> {
    return request(`/comments/${commentId}/like`, { method: "POST" });
}

export function reportPracticeComment(
    commentId: number,
    payload: { reason: string; detail: string }
): Promise<{ report: CommentReport; created: boolean; message: string }> {
    return request(`/comments/${commentId}/report`, { method: "POST", body: payload });
}

export function fetchCommentReports(
    status: string = "pending",
    page: number = 1,
    pageSize: number = 10
): Promise<{ reports: CommentReport[]; pagination: PageInfo }> {
    return request("/comment-reports", { query: { status, page, pageSize } });
}

export function handleCommentReport(
    reportId: number,
    action: "resolve" | "delete" | "dismiss",
    note: string = ""
): Promise<{ message: string }> {
    return request(`/comment-reports/${reportId}`, {
        method: "PATCH",
        body: { action, note },
    });
}
