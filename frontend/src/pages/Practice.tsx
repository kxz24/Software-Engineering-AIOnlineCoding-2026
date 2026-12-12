import React, { useContext, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
    createPracticeComment, deletePracticeComment, fetchPracticeComments, fetchPracticeProblem, fetchPracticeProblems, fetchPracticeSubmission,
    fetchPracticeSubmissions, PracticeComment, PracticeProblemDetail, reportPracticeComment, submitPracticeCode, togglePracticeCommentLike,
} from "../api/practice";
import { formatDateTime } from "../api/format";
import { submissionLabel, verdictMeta } from "../api/judge";
import { Field, levels, Modal, PageHead, Pager, Status, Table, useAction, useResource, UserContext, value } from "../ui";
import { DocumentText, Samples } from "../workspace/DocumentText";
import { Editor } from "../workspace/Editor";

export function PracticeList() {
    const problems = useResource(() => fetchPracticeProblems(), []);
    const [keyword, setKeyword] = useState("");
    const [difficulty, setDifficulty] = useState("");
    const [language, setLanguage] = useState("");
    const rows = problems.data?.problems.filter(problem => (!difficulty || problem.difficulty === difficulty) &&
        (!language || problem.language === language) && problem.title.toLowerCase().includes(keyword.toLowerCase().trim()));
    return <>
        <PageHead title="自由练习"/>
        <div className="actions filters">
            <input type="search" placeholder="搜索题目" aria-label="搜索练习题" value={keyword} onChange={event => setKeyword(event.target.value)}/>
            <select aria-label="难度" value={difficulty} onChange={event => setDifficulty(event.target.value)}>
                <option value="">全部难度</option>{Object.entries(levels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>
            <select aria-label="语言" value={language} onChange={event => setLanguage(event.target.value)}>
                <option value="">全部语言</option>{Array.from(new Set(problems.data?.problems.map(problem => problem.language) || []))
                    .map(value => <option key={value}>{value}</option>)}</select>
        </div>
        {problems.error && <Status error={problems.error} retry={problems.reload}/>}
        {rows ? <Table headings={["题目", "难度", "语言", "讨论", ""]}>{rows.map(problem => <tr key={problem.id}>
            <td><Link to={"/practice/" + problem.id}>{problem.title}</Link></td><td>{levels[problem.difficulty]}</td>
            <td>{problem.language}</td><td>{problem.commentCount}</td><td><Link to={"/practice/" + problem.id}>开始练习</Link></td>
        </tr>)}</Table> : !problems.error && <Status/>}
    </>;
}

export function Practice() {
    const id = Number(useParams<{ problemId: string }>().problemId);
    const problem = useResource(() => fetchPracticeProblem(id), [id]);
    if (problem.error) return <Status error={problem.error} retry={problem.reload}/>;
    if (problem.data?.id !== id || !problem.data) return <Status/>;
    return <PracticeDetail key={id} problem={problem.data}/>;
}

function PracticeDetail({ problem }: { problem: PracticeProblemDetail }) {
    const user = useContext(UserContext);
    const key = "practice:" + user?.id + ":" + problem.id;
    const [code, setCode] = useState(() => {
        try { return localStorage.getItem(key) ?? problem.starterCode; }
        catch { return problem.starterCode; }
    });
    const [draftError, setDraftError] = useState("");
    const [submissionId, setSubmissionId] = useState<number>();
    const [page, setPage] = useState(1);
    const history = useResource(() => fetchPracticeSubmissions(problem.id, page), [problem.id, page], 5000);
    const result = useResource(() => submissionId ? fetchPracticeSubmission(submissionId) : Promise.resolve(undefined), [submissionId], submissionId ? 3500 : 0);
    const action = useAction();
    return <>
        <PageHead title={problem.title}><Link to="/practice">返回题库</Link></PageHead>
        <div className="practice-grid">
            <section><h2>题面</h2><DocumentText text={problem.description}/>
                {!!problem.samples.length && <details><summary>公开样例</summary><Samples samples={problem.samples}/></details>}
            </section>
            <section className="stack">
                <div className="practice-editor"><Editor filename={"practice-" + problem.id} language={problem.language} text={code} onChange={next => {
                    setCode(next);
                    try { localStorage.setItem(key, next); setDraftError(""); } catch { setDraftError("草稿保存失败"); }
                }}/></div>
                {draftError && <Status error={draftError}/>}
                {action.feedback}
                <div className="actions"><button className="primary" disabled={action.busy || !code.trim()} onClick={() => action.run(async () => {
                    const next = await submitPracticeCode(problem.id, code, problem.language);
                    setSubmissionId(next.submission.id); setPage(1); history.reload();
                })}>提交代码</button><span>{problem.language}</span></div>
                {result.error && <Status error={result.error} retry={result.reload}/>}
                {result.data?.submission.id === submissionId && result.data && <section className="sheet">
                    <h3>{submissionLabel(result.data.submission).label}</h3>
                    {result.data.submission.compileOutput && <pre>{result.data.submission.compileOutput}</pre>}
                    {result.data.submission.judgeError && <Status error={result.data.submission.judgeError}/>}
                    {!!result.data.submission.results?.length && <Table headings={["用例", "结果"]}>{result.data.submission.results.map(test => <tr key={test.index}>
                        <td>{test.name}{test.outputExcerpt && <pre>{test.outputExcerpt}</pre>}{test.errorExcerpt && <pre>{test.errorExcerpt}</pre>}</td>
                        <td>{verdictMeta(test.verdict).label}</td></tr>)}</Table>}
                </section>}
            </section>
        </div>
        <section className="section"><h2>我的提交</h2>
            {history.error && <Status error={history.error} retry={history.reload}/>}
            {history.data ? <>
                <Table headings={["提交时间", "结果", ""]}>{history.data.submissions.map(item => <tr key={item.id}>
                    <td>{formatDateTime(item.created)}</td><td>{submissionLabel(item).label}</td>
                    <td><button aria-pressed={submissionId === item.id} onClick={() => setSubmissionId(item.id)}>查看</button></td>
                </tr>)}</Table>
                <Pager page={page} previous={history.data.pagination.hasPrevious} next={history.data.pagination.hasNext} change={setPage}/>
            </> : !history.error && <Status/>}
        </section>
        <Discussion problem={problem}/>
    </>;
}

function Discussion({ problem }: { problem: PracticeProblemDetail }) {
    const [page, setPage] = useState(1);
    const [reply, setReply] = useState<PracticeComment>();
    const [reported, setReported] = useState<PracticeComment>();
    const [removed, setRemoved] = useState<PracticeComment>();
    const [addingCode, setAddingCode] = useState(false);
    const comments = useResource(() => fetchPracticeComments(problem.id, page), [problem.id, page]);
    const action = useAction();
    const moderation = useAction();
    return <section className="section" id="comments">
        <h2>题目讨论</h2>
        <form className="form sheet" onSubmit={event => {
            event.preventDefault();
            const form = event.currentTarget;
            const content = value(form, "comment").trim();
            const code = value(form, "code");
            action.run(async () => {
                if (!content) throw new Error("请输入讨论内容");
                await createPracticeComment(problem.id, { content, code, language: problem.language, parentId: reply?.id });
                form.reset(); setReply(undefined); setAddingCode(false); setPage(1); comments.reload();
            }, "讨论已发布");
        }}>
            <Field label={reply ? "回复 " + (reply.nickname || reply.username) : "讨论内容"}><textarea name="comment" required/></Field>
            {addingCode && <Field label="代码"><textarea className="code" name="code"/></Field>}
            {action.feedback}
            <div className="actions"><button className="primary" disabled={action.busy}>发布</button>
                <button type="button" onClick={() => setAddingCode(!addingCode)}>{addingCode ? "移除代码" : "附加代码"}</button>
                {reply && <button type="button" onClick={() => setReply(undefined)}>取消回复</button>}</div>
        </form>
        {comments.error && <Status error={comments.error} retry={comments.reload}/>}
        {moderation.feedback}
        {comments.data ? <>
            <ul className="record-list">{comments.data.comments.filter(item => item.parentId === null)
                .flatMap(parent => [parent, ...comments.data!.comments.filter(item => item.parentId === parent.id)])
                .map(item => <li key={item.id} id={"comment-" + item.id} className={item.parentId === null ? "" : "discussion-reply"}>
                <div className="actions"><strong>{item.nickname || item.username}</strong><time>{formatDateTime(item.created)}</time></div>
                <DocumentText text={item.content}/>{item.code && <pre>{item.code}</pre>}
                <div className="actions">
                    <button className="text-button" aria-pressed={item.likedByMe} disabled={moderation.busy} onClick={() => moderation.run(async () => {
                        await togglePracticeCommentLike(item.id); comments.reload();
                    })}>点赞 {item.likeCount}</button>
                    <button className="text-button" onClick={() => {
                        setReply(item);
                        document.querySelector<HTMLTextAreaElement>('textarea[name="comment"]')?.focus();
                    }}>回复{item.replyCount ? " " + item.replyCount : ""}</button>
                    <button className="text-button" onClick={() => setReported(item)}>举报</button>
                    {item.canDelete && <button className="text-button" onClick={() => setRemoved(item)}>删除</button>}
                </div>
            </li>)}</ul>
            {!comments.data.comments.length && <Status>暂无讨论</Status>}
            <Pager page={page} previous={comments.data.pagination.hasPrevious} next={comments.data.pagination.hasNext} change={setPage}/>
        </> : !comments.error && <Status/>}
        {reported && <Modal title="举报讨论" close={() => setReported(undefined)}>
            <form className="form" onSubmit={event => {
                event.preventDefault();
                const form = event.currentTarget;
                moderation.run(async () => {
                    await reportPracticeComment(reported.id, { reason: value(form, "reason"), detail: value(form, "detail") });
                    setReported(undefined);
                }, "举报已提交");
            }}>
                <Field label="原因"><select name="reason"><option value="spam">垃圾广告</option><option value="abuse">人身攻击</option>
                    <option value="inappropriate">不当内容</option><option value="other">其他</option></select></Field>
                <Field label="补充说明"><textarea name="detail"/></Field>{moderation.feedback}
                <button className="primary" disabled={moderation.busy}>提交举报</button>
            </form>
        </Modal>}
        {removed && <Modal title="删除讨论" close={() => setRemoved(undefined)}>
            <p>删除这条讨论？</p>{moderation.feedback}<button className="danger" disabled={moderation.busy} onClick={() => moderation.run(async () => {
                await deletePracticeComment(removed.id); setRemoved(undefined); comments.reload();
            })}>确认删除</button>
        </Modal>}
    </section>;
}
