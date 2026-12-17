import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ExamReviews, fetchExamReviews } from "../../api/agent";
import { AgentReviewPanel } from "../../components/AgentReviewPanel";

import { PageHead, Table, UserContext } from "../../ui";

const reviews = (examId: number, sessionId?: number) =>
    `/manage/${examId}/reviews${sessionId ? "/" + sessionId : ""}`;

export function ExamReviewPage() {
    const { examId, sessionId } = useParams<{ examId: string; sessionId?: string }>();
    const user = React.useContext(UserContext);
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
    const back = <Link className="button" to={reviews(examId)}>← 返回考生列表</Link>;

    return <section className="exam-reviews">
        {error ? <div className="card card-body" role="alert">{error}　<Link className="link" to="/manage">返回考试管理</Link></div>
            : !data ? <p role="status">正在读取会话…</p>
            : sessionId ? <>
                <div className="actions filters">
                    {back}
                    {current && <div className="actions">
                        {index > 0 && <Link className="button" to={reviews(examId, rows[index - 1].sessionId)}>上一条</Link>}
                        <span className="muted">{index + 1} / {rows.length}</span>
                        {index + 1 < rows.length && <Link className="button" to={reviews(examId, rows[index + 1].sessionId)}>下一条</Link>}
                    </div>}
                </div>
                {current ? <AgentReviewPanel key={sessionId} sessionId={current.sessionId}/>
                    : <p role="alert">本场考试没有对应的交互记录。</p>}
            </> : <>
                <PageHead title={"考生结算 · " + data.title}>
                    <Link className="button" to="/manage">返回考试管理</Link>
                </PageHead>
                <div className="actions filters">
                    <input type="search" placeholder="搜索考生姓名、账号或题目" aria-label="搜索考生或题目" value={query}
                        onChange={event => setQuery(event.target.value)}/>
                    <span>{new Set(rows.map(row => row.student)).size} 名考生 · {rows.length} 条会话</span>
                </div>
                <Table headings={["考生", "题目", "AI 模式", "对话轮数", "操作"]}
                    empty={data.sessions.length ? "没有匹配的记录" : "本场考试暂无 AI 交互记录"}>
                    {rows.map(row => <tr key={row.sessionId}>
                        <td>{row.nickname || row.student}{row.nickname && <div>{row.student}</div>}</td>
                        <td>{row.problem}</td><td>{row.level}</td><td>{row.rounds}</td>
                        <td><Link to={reviews(examId, row.sessionId)}>查看结算</Link></td>
                    </tr>)}
                </Table>
            </>}
    </section>;
}
