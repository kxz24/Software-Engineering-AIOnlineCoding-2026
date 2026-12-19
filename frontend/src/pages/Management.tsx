import React, { useState } from "react";
import { Link, useHistory, useLocation, useParams } from "react-router-dom";
import {
    createExam, deleteExam, downloadProjectArchive, examAction, ExamDetail, fetchExam, fetchExams, fetchExamSubmissions,
    fetchProblems, fetchSubmission, setExamCandidates, setExamProblems, updateExam,
} from "../api/client";
import { fetchAgentExamSessions, fetchAgentTranscript } from "../api/agent";
import { formatDateTime, toInputValue } from "../api/format";
import { isPending, submissionLabel } from "../api/judge";
import { Dates, examStates, Field, Modal, PageHead, Status, Table, useAction, useResource, value } from "../ui";
import { DocumentText } from "../workspace/DocumentText";
import { SubmissionView } from "./Student";

const endPath = (id: number, path: string) => "/manage/" + id + "/" + path;

export function Exams() {
    const [filter, setFilter] = useState("");
    const [search, setSearch] = useState("");
    const list = useResource(() => fetchExams(), []);
    const rows = list.data?.exams.filter(exam => (!filter || exam.status === filter) &&
        (exam.title + " " + exam.course).toLowerCase().includes(search.trim().toLowerCase()));
    return <>
        <PageHead title="考试管理"><Link className="button primary" to="/manage/new">创建考试</Link></PageHead>
        <div className="actions filters">
            <input type="search" placeholder="搜索考试" aria-label="搜索考试" value={search} onChange={event => setSearch(event.target.value)}/>
            <select aria-label="发布状态" value={filter} onChange={event => setFilter(event.target.value)}>
                <option value="">全部状态</option><option value="draft">草稿</option><option value="published">已发布</option><option value="archived">已归档</option>
            </select>
        </div>
        {list.error && <Status error={list.error} retry={list.reload}/>}
        {rows ? <Table headings={["考试", "考试时间", "状态", "题目", "考生", "操作"]}>
            {rows.map(exam => <tr key={exam.id}><td><Link to={endPath(exam.id, "edit")}>{exam.title}</Link>
                {exam.course && <span className="exam-course">{exam.course}</span>}</td>
                <td><Dates start={exam.startTime} end={exam.endTime}/></td><td>{examStates[exam.status]}</td><td>{exam.problemCount}</td>
                <td>{exam.openToAll ? "全体学生" : exam.candidateCount}</td>
                <td><div className="actions"><Link to={endPath(exam.id, "problems")}>组卷</Link>
                    {exam.status !== "draft" && <Link to={endPath(exam.id, "proctor")}>监考</Link>}
                    {exam.status !== "draft" && <Link to={endPath(exam.id, "reviews")}>考生结算</Link>}</div></td>
            </tr>)}
        </Table> : !list.error && <Status/>}
    </>;
}

type ExamOperation = "publish" | "withdraw" | "archive" | "delete";
const operationNames = { publish: "发布考试", withdraw: "撤回考试", archive: "归档考试", delete: "删除考试" };

export function ExamManage() {
    const id = Number(useParams<{ examId?: string }>().examId || 0);
    const resource = useResource(() => id ? fetchExam(id) : Promise.resolve(undefined), [id]);
    const history = useHistory();
    const location = useLocation();
    const problems = location.pathname.endsWith("/problems");
    const candidates = location.hash === "#candidates";
    const action = useAction();
    const [operation, setOperation] = useState<ExamOperation>();
    const exam = resource.data?.id === id ? resource.data : undefined;
    const operations: ExamOperation[] = exam?.status === "draft" ? ["publish", "delete"] : exam?.status === "published" ? ["withdraw", "archive"] : [];
    return <>
        <PageHead title={id ? exam?.title || "考试配置" : "创建考试"}>
            {operations.map(item => <button key={item} className={item === "publish" ? "primary" : item === "delete" ? "danger" : ""}
                onClick={() => setOperation(item)}>{operationNames[item]}</button>)}
            <Link to="/manage">返回考试管理</Link>
        </PageHead>
        {resource.error && <Status error={resource.error} retry={resource.reload}/>}
        {exam && <nav className="subnav" aria-label="考试配置">
            <Link to={endPath(id, "edit")} aria-current={!problems && !candidates ? "page" : undefined}>基本信息</Link>
            <Link to={endPath(id, "problems")} aria-current={problems ? "page" : undefined}>题目</Link>
            <Link to={endPath(id, "edit") + "#candidates"} aria-current={candidates ? "page" : undefined}>考生名单</Link>
        </nav>}
        {!id || exam ? problems && exam ? <ProblemSelection key={id} exam={exam} done={resource.reload}/> :
            candidates && exam ? <Candidates key={id} exam={exam} done={resource.reload}/> :
                <ExamForm key={id} exam={exam} saved={next => {
                    if (id) resource.reload(); else history.replace(endPath(next.id, "problems"));
                }}/> : !resource.error && <Status/>}
        {operation && exam && <Modal title={operationNames[operation]} close={() => setOperation(undefined)}>
            <p>{exam.title}</p>{action.feedback}
            <button className="primary" disabled={action.busy} onClick={() => action.run(async () => {
                if (operation === "delete") { await deleteExam(id); history.replace("/manage"); }
                else { await examAction(id, operation); setOperation(undefined); resource.reload(); }
            })}>确认{operationNames[operation]}</button>
        </Modal>}
    </>;
}

