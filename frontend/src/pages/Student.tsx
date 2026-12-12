import React, { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { fetchMyExam, fetchMyExams, fetchMyExamSubmissions, fetchSubmission, SubmissionDetail } from "../api/client";
import { formatDateTime } from "../api/format";
import { isPending, submissionLabel, verdictMeta } from "../api/judge";
import { Dates, examStates, Modal, PageHead, Status, Table, useResource } from "../ui";
import { DocumentText } from "../workspace/DocumentText";

export function ExamList() {
    const report = useLocation().pathname === "/reports";
    const exams = useResource(fetchMyExams, [], report ? 0 : 30000);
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
        {exams.error && <Status error={exams.error} retry={exams.reload}/>}
        {rows ? <Table headings={["考试", "考试时间", report ? "得分" : "状态", "操作"]} empty={report ? "暂无成绩报告" : "暂无考试"}>
            {rows.map(exam => <tr key={exam.id}>
                <td>{exam.title}{exam.course && <span className="exam-course">{exam.course}</span>}</td>
                <td><Dates start={exam.startTime} end={exam.endTime}/></td>
                <td>{report ? exam.myBestScore + " / " + exam.maxScore :
                    <span className={"state " + (exam.studentStatus === "ongoing" ? "active" : "")}>{examStates[exam.studentStatus]}</span>}</td>
                <td><Link className={exam.studentStatus === "ongoing" && !report ? "primary button" : "button"}
                    to={"/exams/" + exam.id + (report ? "/report" : exam.studentStatus === "finished" ? "/result" : "/precheck")}>
                    {report ? "查看报告" : exam.studentStatus === "finished" ? "提交记录" : exam.studentStatus === "ongoing" ? "进入考试" : "查看安排"}</Link></td>
            </tr>)}
        </Table> : !exams.error && <Status/>}
    </>;
}

export function Precheck() {
    const id = Number(useParams<{ examId: string }>().examId);
    const exam = useResource(() => fetchMyExam(id), [id], 15000);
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
        {exam.error && <Status error={exam.error} retry={exam.reload}/>}
        {detail ? <section className="sheet stack">
            <dl className="metadata">
                <div><dt>考试时间</dt><dd><Dates start={detail.startTime} end={detail.endTime}/></dd></div>
                <div><dt>考试状态</dt><dd>{examStates[detail.status]}</dd></div>
                <div><dt>网络连接</dt><dd>{online ? "已连接" : "离线"}</dd></div>
                <div><dt>每题提交上限</dt><dd>{detail.submitLimit} 次</dd></div>
            </dl>
            <div className="actions">
                {ready ? <Link className="button primary" to={"/exams/" + id + "/workbench"}>打开工作台</Link> :
                    <button className="primary" disabled>打开工作台</button>}
                {detail.notice && <button onClick={() => setNotice(true)}>考试须知</button>}
            </div>
        </section> : !exam.error && <Status/>}
        {notice && detail && <Modal title="考试须知" close={() => setNotice(false)}><DocumentText text={detail.notice}/></Modal>}
    </>;
}

export function SubmissionView({ submission }: { submission: SubmissionDetail }) {
    return <>
        <dl className="metadata"><div><dt>结果</dt><dd>{submissionLabel(submission).label}</dd></div>
            <div><dt>得分</dt><dd>{submission.score ?? "—"}</dd></div></dl>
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
    const exam = useResource(() => fetchMyExam(id), [id]);
    const submissions = useResource(() => fetchMyExamSubmissions(id), [id], 5000);
    const [selected, setSelected] = useState<number>();
    const rows = submissions.data?.submissions;
    const best = (problemId: number) => Math.max(0, ...(rows || []).filter(item => item.problemId === problemId && !isPending(item.status)).map(item => item.score ?? 0));
    return <>
        <PageHead title={report ? "成绩报告" : "提交记录"}><Link to={report ? "/reports" : "/exams"}>返回列表</Link></PageHead>
        {exam.data && <h2>{exam.data.title}</h2>}
        {exam.error && <Status error={exam.error} retry={exam.reload}/>}
        {submissions.error && <Status error={submissions.error} retry={submissions.reload}/>}
        {report && exam.data && rows && (exam.data.status !== "finished" ? <Status>成绩报告在考试结束后开放</Status> :
            <section className="section"><h3>分项得分</h3>
                <Table headings={["题目", "得分", "满分"]}>{exam.data.problems.map(problem => <tr key={problem.problemId}>
                    <td>{problem.title}</td><td>{best(problem.problemId)}</td><td>{problem.score}</td>
                </tr>)}</Table>
            </section>)}
        {(rows && (!report || exam.data?.status === "finished")) && <section className="section">
            {report && <h3>提交记录</h3>}
            <Table headings={["题目", "提交时间", "结果", "得分", ""]}>{rows.map(item => <tr key={item.id}>
                <td>{item.problemTitle}</td><td>{formatDateTime(item.created)}</td><td>{submissionLabel(item).label}</td>
                <td>{item.score ?? "—"}</td><td><button onClick={() => setSelected(item.id)}>详情</button></td>
            </tr>)}</Table>
        </section>}
        {!rows && !submissions.error && <Status/>}
        {selected !== undefined && <ResultDialog key={selected} id={selected} close={() => setSelected(undefined)}/>}
    </>;
}

function ResultDialog({ id, close }: { id: number; close: () => void }) {
    const result = useResource(() => fetchSubmission(id), [id], 3000);
    return <Modal title="提交详情" close={close}>
        {result.error && <Status error={result.error} retry={result.reload}/>}
        {result.data ? <SubmissionView submission={result.data}/> : !result.error && <Status/>}
    </Modal>;
}
