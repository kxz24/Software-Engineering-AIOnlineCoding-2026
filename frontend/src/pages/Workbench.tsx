import React, { useContext, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
    fetchMyExam, fetchMyProblemSubmissions, fetchSubmission, StudentExamDetail, StudentProblem, submitCode,
} from "../api/client";
import { BundleMaterials } from "../components/BundleMaterials";
import { SampleRun } from "../workspace/SampleRun";
import { useBundleWorkspace } from "../components/useBundleWorkspace";
import { fetchAgentWorkspace } from "../api/agent";
import { formatCountdown, formatDateTime, secondsUntil } from "../api/format";
import { isPending, submissionLabel } from "../api/judge";
import { Field, Modal, Status, Table, useAction, useResource, UserContext, value } from "../ui";
import { DocumentText, Samples } from "../workspace/DocumentText";
import { FileTree } from "../workspace/FileTree";
import { Editor } from "../workspace/Editor";
import { Layout } from "../workspace/Layout";
import { Terminal } from "../workspace/Terminal";
import { Assistant } from "../workspace/Assistant";
import { SubmissionView } from "./Student";
import "../styles/workbench.css";

const extensions: Record<string, string> = { python: "py", cpp: "cpp", c: "c", java: "java" };
const languages: Record<string, string> = { py: "python", cpp: "cpp", hpp: "cpp", c: "c", h: "c", java: "java", md: "markdown", json: "json", js: "javascript", ts: "typescript", sh: "shell", html: "html", css: "css" };
type Contents = Record<string, string>;

function readDraft(key: string): Contents {
    try {
        const saved = JSON.parse(localStorage.getItem(key) || "{}");
        return Object.fromEntries(Object.entries(saved || {}).filter(([, text]) => typeof text === "string")) as Contents;
    } catch { return {}; }
}

export function Workbench() {
    const { examId } = useParams<{ examId: string }>();
    const id = Number(examId);
    const exam = useResource(() => fetchMyExam(id), [id]);
    const user = useContext(UserContext);
    if (exam.error) return <main className="page"><Link to="/exams">返回考试列表</Link><Status error={exam.error} retry={exam.reload}/></main>;
    if (!exam.data || exam.data.id !== id) return <main className="page"><Status/></main>;
    if (exam.data.status === "upcoming") return <main className="page"><Status>考试尚未开始</Status><Link to={"/exams/" + id + "/precheck"}>返回考前自检</Link></main>;
    return <ExamWorkspace key={id + "/" + user?.id} exam={exam.data} account={user!.id}/>;
}

function ExamWorkspace({ exam, account }: { exam: StudentExamDetail; account: number }) {
    const [selected, setSelected] = useState(exam.problems[0]?.problemId);
    const [notice, setNotice] = useState(false);
    const [remainingTime, setRemainingTime] = useState(() => secondsUntil(exam.endTime));
    const [confirmation, setConfirmation] = useState(false);
    const problem = exam.problems.find(item => item.problemId === selected);
    const finished = exam.status === "finished" || remainingTime <= 0;
    useEffect(() => {
        const timer = window.setInterval(() => setRemainingTime(secondsUntil(exam.endTime)), 1000);
        return () => clearInterval(timer);
    }, [exam.endTime]);
    return <main className="workbench">
        <header className="work-bar">
            <Link to="/exams" className="work-back" aria-label="返回考试列表">‹</Link>
            <h1>{exam.title}</h1>
            {exam.notice && <button className="text-button" onClick={() => setNotice(true)}>考试须知</button>}
            {!finished && <Link to={"/exams/" + exam.id + "/precheck"}>答题情况</Link>}
            <Link to={"/exams/" + exam.id + "/result"}>提交记录</Link>
            <time>{finished ? "考试已结束" : "剩余 " + formatCountdown(remainingTime)}</time>
            <button className="primary" onClick={() => setConfirmation(true)} disabled={finished || !problem}>提交本题</button>
        </header>
        {problem ? <ProblemWorkspace key={problem.problemId} exam={exam} problem={problem} account={account} finished={finished}
            select={setSelected} closeSubmit={() => setConfirmation(false)} submitOpen={confirmation}/> : <Status>本场考试暂无题目</Status>}
        {notice && <Modal title="考试须知" close={() => setNotice(false)}><DocumentText text={exam.notice}/></Modal>}
    </main>;
}