function ExamForm({ exam, saved }: { exam?: ExamDetail; saved: (exam: ExamDetail) => void }) {
    const action = useAction();
    return <form className="form sheet" onSubmit={event => {
        event.preventDefault();
        const form = event.currentTarget;
        const start = value(form, "startTime");
        const end = value(form, "endTime");
        const payload = {
            scoringMode: value(form, "scoringMode"),
            title: value(form, "title").trim(), course: value(form, "course"), description: value(form, "description"), notice: value(form, "notice"),
            startTime: start ? new Date(start).toISOString() : "", endTime: end ? new Date(end).toISOString() : "",
            durationMinutes: Number(value(form, "durationMinutes")), submitLimit: Number(value(form, "submitLimit")), aiMode: value(form, "aiMode"),
        };
        action.run(async () => saved(await (exam ? updateExam(exam.id, payload) : createExam(payload))), "已保存");
    }}>
        <div className="field-grid"><Field label="考试名称"><input name="title" required maxLength={128} defaultValue={exam?.title}/></Field>
            <Field label="课程"><input name="course" maxLength={64} defaultValue={exam?.course}/></Field></div>
        <div className="field-grid"><Field label="开始时间"><input type="datetime-local" name="startTime" defaultValue={toInputValue(exam?.startTime)}/></Field>
            <Field label="结束时间"><input type="datetime-local" name="endTime" defaultValue={toInputValue(exam?.endTime)}/></Field>
            <Field label="考试时长（分钟）"><input type="number" name="durationMinutes" min={1} max={1440} defaultValue={exam?.durationMinutes || 90} required/></Field>
            <Field label="每题提交次数"><input type="number" name="submitLimit" min={1} max={99} defaultValue={exam?.submitLimit || 3} required/></Field></div>
        <Field label="计分方式"><select name="scoringMode" defaultValue={exam?.scoringMode || "highest"}>
            <option value="highest">最高分</option><option value="last">最后一次有效提交</option></select></Field>
        <Field label="助教策略"><select name="aiMode" defaultValue={exam?.aiMode || "limited"}>
            <option value="limited">受限</option><option value="open">开放</option><option value="closed">关闭</option></select></Field>
        <Field label="考试说明"><textarea name="description" defaultValue={exam?.description}/></Field>
        <Field label="考试须知"><textarea name="notice" defaultValue={exam?.notice}/></Field>
        {action.feedback}<button className="primary" disabled={action.busy}>{exam ? "保存考试" : "创建并组卷"}</button>
    </form>;
}

