import React, { useEffect, useState } from "react";
import { TeacherLayout } from "../../layouts/TeacherLayout";
import { CodeHighlight } from "../../components/CodeHighlight";
import { Icon } from "../../components/Icon";
import { Pagination } from "../../components/Pagination";
import { toast } from "../../components/Toast";
import { formatDateTime } from "../../api/format";
import { ApiError } from "../../api/client";
import {
    CommentReport,
    PageInfo,
    fetchCommentReports,
    handleCommentReport,
} from "../../api/practice";

const StatusLabels: Record<string, string> = {
    pending: "待处理",
    resolved: "已处理",
    dismissed: "已驳回",
    all: "全部",
};

const codeStyle: React.CSSProperties = {
    margin: "6px 0 0",
    maxHeight: 180,
    overflow: "auto",
    padding: "7px 9px",
    background: "#f8fafc",
    border: "1px solid #e2e8f0",
    borderRadius: 6,
    fontSize: 10.5,
    lineHeight: 1.55,
    whiteSpace: "pre",
};

/**
 * 教师 / 管理员处理评论举报：保留评论、删除评论或驳回举报。
 */
export function CommentReportsPage() {
    const [status, setStatus] = useState("pending");
    const [page, setPage] = useState(1);
    const [reports, setReports] = useState<CommentReport[]>([]);
    const [pagination, setPagination] = useState<PageInfo | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [notes, setNotes] = useState<Record<number, string>>({});
    const [handlingId, setHandlingId] = useState<number | null>(null);

    const load = (targetPage: number = page, targetStatus: string = status) => {
        setLoading(true);
        setError(null);
        fetchCommentReports(targetStatus, targetPage, 10)
            .then(result => {
                setReports(result.reports);
                setPagination(result.pagination);
                setLoading(false);
            })
            .catch((e: ApiError) => {
                setError(e.message);
                setLoading(false);
            });
    };

    useEffect(() => {
        load(page, status);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [page, status]);

    const handle = (report: CommentReport, action: "resolve" | "delete" | "dismiss") => {
        if (handlingId !== null) {
            return;
        }
        const confirmText = action === "delete"
            ? "确认删除这条评论？删除后学生将无法再看到它。"
            : (action === "dismiss" ? "确认驳回这条举报？" : "确认保留评论并处理该举报？");
        if (!window.confirm(confirmText)) {
            return;
        }
        setHandlingId(report.id);
        handleCommentReport(report.id, action, notes[report.id] || "")
            .then(result => {
                toast(result.message, "success");
                load(page, status);
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setHandlingId(null));
    };

    return (
        <TeacherLayout breadcrumb={["工作台", "评论举报"]}>
            <div className="page-head">
                <div>
                    <div className="page-title">评论举报</div>
                    <div className="page-sub">
                        处理自由练习讨论区中的举报；删除评论会同时移除其回复。
                    </div>
                </div>
                <div className="page-actions">
                    {Object.keys(StatusLabels).map(key => (
                        <button type="button" key={key}
                                className={"btn btn-sm " + (status === key ? "btn-primary" : "btn-secondary")}
                                onClick={() => {
                                    setStatus(key);
                                    setPage(1);
                                }}>
                            {StatusLabels[key]}
                        </button>
                    ))}
                </div>
            </div>

            {error && (
                <div className="card" style={{ borderColor: "#fecaca", marginBottom: 14 }}>
                    <div className="card-body" style={{ color: "#b91c1c", fontSize: 12 }}>
                        <Icon name="alert-triangle" size={13}/> {error}
                        <span className="link" style={{ marginLeft: 10 }} onClick={() => load()}>
                            重试
                        </span>
                    </div>
                </div>
            )}

            {loading && (
                <div className="card"><div className="card-body muted">加载中…</div></div>
            )}

            {!loading && reports.length === 0 && (
                <div className="card">
                    <div className="card-body muted" style={{ fontSize: 12 }}>
                        {status === "pending" ? "当前没有待处理的举报。" : "这一分类下没有举报记录。"}
                    </div>
                </div>
            )}

            {!loading && reports.map(report => (
                <div className="card" key={report.id} style={{ marginBottom: 12 }}>
                    <div className="card-head">
                        <div>
                            <div className="card-title">
                                #{report.id} · {report.reasonLabel}
                                <span className={"badge " + (
                                    report.status === "pending" ? "amber" :
                                    report.status === "resolved" ? "green" : "gray"
                                )} style={{ marginLeft: 8 }}>
                                    {StatusLabels[report.status] || report.statusLabel}
                                </span>
                            </div>
                            <div className="card-sub">
                                {report.reporter}（{report.reporterUsername}）举报
                                {" · "}{report.author}（{report.authorUsername}）
                                {" · "}{formatDateTime(report.created)}
                            </div>
                        </div>
                    </div>
                    <div className="card-body">
                        {report.detail && (
                            <div className="muted" style={{ fontSize: 11.5, marginBottom: 8 }}>
                                补充说明：{report.detail}
                            </div>
                        )}
                        <div className="report-comment-box">
                            {report.content && (
                                <div style={{ whiteSpace: "pre-wrap", fontSize: 11.5, lineHeight: 1.65, color: "#334155" }}>
                                    {report.content}
                                </div>
                            )}
                            {report.code && (
                                <CodeHighlight code={report.code} language={report.language}
                                               style={codeStyle}/>
                            )}
                            {!report.content && !report.code && (
                                <div className="muted" style={{ fontSize: 11 }}>评论内容已不存在</div>
                            )}
                        </div>
                        {report.status === "pending" ? (
                            <div style={{ marginTop: 10 }}>
                                <input className="input"
                                       style={{ height: 30, fontSize: 11.5 }}
                                       placeholder="处理说明（可选，会通知举报人）"
                                       value={notes[report.id] || ""}
                                       onChange={event => setNotes(current => ({
                                           ...current, [report.id]: event.target.value,
                                       }))}/>
                                <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                                    <button type="button" className="btn btn-secondary btn-sm"
                                            disabled={handlingId !== null}
                                            onClick={() => handle(report, "resolve")}>
                                        保留评论
                                    </button>
                                    <button type="button" className="btn btn-secondary btn-sm"
                                            style={{ color: "#dc2626" }}
                                            disabled={handlingId !== null}
                                            onClick={() => handle(report, "delete")}>
                                        删除评论
                                    </button>
                                    <button type="button" className="btn btn-ghost btn-sm"
                                            disabled={handlingId !== null}
                                            onClick={() => handle(report, "dismiss")}>
                                        驳回举报
                                    </button>
                                </div>
                            </div>
                        ) : (
                            <div className="muted" style={{ fontSize: 10.5, marginTop: 8 }}>
                                处理人：{report.handledBy || "—"}
                                {report.handledAt && ` · ${formatDateTime(report.handledAt)}`}
                                {report.resolutionNote && ` · ${report.resolutionNote}`}
                            </div>
                        )}
                    </div>
                </div>
            ))}

            <Pagination page={pagination} label="举报"
                        onChange={next => setPage(next)}/>
        </TeacherLayout>
    );
}
