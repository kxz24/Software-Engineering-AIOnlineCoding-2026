import React, { useEffect, useState } from "react";
import { useSelector } from "react-redux";
import { Link, useParams } from "react-router-dom";
import { ExamReviews, fetchExamReviews } from "../../api/agent";
import { Routes } from "../../api/urls";
import { AgentReviewPanel } from "../../components/AgentReviewPanel";
import { TeacherLayout } from "../../layouts/TeacherLayout";
import { Store } from "../../store";

export function ExamReviewPage() {
    const { examId, sessionId } = useParams<{ examId: string; sessionId?: string }>();
    const user = useSelector((s: Store) => s.user);
    return <ReviewList key={`${user?.username}:${examId}`} examId={Number(examId)} sessionId={sessionId}/>;
}

function ReviewList({ examId, sessionId }: { examId: number; sessionId?: string }) {
    const [data, setData] = useState<ExamReviews>();
    const [error, setError] = useState("");
    const [query, setQuery] = useState("");
    useEffect(() => {
        let live = true;
        fetchExamReviews(examId).then(result => {
            if (live) setData(result);
        }).catch(reason => {
            if (live) setError(reason.message);
        });
        return () => { live = false; };
    }, [examId]);

    const rows = (data?.sessions || []).filter(row =>
        [row.student, row.nickname, row.problem].some(value =>
            (value || "").toLowerCase().includes(query.trim().toLowerCase())));
    const index = rows.findIndex(row => String(row.sessionId) === sessionId);
    const current = rows[index];
    const back = <Link className="btn btn-secondary" to={Routes.examReviews(examId)}>← 返回考生列表</Link>;

    return <TeacherLayout breadcrumb={["考试管理", data?.title || "考试", "考生结算"]}>
        {error ? <div className="card card-body" role="alert">{error}　<Link className="link" to={Routes.examManage}>返回考试管理</Link></div>
            : !data ? <p role="status">正在读取会话…</p>
            : sessionId ? <>
                <div className="page-head">
                    {back}
                    {current && <div className="page-actions">
                        {index > 0 && <Link className="btn btn-secondary" to={Routes.examReviews(examId, rows[index - 1].sessionId)}>上一条</Link>}
                        <span className="muted">{index + 1} / {rows.length}</span>
                        {index + 1 < rows.length && <Link className="btn btn-secondary" to={Routes.examReviews(examId, rows[index + 1].sessionId)}>下一条</Link>}
                    </div>}
                </div>
                {current ? <AgentReviewPanel key={sessionId} sessionId={current.sessionId}/>
                    : <p role="alert">本场考试没有对应的交互记录。</p>}
            </> : <>
                <div className="page-head">
                    <div>
                        <div className="page-title">考生结算</div>
                        <div className="page-sub">{data.title} · 仅列出有 AI 交互记录的考生和题目</div>
                    </div>
                    <Link className="btn btn-secondary" to={Routes.examManage}>返回考试管理</Link>
                </div>
                <div className="card manage-card">
                    <div className="card-head">
                        <div className="card-title">{new Set(rows.map(row => row.student)).size} 名考生 · {rows.length} 条会话</div>
                        <input className="input" style={{ maxWidth: "min(280px, 55%)" }} type="search"
                            placeholder="搜索考生姓名、账号或题目" aria-label="搜索考生或题目" value={query}
                            onChange={event => setQuery(event.target.value)}/>
                    </div>
                    <div style={{ overflowX: "auto" }}>
                        <table className="table">
                            <thead><tr><th>考生</th><th>题目</th><th>AI 模式</th><th>对话轮数</th><th>操作</th></tr></thead>
                            <tbody>
                                {rows.map(row => <tr key={row.sessionId}>
                                    <td><div className="strong">{row.nickname || row.student}</div>
                                        {row.nickname && <div className="sub">{row.student}</div>}</td>
                                    <td>{row.problem}</td><td>{row.level}</td><td>{row.rounds}</td>
                                    <td><Link className="link" to={Routes.examReviews(examId, row.sessionId)}>查看结算</Link></td>
                                </tr>)}
                                {!rows.length && <tr><td colSpan={5}>{data.sessions.length ? "没有匹配的记录" : "本场考试暂无 AI 交互记录"}</td></tr>}
                            </tbody>
                        </table>
                    </div>
                </div>
            </>}
    </TeacherLayout>;
}