function ProblemSelection({ exam, done }: { exam: ExamDetail; done: () => void }) {
    const [items, setItems] = useState(() => exam.problems.map(item => ({ problemId: item.problemId, title: item.title, score: item.score })));
    const [choice, setChoice] = useState("");
    const bank = useResource(() => fetchProblems(), []);
    const action = useAction();
    function move(index: number, direction: number) {
        const next = [...items];
        [next[index], next[index + direction]] = [next[index + direction], next[index]];
        setItems(next);
    }
    return <section className="stack">
        <div className="actions">
            <select aria-label="从题库选择题目" value={choice} onChange={event => setChoice(event.target.value)}>
                <option value="">选择题目</option>{bank.data?.problems.filter(item => !items.some(entry => entry.problemId === item.id))
                    .map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select><button disabled={!choice} onClick={() => {
                const item = bank.data?.problems.find(entry => entry.id === Number(choice));
                if (item) { setItems([...items, { problemId: item.id, title: item.title, score: 100 }]); setChoice(""); }
            }}>加入试卷</button>
        </div>
        {bank.error && <Status error={bank.error} retry={bank.reload}/>}
        <Table headings={["题序", "题目", "分值", "操作"]} empty="尚未选题">
            {items.map((item, index) => <tr key={item.problemId}><td>{index + 1}</td><td>{item.title}</td>
                <td><input type="number" aria-label={item.title + "分值"} min={1} max={1000} value={item.score} onChange={event => {
                    const score = Number(event.target.value);
                    setItems(items.map(entry => entry.problemId === item.problemId ? { ...entry, score } : entry));
                }}/></td><td><div className="actions"><button disabled={!index} onClick={() => move(index, -1)}>上移</button>
                    <button disabled={index === items.length - 1} onClick={() => move(index, 1)}>下移</button>
                    <button onClick={() => setItems(items.filter(entry => entry.problemId !== item.problemId))}>移除</button></div></td></tr>)}
        </Table>
        {action.feedback}<div><button className="primary" disabled={action.busy} onClick={() => action.run(async () => {
            await setExamProblems(exam.id, items.map(({ problemId, score }) => ({ problemId, score }))); done();
        }, "题目已保存")}>保存题目</button></div>
    </section>;
}

function Candidates({ exam, done }: { exam: ExamDetail; done: () => void }) {
    const [all, setAll] = useState(exam.openToAll);
    const [entries, setEntries] = useState(exam.candidates.join("\n"));
    const action = useAction();
    return <form className="form sheet" onSubmit={event => {
        event.preventDefault();
        action.run(async () => {
            const usernames = Array.from(new Set(entries.trim().split(/[\s,，]+/).filter(Boolean)));
            if (!all && !usernames.length) throw new Error("请填写考生账号，或选择全体学生。");
            await setExamCandidates(exam.id, all ? [] : usernames); done();
        }, "名单已保存");
    }}>
        <label className="check"><input type="checkbox" checked={all} onChange={event => setAll(event.target.checked)}/>全体学生</label>
        {!all && <Field label="考生账号（每行一个）"><textarea value={entries} onChange={event => setEntries(event.target.value)} required/></Field>}
        {action.feedback}<button className="primary" disabled={action.busy}>保存名单</button>
    </form>;
}

export function Monitor() {
    const id = Number(useParams<{ examId?: string }>().examId || 0);
    return id ? <MonitorExam key={id} id={id}/> : <MonitorList/>;
}

function MonitorList() {
    const exams = useResource(() => fetchExams(), []);
    return <><PageHead title="监考"/>
        {exams.data ? <Table headings={["考试", "时间", "状态", ""]}>
            {exams.data.exams.filter(exam => exam.status !== "draft").map(exam => <tr key={exam.id}><td>{exam.title}</td>
                <td><Dates start={exam.startTime} end={exam.endTime}/></td><td>{examStates[exam.studentStatus]}</td>
                <td><Link to={endPath(exam.id, "proctor")}>查看考生</Link></td></tr>)}
        </Table> : <Status error={exams.error} retry={exams.reload}/>}
    </>;
}

function MonitorExam({ id }: { id: number }) {
    const exam = useResource(() => fetchExam(id), [id], 15000);
    const activity = useResource(() => fetchExamSubmissions(id), [id], 30000, data => data.submissions.some(s => isPending(s.status)));
    const [filter, setFilter] = useState("");
    const [keyword, setKeyword] = useState("");
    const [submission, setSubmission] = useState<number>();
    const [agentOpen, setAgentOpen] = useState(false);
    const rows = activity.data?.submissions || [];
    const byUser = new Map<string, typeof rows>();
    exam.data?.candidates.forEach(username => byUser.set(username, []));
    rows.forEach(item => {
        const existing = byUser.get(item.username);
        if (existing) existing.push(item); else byUser.set(item.username, [item]);
    });
    const count = Array.from(byUser.values()).filter(items => items.length > 0).length;
    const people = Array.from(byUser.entries()).filter(([name, items]) =>
        (!filter || (filter === "submitted") === !!items.length) &&
        (name + " " + (items[0]?.nickname || "")).toLowerCase().includes(keyword.toLowerCase().trim()));
    return <>
        <PageHead title={exam.data?.title || "监考"}><button onClick={() => setAgentOpen(true)}>助教记录</button><Link to="/manage/proctor">返回监考列表</Link></PageHead>
        {exam.error && <Status error={exam.error} retry={exam.reload}/>}
        {activity.timedOut && <button onClick={activity.reload}>刷新判题</button>}
        {activity.error && <Status error={activity.error} retry={activity.reload}/>}
        {exam.data && activity.data ? <>
            <div className="metrics"><span>考生<strong>{exam.data.candidateCount}</strong></span>
                <span>已提交<strong>{count}</strong></span><span>尚未提交<strong>{Math.max(0, exam.data.candidateCount - count)}</strong></span>
                <span>提交次数<strong>{activity.data.total}</strong></span></div>
            <div className="monitor-grid">
                <section><h2>考生状态</h2><div className="actions filters">
                    <input type="search" aria-label="搜索考生" placeholder="搜索考生" value={keyword} onChange={event => setKeyword(event.target.value)}/>
                    <select aria-label="提交状态" value={filter} onChange={event => setFilter(event.target.value)}>
                        <option value="">全部状态</option><option value="submitted">已提交</option><option value="waiting">尚未提交</option>
                    </select>
                </div>
                    <Table headings={["考生", "状态", "已交题目", "最近提交"]} empty={exam.data.openToAll && filter !== "submitted" ?
                        "全体学生场次仅显示有提交记录的考生" : "暂无匹配考生"}>
                        {people.map(([name, items]) => <tr key={name}>
                            <td>{items[0]?.nickname || name}{items[0]?.nickname && <span className="exam-course">{name}</span>}</td>
                            <td>{items.length ? "已提交" : "尚未提交"}</td>
                            <td>{new Set(items.map(item => item.problemId)).size} / {exam.data?.problemCount}</td>
                            <td>{items[0] ? <button className="text-button" onClick={() => setSubmission(items[0].id)}>{formatDateTime(items[0].created)}</button> : "—"}</td>
                        </tr>)}
                    </Table>
                </section>
                <section className="monitor-activity"><h2>提交动态</h2>
                    <ul className="record-list">{rows.slice(0, 40).map(item => <li key={item.id}>
                        <button className="text-button" onClick={() => setSubmission(item.id)}>{item.nickname || item.username}，{item.problemTitle}</button>
                        <p>{submissionLabel(item).label}，本题计分 {item.countedScore ?? "—"}，{formatDateTime(item.created)}</p>
                    </li>)}</ul>
                    {!rows.length && <Status>暂无提交</Status>}
                </section>
            </div>
        </> : !(exam.error || activity.error) && <Status/>}
        {submission !== undefined && <StaffSubmission state={rows.find(row => row.id === submission)?.status} key={submission} id={submission} close={() => setSubmission(undefined)}/>}
        {agentOpen && <AgentRecords id={id} close={() => setAgentOpen(false)}/>}
    </>;
}

function StaffSubmission({ id, close, state }: { state?: string; id: number; close: () => void }) {
    const result = useResource(signal => fetchSubmission(id, signal), [id, state]);
    const action = useAction();
    return <Modal title="提交详情" close={close}>
        {result.error && <Status error={result.error} retry={result.reload}/>}
        {result.data ? <><SubmissionView submission={result.data}/>
            {result.data.hasProject ? <button disabled={action.busy} onClick={() => action.run(() => downloadProjectArchive(id))}>下载工程</button> :
                result.data.code && <pre>{result.data.code}</pre>}{action.feedback}
        </> : !result.error && <Status/>}
    </Modal>;
}

function AgentRecords({ id, close }: { id: number; close: () => void }) {
    const sessions = useResource(() => fetchAgentExamSessions(id), [id]);
    const [session, setSession] = useState<number>();
    const transcript = useResource(() => session ? fetchAgentTranscript(session) : Promise.resolve(undefined), [session]);
    return <Modal title="助教记录" close={close}>
        {sessions.error && <Status error={sessions.error} retry={sessions.reload}/>}
        {sessions.data && <Table headings={["考生", "题目", "消息", ""]}>{sessions.data.sessions.map(item => <tr key={item.sessionId}>
            <td>{item.nickname || item.student}</td><td>{item.problemTitle}</td><td>{item.messageCount}</td>
            <td><button onClick={() => setSession(item.sessionId)}>查看</button></td></tr>)}
        </Table>}
        {transcript.error && <Status error={transcript.error} retry={transcript.reload}/>}
        {transcript.data?.session.id === session && transcript.data && <ul className="record-list">{transcript.data.messages.filter(message => message.role === "assistant" || message.role === "user")
            .map(message => <li key={message.seq}><strong>{message.role === "user" ? "考生" : "助教"}</strong><DocumentText text={message.content}/></li>)}</ul>}
    </Modal>;
}
