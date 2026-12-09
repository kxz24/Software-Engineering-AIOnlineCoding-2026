import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useSelector } from "react-redux";
import { StudentLayout } from "../../layouts/StudentLayout";
import { Icon } from "../../components/Icon";
import { CodeEditor } from "../../components/CodeEditor";
import { CodeHighlight } from "../../components/CodeHighlight";
import { MarkdownText } from "../../components/MarkdownText";
import { Pagination } from "../../components/Pagination";
import { toast } from "../../components/Toast";
import { Store } from "../../store";
import { Routes } from "../../api/urls";
import { formatDateTime } from "../../api/format";
import { ApiError } from "../../api/client";
import { verdictMeta } from "../../api/judge";
import {
    PageInfo,
    PracticeComment,
    PracticeProblemDetail,
    PracticeSubmission,
    createPracticeComment,
    deletePracticeComment,
    fetchPracticeComments,
    fetchPracticeProblem,
    fetchPracticeSubmission,
    fetchPracticeSubmissions,
    reportPracticeComment,
    submitPracticeCode,
    togglePracticeCommentLike,
} from "../../api/practice";

const DifficultyLabels: Record<string, string> = {
    easy: "简单",
    medium: "中等",
    hard: "困难",
};

const LanguageLabels: Record<string, string> = {
    python: "Python",
    cpp: "C++",
    c: "C",
    java: "Java",
};

const SampleBoxStyle: React.CSSProperties = {
    margin: 0,
    padding: "8px 10px",
    background: "#f8fafc",
    border: "1px solid #e2e8f0",
    borderRadius: 6,
    fontFamily: "\"SFMono-Regular\", Consolas, Menlo, monospace",
    fontSize: 11,
    lineHeight: 1.6,
    whiteSpace: "pre-wrap",
    wordBreak: "break-all",
};

const CodeBlockStyle: React.CSSProperties = {
    margin: "6px 0 0",
    maxHeight: 260,
    overflow: "auto",
    padding: "8px 10px",
    background: "#f8fafc",
    border: "1px solid #e2e8f0",
    borderRadius: 6,
    fontFamily: "\"SFMono-Regular\", Consolas, Menlo, monospace",
    fontSize: 10.5,
    lineHeight: 1.55,
    whiteSpace: "pre",
};

function isPendingSubmission(status: string): boolean {
    return status === "pending" || status === "judging";
}

/**
 * 学生自由练习页：读题、写代码、提交判题、参与评论讨论。
 * 判题结果由后端 Celery + Docker 沙箱异步返回，页面轮询提交状态。
 */
