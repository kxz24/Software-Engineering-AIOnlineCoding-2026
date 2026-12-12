import React, { useContext, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
    downloadProjectAsset, fetchMyExam, fetchMyProblemSubmissions, fetchProjectWorkspace, fetchSubmission, ProjectWorkspace,
    saveProjectWorkspace, StudentExamDetail, StudentProblem, submitCode, WorkspaceSource,
} from "../api/client";
import { fetchAgentWorkspace } from "../api/agent";
import { formatCountdown, formatDateTime, secondsUntil } from "../api/format";
import { submissionLabel } from "../api/judge";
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
    const serverProject = problem.type === "engineering" && problem.judgeProfile === "script" && !bundle;
    const remote = useResource(() => serverProject ? fetchProjectWorkspace(exam.id, id) : Promise.resolve(undefined), [exam.id, id, serverProject]);
    const submissions = useResource(() => fetchMyProblemSubmissions(exam.id, id), [exam.id, id]);
    const base = "main." + (extensions[problem.language] || "txt");
    const key = "draft:" + account + ":" + exam.id + ":" + id;
    const [local, setLocal] = useState<Contents>(() => ({ ...(problem.publicFiles || { [base]: problem.starterCode }), ...readDraft(key) }));
    const [saved, setSaved] = useState<ProjectWorkspace>();
    const [edits, setEdits] = useState<Contents>(() => serverProject ? readDraft(key) : {});
    const [file, setFile] = useState("");
    const [archive, setArchive] = useState<File>();
    const [newFileOpen, setNewFileOpen] = useState(false);
    const [status, setStatus] = useState("");
    const [tab, setTab] = useState<"terminal" | "results">("terminal");
    const [resultId, setResultId] = useState<number>();
    const result = useResource(() => resultId ? fetchSubmission(resultId) : Promise.resolve(undefined), [resultId], resultId ? 3500 : 0);
    const saveAction = useAction();
    const submitAction = useAction();
    const download = useAction();
    const newFile = useAction();
    const savePending = useRef<Promise<WorkspaceSource> | null>(null);
    const preservedEdits = useRef(edits);
    preservedEdits.current = edits;
    const [confirmedRemaining, setConfirmedRemaining] = useState<number>();
    const currentFiles = useRef(local);
    const projected = saved || remote.data;
    const initialFiles = projected?.files || [];
    const contents: Contents = serverProject ? { ...Object.fromEntries(initialFiles.map(item => [item.path, item.content])), ...edits } : local;
    const paths = Object.keys(contents).sort();
    const active = file && Object.prototype.hasOwnProperty.call(contents, file) ? file : paths[0] || base;
    const fixed = projected?.fixedFiles.includes(active) || false;
    const remaining = confirmedRemaining ?? (submissions.data ? Math.max(0, exam.submitLimit - submissions.data.submissions.length) : undefined);

    useEffect(() => {
        if (!serverProject || !remote.data) return;
        setSaved(remote.data);
    }, [remote.data, serverProject]);

    function keepDraft(next: Contents) {
        if (serverProject) { preservedEdits.current = next; setEdits(next); }
        else { currentFiles.current = next; setLocal(next); }
        try { localStorage.setItem(key, JSON.stringify(next)); setStatus(serverProject && Object.keys(next).length ? "待同步" : "已保存"); }
        catch { setStatus("草稿保存失败"); }
    }

    function edit(text: string) {
        if (finished || fixed) return;
        keepDraft({ ...(serverProject ? preservedEdits.current : currentFiles.current), [active]: text });
    }

    function projectSource(): Promise<WorkspaceSource> {
        if (savePending.current) return savePending.current;
        if (!projected) return Promise.reject(new Error("工程工作区尚未就绪"));
        const source = (workspace: ProjectWorkspace) => ({
            workspaceVersion: workspace.version,
            workspaceRevisions: Object.fromEntries(workspace.files.map(item => [item.path, item.revision])),
        });
        const changes = preservedEdits.current;
        if (!Object.keys(changes).length) return Promise.resolve(source(projected));
        setStatus("保存中");
        const files = { ...Object.fromEntries(projected.files.map(item => [item.path, item.content])), ...changes };
        const pending = saveProjectWorkspace(exam.id, id, files, source(projected)).then(workspace => {
            setSaved(workspace);
            const current = preservedEdits.current;
            const unsaved = Object.fromEntries(Object.entries(current).filter(([path, text]) => changes[path] !== text));
            keepDraft(unsaved);
            return source(workspace);
        }).catch(error => { setStatus("工程保存失败"); throw error; })
            .finally(() => { savePending.current = null; });
        savePending.current = pending;
        return pending;
    }

    function terminalSource() {
        if (bundle) return Promise.resolve({ files: contents });
        if (serverProject) return archive ? Promise.resolve(archive) : projectSource();
        return Promise.resolve(contents[active] || "");
    }

    async function submit() {
        if (finished) throw new Error("考试已结束");
        const payload = archive || (serverProject ? await projectSource() : contents[active] || "");
        const response = await submitCode(exam.id, id, payload, problem.language, bundle ? contents : undefined);
        setConfirmedRemaining(response.remaining);
        setResultId(response.submission.id);
        setTab("results");
        submissions.reload();
        closeSubmit();
    }

    async function syncAgent() {
        if (Object.keys(edits).length) throw new Error("请先保存正在编辑的工程文件");
        const data = await fetchAgentWorkspace(exam.id, id);
        if (!data.files.length) return;
        const incoming = Object.fromEntries(data.files.filter(item => !projected?.fixedFiles.includes(item.path)).map(item => [item.path.slice(agentPrefix.length), item.content]));
        if (serverProject) {
            remote.reload();
        } else if (bundle) {
            keepDraft({ ...local, ...Object.fromEntries(Object.entries(incoming).filter(([path]) => Object.prototype.hasOwnProperty.call(problem.publicFiles, path))) });
        } else {
            const text = incoming[active] ?? data.files[0].content;
            edit(text);
        }
    }

    function switchProblem(problemId: number) {
        if (problemId === id) return;
        saveAction.run(async () => {
            if (serverProject && Object.keys(edits).length && !finished) await projectSource();
            select(problemId);
        });
    }

    function saveShortcut(event: React.KeyboardEvent) {
        if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s" || finished) return;
        event.preventDefault();
        if (serverProject && projected && Object.keys(preservedEdits.current).length) saveAction.run(projectSource);
        else if (!serverProject) keepDraft(currentFiles.current);
    }
    return <>
        <Layout resultId={resultId} files={<section className="work-panel file-panel" aria-label="文件工作区">
            <header className="panel-title"><h2>工作区</h2>{serverProject && projected && !finished &&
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
                {problem.hasStarterArchive && <button disabled={download.busy} onClick={() => download.run(() => downloadProjectAsset(exam.id, id, "starter.zip"))}>下载工程模板</button>}
                {serverProject && !problem.publicFiles && <button disabled={download.busy} onClick={() => download.run(() => downloadProjectAsset(exam.id, id, "public.py"))}>下载公开评测脚本</button>}
                {download.feedback}
            </div>
        </section>}
        editor={<section className="work-panel" aria-label="代码编辑区" onKeyDownCapture={saveShortcut}>
            <header className="panel-title editor-title"><h2 title={active}>{active}</h2>
                <div className="actions">
                    {status && <span role="status">{status}</span>}
                    {serverProject && <button disabled={finished || saveAction.busy || !Object.keys(edits).length}
                        className="text-button" onClick={() => saveAction.run(projectSource)}>保存</button>}
                </div>
            </header>
            {remote.error && <Status error={remote.error} retry={remote.reload}/>}
            {saveAction.feedback}
            {serverProject && !projected && !remote.error ? <Status/> :
                <div className="code-area"><Editor filename={active} language={languages[active.split(".").pop() || ""] || problem.language}
                    text={contents[active] || ""} onChange={edit} readOnly={finished || fixed || submitOpen || (serverProject && !paths.length)}/></div>}
            {problem.type === "engineering" && !problem.publicFiles && <label className="work-upload">工程包
                <input type="file" accept=".zip" onChange={event => setArchive(event.target.files?.[0])} disabled={finished}/></label>}
        </section>}
        assistant={exam.aiMode === "closed" ? <section className="work-panel"><header className="panel-title"><h2>助教</h2></header><Status>本场考试未启用助教</Status></section> :
            <Assistant exam={exam.id} problem={id} disabled={finished} sync={syncAgent} context={() => ({
                activeFile: agentPrefix + active, code: contents[active] || "",
                workspaceFiles: bundle ? Object.fromEntries(paths.map(path => [agentPrefix + path, contents[path]]))
                    : serverProject ? contents : undefined,
                workspaceRevisions: projected ? Object.fromEntries(projected.files.map(item => [item.path, item.revision])) : undefined,
                workspaceRevision: projected?.files.find(item => item.path === active)?.revision,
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
                    if ([...paths, ...(projected?.fixedFiles || [])].some(name => name.toLowerCase() === path.toLowerCase())) throw new Error("文件已存在");
                    keepDraft({ ...preservedEdits.current, [path]: "" });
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
