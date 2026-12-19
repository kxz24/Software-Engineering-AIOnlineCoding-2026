import React, { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { AnswerState, fetchMyExam, fetchMyExams, fetchExamStatus, fetchSubmission, StudentExamDetail, SubmissionDetail } from "../api/client";
import { formatDateTime } from "../api/format";
import { isPending, submissionLabel, verdictMeta } from "../api/judge";
import { Dates, examStates, Modal, PageHead, Status, Table, useResource } from "../ui";
import { DocumentText } from "../workspace/DocumentText";

export const answerLabels: Record<AnswerState, string> = {
    failed: "判题失败",
    unsubmitted: "未提交", judging: "判题中", submitted: "已提交",
    full: "已满分", exhausted: "次数已用完", review: "待复核",
};

export function scoringLabel(mode?: string) {
    return mode === "last" ? "最后一次有效提交计分" : "最高分计分";
}

function examProgress(states: AnswerState[]) {
    const total = states.length;
    const full = states.filter(s => s === "full").length;
    const exhausted = states.filter(s => s === "exhausted").length;
    const submitted = states.filter(s => s !== "unsubmitted").length;
    if (!submitted) return { label: "未提交", tone: "" };
    if (full === total) return { label: "全部满分", tone: "full" };
    if (states.includes("judging")) return { label: "判题中", tone: "active" };
    if (states.includes("failed")) return { label: "判题失败", tone: "active" };
    if (states.includes("review")) return { label: "待复核", tone: "active" };
    if (full + exhausted === total) return { label: full ? full + "题满分，其余次数已用完" : "次数已用完", tone: "exhausted" };
    const labels = [`已提交 ${submitted}/${total}题`];
    if (full) labels.push(full + "题满分");
    return { label: labels.join("，"), tone: "active" };
}

function AnswerSummary({ detail }: { detail: StudentExamDetail }) {
    const submitted = detail.problems.filter(p => p.progress?.used).length;
    return <section className="sheet stack answer-summary" aria-label="答题情况">
        <header><h2>答题情况</h2><span>已提交 {submitted}/{detail.problems.length}题</span></header>
        <Table headings={["题目", "状态", "当前得分", "用例通过", "剩余次数"]}>
            {detail.problems.map(problem => {
                const progress = problem.progress;
                if (!progress) return null;
                return <tr key={problem.problemId}>
                    <td>{problem.title}</td>
                    <td><span className={"state " + progress.state}>{answerLabels[progress.state]}</span></td>
                    <td>{progress.score ?? "—"} / {problem.score}</td>
                    <td>{progress.total ? progress.passed + " / " + progress.total : "—"}</td>
                    <td>{Math.max(0, detail.submitLimit - progress.used)}</td>
                </tr>;
            })}
        </Table>
        {submitted > 0 && <Link to={"/exams/" + detail.id + "/result"}>查看提交记录</Link>}
    </section>;
}

export function ExamList() {
    const report = useLocation().pathname === "/reports";
    const exams = useResource(fetchMyExams, [], report ? 0 : 30000,
        data => data.exams.some(e => !!e.answerStates?.includes("judging")));
    const [filter, setFilter] = useState("");
    const priority: Record<string, number> = { ongoing: 0, upcoming: 1, finished: 2 };
    const rows = exams.data?.exams.filter(exam => report ? exam.studentStatus === "finished" : !filter || filter === exam.studentStatus)
        .sort((a, b) => priority[a.studentStatus] - priority[b.studentStatus]
            || (a.studentStatus === "finished" ? (b.endTime || "").localeCompare(a.endTime || "") : (a.startTime || "").localeCompare(b.startTime || "")));
    return <>
        <PageHead title={report ? "成绩报告" : "我的考试"}/>
        {!report && <div className="actions filters"><select aria-label="考试状态" value={filter} onChange={event => setFilter(event.target.value)}>
            <option value="">全部状态</option><option value="ongoing">进行中</option><option value="upcoming">待开始</option><option value="finished">已结束</option>
        </select></div>}
        {exams.timedOut && <button onClick={exams.reload}>刷新判题</button>}
        {exams.error && <Status error={exams.error} retry={exams.reload}/>}
        {rows ? <Table headings={report ? ["考试", "考试时间", "得分", "操作"] : ["考试", "考试时间", "状态", "答题情况", "操作"]} empty={report ? "暂无成绩报告" : "暂无考试"}>
            {rows.map(exam => {
                const progress = exam.answerStates?.length ? examProgress(exam.answerStates) : null;
                const complete = progress?.tone === "full" || progress?.tone === "exhausted";
                return <tr key={exam.id}>
                <td>{exam.title}{exam.course && <span className="exam-course">{exam.course}</span>}</td>
                <td><Dates start={exam.startTime} end={exam.endTime}/></td>
                <td>{report ? exam.myBestScore + " / " + exam.maxScore :
                    <span className={"state " + (exam.studentStatus === "ongoing" ? "active" : "")}>{exam.studentFinished ? "已交卷" : examStates[exam.studentStatus]}</span>}</td>
                {!report && <td>{progress ? <span className={"state " + progress.tone}>{progress.label}</span> : "—"}</td>}
                <td><Link className={exam.studentStatus === "ongoing" && !report && !complete ? "primary button" : "button"}
                    to={"/exams/" + exam.id + (report ? "/report" : exam.studentStatus === "finished" ? "/result" : "/precheck")}>
                    {report ? "查看报告" : exam.studentStatus === "finished" ? "提交记录" : exam.studentStatus !== "ongoing" ? "查看安排" :
                        complete ? "查看详情" : exam.mySubmissions ? "继续考试" : "进入考试"}</Link></td>
            </tr>;
            })}
        </Table> : !exams.error && <Status/>}
    </>;
}

export function Precheck() {
    const id = Number(useParams<{ examId: string }>().examId);
    const exam = useResource(signal => fetchMyExam(id, signal), [id], 30000, data => data.problems.some(p => p.progress?.state === "judging"));
    const [notice, setNotice] = useState(false);
    const [online, setOnline] = useState(navigator.onLine);
    useEffect(() => {
        const update = () => setOnline(navigator.onLine);
        window.addEventListener("online", update);
        window.addEventListener("offline", update);
        return () => { window.removeEventListener("online", update); window.removeEventListener("offline", update); };
    }, []);
    const detail = exam.data;
    const ready = online && detail?.status === "ongoing" && !exam.error &&
        (!detail.endTime || Date.parse(detail.endTime) > Date.now());
    return <>
        <PageHead title={detail?.title || "考前自检"}><Link to="/exams">返回考试列表</Link></PageHead>
        {exam.timedOut && <button onClick={exam.reload}>刷新判题</button>}
        {exam.error && <Status error={exam.error} retry={exam.reload}/>}
        {detail ? <div className="exam-overview"><section className="sheet stack">
            <dl className="metadata">
                <div><dt>考试时间</dt><dd><Dates start={detail.startTime} end={detail.endTime}/></dd></div>
                <div><dt>考试状态</dt><dd>{examStates[detail.status]}</dd></div>
                <div><dt>网络连接</dt><dd>{online ? "已连接" : "离线"}</dd></div>
                <div><dt>计分方式</dt><dd>{scoringLabel(detail.scoringMode)}</dd></div>
                <div><dt>每题提交上限</dt><dd>{detail.submitLimit} 次</dd></div>
            </dl>
            <div className="actions">
                {ready ? <Link className="button primary" to={"/exams/" + id + "/workbench"}>打开工作台</Link> :
                    <button className="primary" disabled>打开工作台</button>}
                {detail.notice && <button onClick={() => setNotice(true)}>考试须知</button>}
            </div>
        </section>
        {detail.status === "ongoing" && detail.problems.some(p => p.progress) && <AnswerSummary detail={detail}/>}
        </div> : !exam.error && <Status/>}
        {notice && detail && <Modal title="考试须知" close={() => setNotice(false)}><DocumentText text={detail.notice}/></Modal>}
    </>;
}

export function SubmissionView({ submission }: { submission: SubmissionDetail }) {
    return <>
        <dl className="metadata"><div><dt>结果</dt><dd>{submissionLabel(submission).label}</dd></div>
            <div><dt>得分</dt><dd>{submission.status === "judged" && submission.verdict !== "system_error" ? submission.score ?? "—" : "—"}</dd></div></dl>
        {submission.compileOutput && <pre>{submission.compileOutput}</pre>}
        {submission.judgeError && <Status error={submission.judgeError}/>}
        {!!submission.cases?.length && <Table headings={["用例", "结果", "得分"]}>{submission.cases.map((test, index) => <tr key={index}>
            <td>{test.name}{test.outputExcerpt && <pre>{test.outputExcerpt}</pre>}{test.errorExcerpt && <pre>{test.errorExcerpt}</pre>}</td>
            <td>{verdictMeta(test.verdict).label}</td><td>{test.earnedPoints ?? "—"} / {test.maxPoints ?? "—"}</td>
        </tr>)}</Table>}
    </>;
}

export function Results() {
    const id = Number(useParams<{ examId: string }>().examId);
    const report = useLocation().pathname.endsWith("/report");
    const exam = useResource(signal => fetchMyExam(id, signal), [id]);
    const submissions = useResource(signal => fetchExamStatus(id, signal), [id], 0, data => data.submissions.some(s => isPending(s.status)));
    const [selected, setSelected] = useState<number>();
    const rows = submissions.data?.submissions;
    return <>
        <PageHead title={report ? "成绩报告" : "提交记录"}><Link to={report ? "/reports" : "/exams"}>返回列表</Link></PageHead>
        {exam.data && <h2>{exam.data.title}</h2>}
        {exam.error && <Status error={exam.error} retry={exam.reload}/>}
        {submissions.timedOut && <button onClick={submissions.reload}>刷新判题</button>}
        {submissions.error && <Status error={submissions.error} retry={submissions.reload}/>}
        {report && exam.data && rows && (exam.data.status !== "finished" ? <Status>成绩报告在考试结束后开放</Status> :
            <section className="section"><h3>分项得分</h3>
                <Table headings={["题目", "得分", "满分", "状态"]}>{exam.data.problems.map(problem => <tr key={problem.problemId}>
                    <td>{problem.title}</td><td>{submissions.data?.answers[problem.problemId]?.score ?? "—"}</td><td>{problem.score}</td>
                    <td>{answerLabels[submissions.data?.answers[problem.problemId]?.state || "unsubmitted"]}</td>
                </tr>)}</Table>
            </section>)}
        {(rows && (!report || exam.data?.status === "finished")) && <section className="section">
            {report && <h3>提交记录</h3>}
            <Table headings={["题目", "提交时间", "结果", "得分", ""]}>{rows.map(item => <tr key={item.id}>
                <td>{item.problemTitle}</td><td>{formatDateTime(item.created)}</td><td>{submissionLabel(item).label}</td>
                <td>{item.status === "judged" && item.verdict !== "system_error" ? item.score ?? "—" : "—"}</td><td><button onClick={() => setSelected(item.id)}>详情</button></td>
            </tr>)}</Table>
        </section>}
        {!rows && !submissions.error && <Status/>}
        {selected !== undefined && <ResultDialog state={rows?.find(s => s.id === selected)?.status} key={selected} id={selected} close={() => setSelected(undefined)}/>}
    </>;
}

function ResultDialog({ id, close, state }: { state?: string; id: number; close: () => void }) {
    const result = useResource(signal => fetchSubmission(id, signal), [id, state]);
    return <Modal title="提交详情" close={close}>
        {result.error && <Status error={result.error} retry={result.reload}/>}
        {result.data ? <SubmissionView submission={result.data}/> : !result.error && <Status/>}
    </Modal>;
}