export function PracticePage() {
    const { problemId } = useParams<{ problemId: string }>();
    const numericId = Number(problemId);
    const user = useSelector((s: Store) => s.user);

    const [problem, setProblem] = useState<PracticeProblemDetail | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [code, setCode] = useState("");
    const [submitting, setSubmitting] = useState(false);
    const [submission, setSubmission] = useState<PracticeSubmission | null>(null);
    const [submitError, setSubmitError] = useState<string | null>(null);
    const [submissions, setSubmissions] = useState<PracticeSubmission[]>([]);
    const [submissionPage, setSubmissionPage] = useState(1);
    const [submissionPagination, setSubmissionPagination] = useState<PageInfo | null>(null);

    const [comments, setComments] = useState<PracticeComment[]>([]);
    const [commentPage, setCommentPage] = useState(1);
    const [commentPagination, setCommentPagination] = useState<PageInfo | null>(null);
    const [commentTotal, setCommentTotal] = useState(0);
    const [commentText, setCommentText] = useState("");
    const [attachCode, setAttachCode] = useState(false);
    const [commentCode, setCommentCode] = useState("");
    const [commentLanguage, setCommentLanguage] = useState("python");
    const [posting, setPosting] = useState(false);
    const [commentError, setCommentError] = useState<string | null>(null);
    const [replyTo, setReplyTo] = useState<PracticeComment | null>(null);
    const [reportTarget, setReportTarget] = useState<PracticeComment | null>(null);
    const [reportReason, setReportReason] = useState("spam");
    const [reportDetail, setReportDetail] = useState("");
    const [reporting, setReporting] = useState(false);
    const [reportError, setReportError] = useState<string | null>(null);
    const commentFormRef = useRef<HTMLDivElement>(null);

    const load = () => {
        setLoading(true);
        setError(null);
        setSubmission(null);
        setSubmitError(null);
        setSubmissions([]);
        setSubmissionPage(1);
        setSubmissionPagination(null);
        setComments([]);
        setCommentPage(1);
        setCommentPagination(null);
        setCommentTotal(0);
        setCommentText("");
        setCommentCode("");
        setAttachCode(false);
        setCommentError(null);
        setReplyTo(null);
        setReportTarget(null);
        fetchPracticeProblem(numericId)
            .then(detail => {
                setProblem(detail);
                setCode(detail.starterCode || "");
                setCommentLanguage(detail.language);
                setLoading(false);
            })
            .catch((e: ApiError) => {
                setError(e.message);
                setLoading(false);
            });
    };

    const loadComments = (page: number) => {
        if (!problem) {
            return;
        }
        fetchPracticeComments(problem.id, page, 10)
            .then(result => {
                setComments(result.comments);
                setCommentPagination(result.pagination);
                setCommentTotal(result.commentTotal);
            })
            .catch(() => {
                // 评论区加载失败不阻塞做题
            });
    };

    const loadSubmissions = (page: number) => {
        if (!problem) {
            return;
        }
        fetchPracticeSubmissions(problem.id, page, 8)
            .then(result => {
                setSubmissions(result.submissions);
                setSubmissionPagination(result.pagination);
            })
            .catch(() => {
                // 提交记录加载失败不阻塞做题
            });
    };

    useEffect(load, [numericId]);
    useEffect(() => {
        if (!problem) {
            return;
        }
        fetchPracticeComments(problem.id, commentPage, 10)
            .then(result => {
                setComments(result.comments);
                setCommentPagination(result.pagination);
                setCommentTotal(result.commentTotal);
            })
            .catch(() => {
                // 评论区加载失败不阻塞做题
            });
    }, [problem, commentPage]);

    useEffect(() => {
        if (!problem) {
            return;
        }
        fetchPracticeSubmissions(problem.id, submissionPage, 8)
            .then(result => {
                setSubmissions(result.submissions);
                setSubmissionPagination(result.pagination);
            })
            .catch(() => {
                // 提交记录加载失败不阻塞做题
            });
    }, [problem, submissionPage]);

    // 等待判题结果：pending / judging 时每 1.5 秒轮询一次
    const inFlight = !!submission && isPendingSubmission(submission.status);
    const submissionId = submission ? submission.id : null;
    useEffect(() => {
        if (!inFlight || !submissionId) {
            return;
        }
        const timer = window.setInterval(() => {
            fetchPracticeSubmission(submissionId)
                .then(result => {
                    setSubmission(result.submission);
                    setSubmissions(current => current.map(item =>
                        item.id === result.submission.id ? result.submission : item));
                })
                .catch(() => {
                    // 网络抖动不打断页面
                });
        }, 1500);
        return () => window.clearInterval(timer);
    }, [inFlight, submissionId]);

    const handleSubmit = () => {
        if (!problem || !code.trim() || submitting) {
            return;
        }
        setSubmitting(true);
        setSubmitError(null);
        submitPracticeCode(problem.id, code, problem.language)
            .then(result => {
                setSubmission(result.submission);
                setSubmissionPage(1);
                loadSubmissions(1);
                toast("已提交，正在判题", "success");
            })
            .catch((e: ApiError) => setSubmitError(e.message))
            .finally(() => setSubmitting(false));
    };

    const handlePostComment = () => {
        if (!problem || posting) {
            return;
        }
        if (!commentText.trim() && !(attachCode && commentCode.trim())) {
            setCommentError("请填写讨论内容，或勾选并填写附带的代码。");
            return;
        }
        const wasReply = !!replyTo;
        setPosting(true);
        setCommentError(null);
        createPracticeComment(problem.id, {
            content: commentText.trim(),
            code: attachCode ? commentCode : "",
            language: commentLanguage,
            parentId: replyTo ? replyTo.id : undefined,
        })
            .then(() => {
                if (wasReply) {
                    loadComments(commentPage);
                } else {
                    setCommentPage(1);
                    loadComments(1);
                }
                setCommentText("");
                setAttachCode(false);
                setCommentCode("");
                setReplyTo(null);
                toast(wasReply ? "回复已发布" : "评论已发布", "success");
            })
            .catch((e: ApiError) => setCommentError(e.message))
            .finally(() => setPosting(false));
    };

    const handleDeleteComment = (comment: PracticeComment) => {
        if (!window.confirm("确认删除这条评论？")) {
            return;
        }
        deletePracticeComment(comment.id)
            .then(() => {
                const topCount = comments.filter(item => !item.parentId).length;
                const lastTop = !comment.parentId && topCount <= 1;
                if (lastTop && commentPage > 1) {
                    setCommentPage(commentPage - 1);
                } else {
                    loadComments(commentPage);
                }
                toast("评论已删除", "success");
            })
            .catch((e: ApiError) => toast(e.message, "warning"));
    };

    const handleLike = (comment: PracticeComment) => {
        togglePracticeCommentLike(comment.id)
            .then(result => {
                setComments(current => current.map(item =>
                    item.id === comment.id
                        ? { ...item, likeCount: result.likeCount, likedByMe: result.likedByMe }
                        : item));
            })
            .catch((e: ApiError) => toast(e.message, "warning"));
    };

    const submitReport = () => {
        if (!reportTarget || reporting) {
            return;
        }
        setReporting(true);
        setReportError(null);
        reportPracticeComment(reportTarget.id, {
            reason: reportReason,
            detail: reportDetail.trim(),
        })
            .then(result => {
                toast(result.message, result.created ? "success" : "warning");
                setReportTarget(null);
                setReportDetail("");
                setReportReason("spam");
            })
            .catch((e: ApiError) => setReportError(e.message))
            .finally(() => setReporting(false));
    };

    const sampleItems = useMemo(() => problem?.samples || [], [problem]);

    const topComments = useMemo(
        () => comments.filter(comment => !comment.parentId),
        [comments]
    );
    const repliesByParent = useMemo(() => {
        const map = new Map<number, PracticeComment[]>();
        comments.forEach(comment => {
            if (comment.parentId) {
                const list = map.get(comment.parentId) || [];
                list.push(comment);
                map.set(comment.parentId, list);
            }
        });
        map.forEach(list => list.sort((a, b) => a.created.localeCompare(b.created)));
        return map;
    }, [comments]);

    const startReply = (comment: PracticeComment) => {
        setReplyTo(comment);
        setCommentError(null);
        window.setTimeout(() => {
            commentFormRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
        }, 0);
    };

    const renderComment = (comment: PracticeComment, isReply = false) => (
        <div key={comment.id}
             style={{
                 borderTop: "1px solid #eef2f7",
                 padding: "10px 0",
                 marginLeft: isReply ? 24 : 0,
                 borderLeft: isReply ? "2px solid #e2e8f0" : undefined,
                 paddingLeft: isReply ? 10 : 0,
             }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <div className="mini-avatar">{comment.nickname.slice(0, 1)}</div>
                <span className="strong" style={{ fontSize: 11.5 }}>
                    {comment.nickname}
                </span>
                <span className="muted" style={{ fontSize: 10 }}>
                    {comment.username} · {formatDateTime(comment.created)}
                </span>
                <span className="comment-action"
                      style={{ marginLeft: "auto" }}
                      title={comment.likedByMe ? "取消点赞" : "点赞"}
                      onClick={() => handleLike(comment)}>
                    {comment.likedByMe ? "♥" : "♡"} {comment.likeCount}
                </span>
                <span className="comment-action"
                      onClick={() => startReply(comment)}>
                    回复{comment.replyCount > 0 ? ` ${comment.replyCount}` : ""}
                </span>
                {user && user.username !== comment.username && (
                    <span className="comment-action"
                          onClick={() => {
                              setReportTarget(comment);
                              setReportError(null);
                              setReportDetail("");
                              setReportReason("spam");
                          }}>
                        举报
                    </span>
                )}
                {(comment.canDelete || (user && user.username === comment.username)) && (
                    <span className="comment-action danger"
                          onClick={() => handleDeleteComment(comment)}>
                        删除
                    </span>
                )}
            </div>
            {isReply && comment.parentId && (
                <div className="muted" style={{ fontSize: 10, marginTop: 3 }}>
                    回复 @{comments.find(item => item.id === comment.parentId)?.nickname || "该评论"}
                </div>
            )}
            {comment.content && (
                <div style={{ whiteSpace: "pre-wrap", fontSize: 11.5, lineHeight: 1.65, color: "#334155", marginTop: 6 }}>
                    {comment.content}
                </div>
            )}
            {comment.code && (
                <div style={{ marginTop: 6 }}>
                    <span className="badge gray" style={{ marginBottom: 4 }}>
                        代码 · {LanguageLabels[comment.language] || comment.language}
                    </span>
                    <CodeHighlight code={comment.code} language={comment.language}
                                   style={CodeBlockStyle}/>
                </div>
            )}
        </div>
    );

    if (loading) {
        return <StudentLayout active="practice">
            <div className="card"><div className="card-body muted">加载中…</div></div>
        </StudentLayout>;
    }

    if (error || !problem) {
        return (
            <StudentLayout active="practice">
                <div className="card" style={{ borderColor: "#fecaca" }}>
                    <div className="card-body" style={{ color: "#b91c1c", fontSize: 12 }}>
                        <Icon name="alert-triangle" size={13}/> {error || "题目不存在"}
                        <span className="link" style={{ marginLeft: 10 }} onClick={load}>重试</span>
                        <Link className="link" style={{ marginLeft: 10 }} to={Routes.practice}>返回题目列表</Link>
                    </div>
                </div>
            </StudentLayout>
        );
    }

    return (
        <StudentLayout active="practice">
            <div className="page-head">
                <div>
                    <div className="page-title">{problem.title}</div>
                    <div className="page-sub">
                        自由练习 · {DifficultyLabels[problem.difficulty] || problem.difficulty}
                        {" · "}{LanguageLabels[problem.language] || problem.language}
                        {" · "}单用例限时 {problem.timeLimitMs} ms
                    </div>
                </div>
                <div className="page-actions">
                    <Link className="btn btn-secondary" to={Routes.practice}>
                        <Icon name="arrow-left" size={14}/>返回题目列表
                    </Link>
                </div>
            </div>

            <div className="practice-grid">
                <div className="card">
                    <div className="card-head">
                        <div>
                            <div className="card-title">题目说明</div>
                            <div className="card-sub">
                                公开样例 {problem.sampleCount} 个 · 共 {problem.testCount} 个测试用例
                            </div>
                        </div>
                        <span className="badge blue">练习不计分</span>
                    </div>
                    <div className="card-body">
                        <div className="md-body" style={{ fontSize: 12, lineHeight: 1.7, color: "#475569" }}>
                            <MarkdownText text={problem.description || "（本题没有题面）"}/>
                        </div>
                        <div className="card-head" style={{ padding: "14px 0 8px" }}>
                            <div className="card-title" style={{ fontSize: 12.5 }}>公开样例</div>
                        </div>
                        {sampleItems.length === 0 && (
                            <div className="muted" style={{ fontSize: 11.5 }}>本题没有公开样例</div>
                        )}
                        {sampleItems.map(sample => (
                            <div key={sample.name} style={{ marginBottom: 12 }}>
                                <div className="muted" style={{ fontSize: 10.5, marginBottom: 4 }}>{sample.name}</div>
                                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                                    <div>
                                        <div className="muted" style={{ fontSize: 10, marginBottom: 3 }}>输入</div>
                                        <pre style={SampleBoxStyle}>{sample.input}</pre>
                                    </div>
                                    <div>
                                        <div className="muted" style={{ fontSize: 10, marginBottom: 3 }}>期望输出</div>
                                        <pre style={SampleBoxStyle}>{sample.expected}</pre>
                                    </div>
                                </div>
                            </div>
                        ))}
                        <div className="muted" style={{ fontSize: 10.5, marginTop: 6 }}>
                            隐藏用例不会展示输入输出，提交后只反馈通过情况。
                        </div>
                    </div>
                </div>

                <div style={{ display: "flex", flexDirection: "column", gap: 14, minWidth: 0 }}>
                    <div className="card">
                        <div className="card-head">
                            <div>
                                <div className="card-title">你的代码</div>
                                <div className="card-sub">{LanguageLabels[problem.language] || problem.language}</div>
                            </div>
                            <span className="badge gray">Ctrl+S 不影响提交</span>
                        </div>
                        <div className="practice-editor" style={{ height: 380 }}>
                            <CodeEditor path={`practice-${problem.id}.${problem.language}`}
                                        initialValue={code}
                                        language={problem.language}
                                        onChange={(_path, value) => setCode(value)}/>
                        </div>
                        <div className="card-body" style={{ paddingTop: 10, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                            <span className="muted" style={{ fontSize: 10.5 }}>
                                提交后使用判题沙箱运行全部测试用例
                            </span>
                            <button type="button" className="btn btn-primary"
                                    disabled={submitting || !code.trim()}
                                    onClick={handleSubmit}>
                                <Icon name="send" size={13}/>{submitting ? "提交中…" : "提交判题"}
                            </button>
                        </div>
                    </div>

                    {submitError && (
                        <div className="card" style={{ borderColor: "#fecaca" }}>
                            <div className="card-body" style={{ color: "#b91c1c", fontSize: 12 }}>
                                <Icon name="alert-triangle" size={13}/> {submitError}
                            </div>
                        </div>
                    )}

                    {submission && (
                        <div className="card">
                            <div className="card-head">
                                <div>
                                    <div className="card-title">判题结果</div>
                                    <div className="card-sub">
                                        提交 #{submission.id} · {formatDateTime(submission.created)}
                                    </div>
                                </div>
                                <span className={"badge " + (isPendingSubmission(submission.status) ? "amber" : verdictMeta(submission.verdict).tone)}>
                                    {isPendingSubmission(submission.status)
                                        ? (submission.status === "judging" ? "判题中" : "排队中")
                                        : verdictMeta(submission.verdict).label}
                                </span>
                            </div>
                            <div className="card-body">
                                {submission.status === "failed" && (
                                    <div className="muted" style={{ color: "#b91c1c", whiteSpace: "pre-wrap", fontSize: 11 }}>
                                        {submission.judgeError || "判题失败，请稍后重试"}
                                    </div>
                                )}
                                {!isPendingSubmission(submission.status) && submission.totalCount > 0 && (
                                    <div className="muted" style={{ fontSize: 11, marginBottom: 8 }}>
                                        通过 {submission.passedCount}/{submission.totalCount}
                                        {" · "}样例 {submission.samplePassed}/{submission.sampleTotal}
                                        {" · "}隐藏 {submission.hiddenPassed}/{submission.hiddenTotal}
                                        {" · "}最大耗时 {submission.timeMs} ms
                                    </div>
                                )}
                                {submission.compileOutput && (
                                    <pre style={{ ...CodeBlockStyle, color: "#b91c1c" }}>{submission.compileOutput}</pre>
                                )}
                                {submission.results.map(item => (
                                    <div key={item.index} style={{ marginBottom: 8 }}>
                                        <div className={"badge " + verdictMeta(item.verdict).tone}>
                                            {verdictMeta(item.verdict).label}
                                        </div>
                                        <span style={{ marginLeft: 6, fontSize: 11.5 }}>{item.name}</span>
                                        <span className="muted" style={{ marginLeft: 6, fontSize: 10 }}>
                                            {item.timeMs} ms
                                        </span>
                                        {item.isSample && (item.outputExcerpt || item.errorExcerpt) && (
                                            <pre style={{ ...CodeBlockStyle, marginTop: 4 }}>
                                                {item.errorExcerpt || item.outputExcerpt}
                                            </pre>
                                        )}
                                    </div>
                                ))}
                            </div>
                        </div>
                    )}

                    <div className="card">
                        <div className="card-head">
                            <div>
                                <div className="card-title">我的提交</div>
                                <div className="card-sub">点击记录查看当次判题结果</div>
                            </div>
                        </div>
                        <div className="card-body" style={{ paddingTop: 8 }}>
                            {submissions.length === 0 && (
                                <div className="muted" style={{ fontSize: 11.5 }}>还没有提交记录</div>
                            )}
                            {submissions.map(item => (
                                <div key={item.id}
                                     className={"submission-history-item" + (submission?.id === item.id ? " active" : "")}
                                     onClick={() => {
                                         fetchPracticeSubmission(item.id)
                                             .then(result => setSubmission(result.submission))
                                             .catch((e: ApiError) => toast(e.message, "warning"));
                                     }}>
                                    <span className="badge gray">#{item.id}</span>
                                    <span className={"badge " + (
                                        isPendingSubmission(item.status) ? "amber" :
                                        verdictMeta(item.verdict).tone
                                    )}>
                                        {isPendingSubmission(item.status)
                                            ? (item.status === "judging" ? "判题中" : "排队中")
                                            : verdictMeta(item.verdict).label}
                                    </span>
                                    {item.totalCount > 0 && (
                                        <span className="muted" style={{ fontSize: 10.5 }}>
                                            {item.passedCount}/{item.totalCount}
                                        </span>
                                    )}
                                    <span className="muted" style={{ marginLeft: "auto", fontSize: 10 }}>
                                        {formatDateTime(item.created)}
                                    </span>
                                </div>
                            ))}
                            <Pagination page={submissionPagination} compact
                                        onChange={page => setSubmissionPage(page)}/>
                        </div>
                    </div>
                </div>
            </div>

            {/* 评论区 */}
            <div className="card" style={{ marginTop: 14 }}>
                <div className="card-head">
                    <div>
                        <div className="card-title">题目讨论</div>
                        <div className="card-sub">{commentTotal} 条评论 · 可以讨论思路并附上代码</div>
                    </div>
                </div>
                <div className="card-body">
                    <div ref={commentFormRef}
                         style={{ border: "1px solid #e2e8f0", borderRadius: 8, padding: 10, marginBottom: 14 }}>
                        {replyTo && (
                            <div className="muted"
                                 style={{ fontSize: 11, marginBottom: 6, display: "flex", alignItems: "center", gap: 8 }}>
                                <span>正在回复 @{replyTo.nickname}</span>
                                <span className="link" style={{ fontSize: 10 }}
                                      onClick={() => setReplyTo(null)}>取消回复</span>
                            </div>
                        )}
                        <textarea className="input"
                                  style={{ minHeight: 76, fontSize: 11.5, lineHeight: 1.55 }}
                                  placeholder={replyTo
                                      ? `回复 @${replyTo.nickname}：写下你的回复…`
                                      : "说说你的思路、遇到的问题，或回答其他同学…"}
                                  value={commentText}
                                  onChange={event => setCommentText(event.target.value)}/>
                        <div style={{ display: "flex", alignItems: "center", gap: 12, marginTop: 8 }}>
                            <label className="muted" style={{ fontSize: 11, display: "flex", alignItems: "center", gap: 5 }}>
                                <input type="checkbox" checked={attachCode}
                                       onChange={event => {
                                           setAttachCode(event.target.checked);
                                           if (event.target.checked && !commentCode) {
                                               setCommentCode(code);
                                           }
                                       }}/>
                                附上代码
                            </label>
                            {attachCode && (
                                <select className="select"
                                        style={{ height: 26, fontSize: 10.5 }}
                                        value={commentLanguage}
                                        onChange={event => setCommentLanguage(event.target.value)}>
                                    {Object.keys(LanguageLabels).map(key => (
                                        <option key={key} value={key}>{LanguageLabels[key]}</option>
                                    ))}
                                </select>
                            )}
                            <button type="button" className="btn btn-primary btn-sm"
                                    style={{ marginLeft: "auto" }}
                                    disabled={posting}
                                    onClick={handlePostComment}>
                                <Icon name="send" size={12}/>{posting ? "发布中…" : (replyTo ? "发布回复" : "发布讨论")}
                            </button>
                        </div>
                        {attachCode && (
                            <textarea className="input"
                                      style={{ ...CodeBlockStyle, width: "100%", minHeight: 100, marginTop: 8 }}
                                      value={commentCode}
                                      placeholder="粘贴与题目相关的代码…"
                                      onChange={event => setCommentCode(event.target.value)}/>
                        )}
                        {commentError && (
                            <div style={{ color: "#b91c1c", fontSize: 11, marginTop: 6 }}>{commentError}</div>
                        )}
                    </div>

                    {topComments.length === 0 && (
                        <div className="muted" style={{ fontSize: 11.5 }}>还没有讨论，来发第一条吧。</div>
                    )}
                    {topComments.map(comment => (
                        <div key={comment.id}>
                            {renderComment(comment)}
                            {(repliesByParent.get(comment.id) || []).map(reply => renderComment(reply, true))}
                        </div>
                    ))}
                    <Pagination page={commentPagination} label="讨论"
                                onChange={page => setCommentPage(page)}/>
                </div>
            </div>

            {reportTarget && (
                <div className="modal-backdrop"
                     onClick={() => {
                         if (!reporting) {
                             setReportTarget(null);
                         }
                     }}>
                    <div className="modal-card" onClick={event => event.stopPropagation()}>
                        <div className="modal-head">
                            <div>
                                <div className="card-title">举报讨论</div>
                                <div className="card-sub">
                                    @{reportTarget.nickname}：{reportTarget.content.slice(0, 40) || "（代码）"}
                                </div>
                            </div>
                            <span className="link" onClick={() => !reporting && setReportTarget(null)}>关闭</span>
                        </div>
                        <div className="modal-body">
                            <div className="field">
                                <div className="label">举报原因</div>
                                <select className="select" value={reportReason}
                                        onChange={event => setReportReason(event.target.value)}>
                                    <option value="spam">垃圾广告</option>
                                    <option value="abuse">人身攻击</option>
                                    <option value="inappropriate">不当内容</option>
                                    <option value="other">其他</option>
                                </select>
                            </div>
                            <div className="field" style={{ marginTop: 10 }}>
                                <div className="label">补充说明（可选）</div>
                                <textarea className="input"
                                          style={{ minHeight: 70, fontSize: 11.5 }}
                                          value={reportDetail}
                                          placeholder="请说明举报原因，便于教师处理…"
                                          onChange={event => setReportDetail(event.target.value)}/>
                            </div>
                            {reportError && (
                                <div className="login-error" style={{ marginTop: 8 }}>
                                    <Icon name="alert-triangle" size={12}/>{reportError}
                                </div>
                            )}
                        </div>
                        <div className="modal-foot">
                            <button type="button" className="btn btn-secondary btn-sm"
                                    disabled={reporting}
                                    onClick={() => setReportTarget(null)}>
                                取消
                            </button>
                            <button type="button" className="btn btn-primary btn-sm"
                                    disabled={reporting}
                                    onClick={submitReport}>
                                <Icon name="flag" size={12}/>{reporting ? "提交中…" : "提交举报"}
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </StudentLayout>
    );
}