function ProblemWorkspace({ exam, problem, account, finished, select, closeSubmit, submitOpen }: {
    exam: StudentExamDetail; problem: StudentProblem; account: number; finished: boolean;
    select: (id: number) => void; closeSubmit: () => void; submitOpen: boolean;
}) {
    const id = problem.problemId;
    const bundle = problem.publicFiles !== undefined && problem.publicFiles !== null;
    const agentPrefix = bundle ? "p" + id + "/" : "";
    const submissions = useResource(() => fetchMyProblemSubmissions(exam.id, id), [exam.id, id]);
    const base = "main." + (extensions[problem.language] || "txt");
    const key = "draft:" + account + ":" + exam.id + ":" + id;
    const [draft] = useState(() => readDraft(key));
    const project = useBundleWorkspace(exam.id, bundle ? id : 0, key, finished, problem.publicFiles, draft);
    const [local, setLocal] = useState<Contents>(() => ({ [base]: problem.starterCode, ...draft }));
    const [file, setFile] = useState("");
    const [newFileOpen, setNewFileOpen] = useState(false);
    const [status, setStatus] = useState("");
    const [tab, setTab] = useState<"terminal" | "results">("terminal");
    const [resultId, setResultId] = useState<number>();
    const result = useResource(() => resultId ? fetchSubmission(resultId) : Promise.resolve(undefined), [resultId], resultId ? 3500 : 0);
    const saveAction = useAction();
    const submitAction = useAction();
    const newFile = useAction();
    const [confirmed, setConfirmed] = useState<{ id: number; remaining: number }>();
    const contents = bundle ? project.files : local;
    const currentFiles = useRef(contents);
    currentFiles.current = contents;
    const paths = Object.keys(contents).sort();
    const active = file && Object.prototype.hasOwnProperty.call(contents, file) ? file : paths[0] || base;
    const records = submissions.data?.submissions;
    const used = records?.filter(item => item.status !== "failed" && item.verdict !== "system_error").length;
    const remaining = confirmed && !records?.some(item => item.id === confirmed.id)
        ? confirmed.remaining : used === undefined ? undefined : Math.max(0, exam.submitLimit - used);
    useEffect(() => {
        if (!records?.some(item => isPending(item.status))) return;
        const timer = window.setTimeout(submissions.reload, 3500);
        return () => window.clearTimeout(timer);
    }, [records, submissions.reload]);

    function edit(text: string) {
        if (finished) return;
        const next = { ...currentFiles.current, [active]: text };
        currentFiles.current = next;
        if (bundle) return project.update(next);
        setLocal(next);
        try { localStorage.setItem(key, JSON.stringify(next)); setStatus("已保存"); }
        catch { setStatus("草稿保存失败"); }
    }

    async function terminalSource() {
        return bundle ? project.snapshot() : currentFiles.current[active] || "";
    }

    async function submit() {
        if (finished) throw new Error("考试已结束");
        const response = await submitCode(exam.id, id, await terminalSource(), problem.language);
        setConfirmed({ id: response.submission.id, remaining: response.remaining });
        setResultId(response.submission.id);
        setTab("results");
        submissions.reload();
        closeSubmit();
    }

    async function syncAgent() {
        if (bundle) return project.refresh();
        const data = await fetchAgentWorkspace(exam.id, id);
        const incoming = data.files.find(item => item.path === active) || data.files[0];
        if (incoming) edit(incoming.content);
    }

    function switchProblem(problemId: number) {
        if (problemId === id) return;
        saveAction.run(async () => {
            if (bundle && project.ready && !finished) await project.snapshot();
            select(problemId);
        });
    }

    function saveShortcut(event: React.KeyboardEvent) {
        if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s" || finished) return;
        event.preventDefault();
        if (bundle) saveAction.run(project.snapshot);
    }
    return <>
        <Layout resultId={resultId} files={<section className="work-panel file-panel" aria-label="文件工作区">
            <header className="panel-title"><h2>工作区</h2>{project.ready && problem.bundleOptions?.allowNewFiles && !finished &&
                <button className="text-button" onClick={() => setNewFileOpen(true)}>新建文件</button>}</header>
            <div className="panel-scroll">
                <ul className="file-list">{exam.problems.map(item => <li key={item.problemId}><button
                    aria-current={item.problemId === id ? "true" : undefined} disabled={saveAction.busy} onClick={() => switchProblem(item.problemId)}>
                    {item.order}. {item.title}</button></li>)}</ul>
                <FileTree key={id} paths={paths} active={active} select={setFile}/>
                {saveAction.feedback}
            </div>
        </section>}
        statement={<section className="work-panel" aria-label="题面">
            <header className="panel-title"><h2>题面</h2><span>{problem.score} 分</span></header>
            <div className="panel-scroll statement">
                <h3>{problem.title}</h3>
                <DocumentText text={problem.description}/>
                {!!problem.samples.length && <details><summary>公开样例</summary><Samples samples={problem.samples}/></details>}
                {bundle && <BundleMaterials exam={exam.id} problem={problem}/>}
            </div>
        </section>}
        editor={<section className="work-panel" aria-label="代码编辑区" onKeyDownCapture={saveShortcut}>
            <header className="panel-title editor-title"><h2 title={active}>{active}</h2>
                <div className="actions">
                    <span role="status">{bundle ? project.status : status}</span>
                    {bundle && <button disabled={finished || saveAction.busy || !project.ready}
                        className="text-button" onClick={() => saveAction.run(project.snapshot)}>保存</button>}
                </div>
            </header>
            {project.error && <button onClick={project.recover}>重新加载工作区</button>}
            {saveAction.feedback}
            {bundle && !project.ready ? <Status/> :
                <div className="code-area"><Editor filename={active} language={languages[active.split(".").pop() || ""] || problem.language}
                    text={contents[active] || ""} onChange={edit} readOnly={finished || submitOpen || !paths.length}/></div>}
        </section>}
        assistant={exam.aiMode === "closed" ? <section className="work-panel"><header className="panel-title"><h2>助教</h2></header><Status>本场考试未启用助教</Status></section> :
            <Assistant exam={exam.id} problem={id} disabled={finished || (bundle && !project.ready)} sync={syncAgent} context={async () => ({
                activeFile: agentPrefix + active, code: contents[active] || "",
                ...(bundle ? await project.snapshot() : {}),
            })}/>}
        output={<section className="work-panel output-panel">
            <header className="panel-title output-tabs" aria-label="底部面板">
                <button aria-pressed={tab === "terminal"} onClick={() => setTab("terminal")}>终端</button>
                <button aria-pressed={tab === "results"} onClick={() => setTab("results")}>运行结果</button>
            </header>
            <div className="output-body" hidden={tab !== "terminal"}>
                <Terminal endpoint={"/api/v1/my/exams/" + exam.id + "/problems/" + id + "/terminal"} source={terminalSource} disabled={finished}/>
            </div>
            <div className="output-body panel-scroll" hidden={tab !== "results"}>
                {(!bundle || problem.bundleOptions?.publicTests) && <SampleRun examId={exam.id} problem={problem}
                    code={bundle ? JSON.stringify(contents) : contents[active] || ""} prepareSource={bundle ? project.snapshot : undefined}
                    finished={finished || (bundle && !project.ready)}/>}
                {result.error && <Status error={result.error} retry={result.reload}/>}
                {result.data && result.data.id === resultId && <SubmissionView submission={result.data}/>}
                {submissions.error && <Status error={submissions.error} retry={submissions.reload}/>}
                <Table headings={["提交时间", "结果", ""]} empty="暂无提交">
                    {(submissions.data?.submissions || []).map(item => <tr key={item.id}>
                        <td>{formatDateTime(item.created)}</td><td>{submissionLabel(item).label}</td><td><button onClick={() => setResultId(item.id)}>查看</button></td>
                    </tr>)}
                </Table>
            </div>
        </section>}/>
        {newFileOpen && <Modal title="新建文件" close={() => setNewFileOpen(false)}>
            <form className="form" onSubmit={event => {
                event.preventDefault();
                const path = value(event.currentTarget, "path").trim();
                newFile.run(async () => {
                    if (!path || path.split("/").some(part => !part || part === "." || part === "..") || /[\\:]/.test(path)) {
                        throw new Error("请输入相对于工作区的文件路径");
                    }
                    if (paths.some(name => name.toLowerCase() === path.toLowerCase())) throw new Error("文件已存在");
                    project.update({ ...contents, [path]: "" }, true);
                    setFile(path); setNewFileOpen(false);
                });
            }}><Field label="文件路径"><input name="path" maxLength={128} required/></Field>{newFile.feedback}
                <button className="primary" disabled={newFile.busy}>创建文件</button>
            </form>
        </Modal>}
        {submitOpen && <Modal title="提交本题" close={closeSubmit}>
            <p>{problem.title}{remaining === undefined ? "" : " · 剩余 " + remaining + " 次"}</p>
            {submissions.error && <Status error={submissions.error} retry={submissions.reload}/>}
            {submitAction.feedback}
            <div className="actions"><button className="primary" disabled={finished || submitAction.busy || remaining === 0}
                onClick={() => submitAction.run(submit)}>确认提交</button><button onClick={closeSubmit}>取消</button></div>
        </Modal>}
    </>;
}
