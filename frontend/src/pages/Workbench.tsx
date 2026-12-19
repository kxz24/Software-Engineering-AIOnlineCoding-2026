import React, { useContext, useEffect, useRef, useState } from "react";
import { Link, Redirect, useParams } from "react-router-dom";
import {
    fetchMyExam, fetchExamStatus, fetchSubmission, finishExam, savePosition, StudentExamDetail, StudentProblem, ExamStatus,
} from "../api/client";
import { BundleMaterials } from "../components/BundleMaterials";
import { SampleRun } from "../workspace/SampleRun";
import { acknowledge, pendingAttempt, submitOnce } from "../workspace/submission";
import { draftSlots, stored, useBundleWorkspace } from "../components/useBundleWorkspace";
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
import { answerLabels, scoringLabel, SubmissionView } from "./Student";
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
    const account = useContext(UserContext)!.id;
    const cacheKey = "exam:" + account + ":" + id;
    const exam = useResource(async signal => {
        const data = await fetchMyExam(id, signal).catch(error => {
            if (error.status === 403 || error.status === 404) localStorage.removeItem(cacheKey);
            if (error.status === 0 || error.status >= 500) {
                const saved = stored<StudentExamDetail | null>(cacheKey, null);
                if (saved) return { ...saved, serverTime: undefined };
            }
            throw error;
        });
        if (data.id !== id) throw Error("无法读取考试");
        try {
            if (data.status === "ongoing") localStorage.setItem(cacheKey, JSON.stringify(data));
            else localStorage.removeItem(cacheKey);
        } catch { /* 草稿优先 */ }
        return data;
    }, [id, account]);
    const data = exam.data;
    if (!data || data.id !== id) return <main className="page"><Status error={exam.error} retry={exam.reload}/></main>;
    if (data.status !== "ongoing") return <Redirect to={"/exams/" + id + (data.status === "finished" ? "/result" : "/precheck")}/>;
    return <ExamWorkspace key={cacheKey} exam={data} account={account}/>;
}

function ExamWorkspace({ exam, account }: { exam: StudentExamDetail; account: number }) {
    const prefix = "draft:" + account + ":" + exam.id + ":";
    const positionKey = prefix + "position";
    const [position] = useState(() => {
        const local = stored<typeof exam.position & { pending?: boolean } | null>(positionKey, null);
        return local?.pending ? local : exam.position || local;
    });
    const [selected, setSelected] = useState(exam.problems.find(p => p.problemId === position?.problem_id)?.problemId || exam.problems[0]?.problemId);
    const [visited, setVisited] = useState(() => new Set(exam.problems.filter(p =>
        draftSlots(prefix + p.problemId + "-project-" + p.problemId).length).map(p => p.problemId)));
    function select(id: number) {
        setVisited(previous => new Set(previous).add(selected));
        setSelected(id);
    }
    const [notice, setNotice] = useState(false);
    const [confirmation, setConfirmation] = useState(false);
    const [preview, setPreview] = useState(false);
    const [done, setDone] = useState(false);
    const [busy, setBusy] = useState(false);
    const [offline, setOffline] = useState(!navigator.onLine);
    const finish = useAction();
    const status = useResource(async signal => {
        const data = await fetchExamStatus(exam.id, signal, preview);
        if (!data.answers) throw Error("连接异常");
        return { ...data, preview, offset: Date.parse(data.serverTime) - Date.now() };
    }, [exam.id, preview], 30000, data => data.submissions.some(s => isPending(s.status)));
    const { reload } = status;
    const current = status.data;
    const [now, setNow] = useState(Date.now);
    const [offset] = useState(() => exam.serverTime && navigator.onLine ? Date.parse(exam.serverTime) - Date.now() : 0);
    const remainingTime = secondsUntil(current?.endTime || exam.endTime, now + (current?.offset ?? offset));
    const finished = done || current?.status === "finished" || remainingTime <= 0;
    useEffect(() => {
        const timer = window.setInterval(() => setNow(Date.now()), 1000);
        const network = () => setOffline(!navigator.onLine);
        const check = (e: StorageEvent) => { if (e.key === prefix + "finished") reload(); };
        window.addEventListener("online", network);
        window.addEventListener("offline", network);
        window.addEventListener("storage", check);
        return () => {
            clearInterval(timer);
            window.removeEventListener("online", network);
            window.removeEventListener("offline", network);
            window.removeEventListener("storage", check);
        };
    }, [prefix, reload]);
    const writes = useRef(Promise.resolve());
    function remember(problem_id: number, path: string) {
        const value = JSON.stringify({ problem_id, path, pending: true });
        try { localStorage.setItem(positionKey, value); } catch { return; }
        writes.current = writes.current.then(async () => {
            if (!navigator.onLine || localStorage.getItem(positionKey) !== value) return;
            await savePosition(exam.id, problem_id, path);
            if (localStorage.getItem(positionKey) === value) localStorage.setItem(positionKey, JSON.stringify({problem_id, path}));
        }).catch(() => undefined);
    }
    useEffect(() => {
        const pending = stored<{ pending: boolean; problem_id: number; path: string } | null>(positionKey, null);
        if (current && pending?.pending && !finished) remember(pending.problem_id, pending.path);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [current]);
    if (finished) return <Redirect to={"/exams/" + exam.id + "/result"}/>;
    return <main className="workbench">
        <header className="work-bar">
            <Link to="/exams" className="work-back" aria-label="返回考试列表">‹</Link>
            <h1>{exam.title}</h1>
            {(offline || status.error) && <button className="text-button" onClick={status.reload}>{offline ? "离线" : "连接异常"}</button>}
            {status.timedOut && <button onClick={status.reload}>刷新判题</button>}
            {exam.notice && <button className="text-button" onClick={() => setNotice(true)}>考试须知</button>}
            <Link to={"/exams/" + exam.id + "/precheck"}>答题情况</Link>
            <Link to={"/exams/" + exam.id + "/result"}>提交记录</Link>
            <time>剩余 {formatCountdown(remainingTime)}</time>
            <button disabled={busy} onClick={() => setPreview(true)}>提前交卷</button>
            <button className="primary" onClick={() => setConfirmation(true)} disabled={busy || !selected}>提交本题</button>
        </header>
        {exam.problems.filter(p => p.problemId === selected || visited.has(p.problemId)).map(problem => <ProblemWorkspace key={problem.problemId}
            exam={exam} problem={problem} account={account} finished={finished} visible={selected === problem.problemId}
            initialPath={position?.problem_id === problem.problemId ? position.path : ""} remember={remember}
            status={current} reload={status.reload} setBusy={setBusy}
            select={select} closeSubmit={() => setConfirmation(false)} submitOpen={confirmation}/>)}
        {notice && <Modal title="考试须知" close={() => setNotice(false)}><DocumentText text={exam.notice}/></Modal>}
        {preview && <Modal title="提前交卷" close={() => { if (!finish.busy) setPreview(false); }}>
            <h3>{exam.title}</h3><p>剩余 {formatCountdown(remainingTime)}</p>
            {current?.preview && <Table headings={["题目", "得分 / 满分", "已用 / 剩余", "状态"]}>
                {exam.problems.map(p => {
                    const a = current.answers[p.problemId];
                    if (!a) return null;
                    const changed = a.changed || draftSlots(prefix + p.problemId + "-project-" + p.problemId).length > 0;
                    return <tr key={p.problemId}><td>{p.title}</td><td>{a.score ?? "—"} / {p.score}</td>
                        <td>{a.used} / {Math.max(0, current.submitLimit - a.used)}</td>
                        <td>{answerLabels[a.state]}{changed && "，修改未提交"}</td></tr>;
                })}
            </Table>}
            {status.error && <button onClick={status.reload}>重新加载</button>}
            <p>交卷后将无法继续答题，请确认已提交所有需要评分的代码。</p>
            {finish.feedback}
            <div className="actions"><button disabled={finish.busy} onClick={() => setPreview(false)}>继续答题</button>
                <button className="primary" disabled={finish.busy || !current?.preview || !!status.error || offline}
                    onClick={() => finish.run(async () => {
                        await finishExam(exam.id);
                        setDone(true);
                        localStorage.setItem(prefix + "finished", String(Date.now()));
                    })}>确认交卷</button></div>
        </Modal>}
    </main>;
}

function ProblemWorkspace({ exam, problem, account, finished, select, closeSubmit, submitOpen,
                            visible, initialPath, remember, status, reload, setBusy }: {
    exam: StudentExamDetail; problem: StudentProblem; account: number; finished: boolean;
    select: (id: number) => void; closeSubmit: () => void; submitOpen: boolean;
    visible: boolean; initialPath: string; remember: (id: number, file: string) => void;
    status?: ExamStatus; reload: () => void; setBusy: (busy: boolean) => void;
}) {
    const id = problem.problemId;
    const bundle = problem.publicFiles != null;
    const agentPrefix = bundle ? "p" + id + "/" : "";
    const base = "main." + (extensions[problem.language] || "txt");
    const key = "draft:" + account + ":" + exam.id + ":" + id;
    const [draft] = useState(() => readDraft(key));
    const [initial] = useState(() => problem.publicFiles || { [base]: problem.starterCode });
    const project = useBundleWorkspace(exam.id, id, key, finished, initial, draft, bundle ? undefined : problem.language, visible);
    const [file, setFile] = useState(initialPath);
    const [newFileOpen, setNewFileOpen] = useState(false);
    const [tab, setTab] = useState<"terminal" | "results">("terminal");
    const [resultId, setResultId] = useState<number>();
    const records = status?.submissions.filter(s => s.problemId === id);
    const resultState = records?.find(s => s.id === resultId)?.status;
    const result = useResource(signal => visible && resultId && resultState && !isPending(resultState)
        ? fetchSubmission(resultId, signal) : Promise.resolve(undefined), [visible, resultId, resultState]);
    const saveAction = useAction();
    const submitAction = useAction();
    const newFile = useAction();
    const contents = project.files;
    const currentFiles = useRef(contents);
    currentFiles.current = contents;
    const paths = Object.keys(contents).sort();
    const active = file && paths.includes(file) ? file : paths[0] || base;
    const answer = status?.answers[id] || problem.progress;
    const remaining = Math.max(0, (status?.submitLimit ?? exam.submitLimit) - (answer?.used || 0));
    const attemptKey = key + ":submit";
    const retry = pendingAttempt(attemptKey);
    const accepted = retry && records?.find(s => s.requestId === retry.requestId);
    useEffect(() => {
        if (accepted && retry && !submitAction.busy) {
            acknowledge(attemptKey, retry.requestId);
            setResultId(accepted.id);
            setTab("results");
        }
    }, [accepted, retry, attemptKey, submitAction.busy]);
    useEffect(() => {
        if (visible && project.ready) remember(id, active);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [visible, id, active, project.ready]);
    if (!visible) return null;
    function edit(text: string) {
        if (finished) return;
        currentFiles.current = { ...currentFiles.current, [active]: text };
        project.update(currentFiles.current);
    }
    async function terminalSource() {
        return bundle ? project.snapshot() : currentFiles.current[active] || "";
    }
    async function submit() {
        setBusy(true);
        try {
            const result = await submitOnce(attemptKey, exam.id, id, problem.language, async () => {
                const token = await project.snapshot();
                return bundle ? token : currentFiles.current[active] || "";
            }, retry);
            setResultId(result);
            setTab("results");
            closeSubmit();
        } finally { setBusy(false); reload(); }
    }
    async function syncAgent() {
        if (bundle) {
            if (project.dirty) await project.snapshot();
            return project.refresh();
        }
        const data = await fetchAgentWorkspace(exam.id, id);
        const incoming = data.files.find(item => item.path === active);
        if (incoming && incoming.content !== currentFiles.current[active] &&
            window.confirm("用助教版本替换当前代码？")) edit(incoming.content);
    }
    function saveShortcut(event: React.KeyboardEvent) {
        if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s" || finished) return;
        event.preventDefault();
        project.snapshot().catch(() => undefined);
    }
    return <>
        <Layout resultId={resultId} files={<section className="work-panel file-panel" aria-label="文件工作区">
            <header className="panel-title"><h2>工作区</h2>{project.ready && problem.bundleOptions?.allowNewFiles && !finished &&
                <button className="text-button" onClick={() => setNewFileOpen(true)}>新建文件</button>}</header>
            <div className="panel-scroll">
                <ul className="file-list">{exam.problems.map(item => <li key={item.problemId}><button
                    aria-current={item.problemId === id ? "true" : undefined} disabled={saveAction.busy} onClick={() => select(item.problemId)}>
                    {item.order}. {item.title}</button></li>)}</ul>
                <FileTree key={id} paths={paths} active={active} select={setFile}/>
                </div>
        </section>}
        statement={<section className="work-panel" aria-label="题面">
            <header className="panel-title"><h2>题面</h2><span>{answer?.score ?? "—"} / {problem.score} 分{answer?.total ? "，通过 " + answer.passed + "/" + answer.total : ""}</span></header>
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
                    <span role="status">{project.status}</span>
                    {!project.conflict && <button disabled={finished || saveAction.busy || !project.ready}
                        className="text-button" onClick={() => saveAction.run(project.snapshot)}>保存</button>}
                </div>
            </header>
            {project.conflict && <div className="actions">
                <button onClick={() => project.refresh("local")}>保留本地版本</button>
                <button onClick={() => project.refresh("server")}>加载服务器版本</button></div>}
            {!project.ready && project.error && <button onClick={() => project.refresh()}>重试</button>}
            {saveAction.feedback}
            {bundle && !project.ready ? <Status/> :
                <div className="code-area"><Editor filename={active} language={languages[active.split(".").pop() || ""] || problem.language}
                    text={contents[active] || ""} onChange={edit} readOnly={finished || submitOpen || !paths.length}/></div>}
        </section>}
        assistant={exam.aiMode === "closed" ? <section className="work-panel"><header className="panel-title"><h2>助教</h2></header><Status>本场考试未启用助教</Status></section> :
            <Assistant exam={exam.id} problem={id} disabled={finished || (bundle && !project.ready)} sync={syncAgent} context={async () => {
                const token = await project.snapshot();
                if (bundle) return { activeFile: agentPrefix + active, ...token };
                const data = await fetchAgentWorkspace(exam.id, id);
                const row = data.files.find(item => item.path === active);
                return { activeFile: active, code: currentFiles.current[active] || "", workspaceRevision: row?.revision || 0 };
            }}/> }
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

                <Table headings={["提交时间", "结果", ""]} empty="暂无提交">
                    {(records || []).map(item => <tr key={item.id}>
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
                    project.update({ ...contents, [path]: "" });
                    setFile(path); setNewFileOpen(false);
                });
            }}><Field label="文件路径"><input name="path" maxLength={128} required/></Field>{newFile.feedback}
                <button className="primary" disabled={newFile.busy}>创建文件</button>
            </form>
        </Modal>}
        {submitOpen && <Modal title="提交本题" close={() => { if (!submitAction.busy) closeSubmit(); }}>
            <p>{problem.title}，剩余 {remaining} 次</p>
            <p>{scoringLabel(exam.scoringMode)}{exam.scoringMode === "last" && answer?.score === problem.score && "，当前已满分，再次提交可能降低成绩"}</p>
            {retry && !submitAction.busy && <p>将重试上次提交的代码。</p>}
            {submitAction.feedback}
            <div className="actions"><button className="primary" disabled={finished || submitAction.busy || (!retry && (remaining === 0 || project.conflict))}
                onClick={() => submitAction.run(submit)}>{retry ? "重试原提交" : "确认提交"}</button>
                <button disabled={submitAction.busy} onClick={closeSubmit}>取消</button></div>
        </Modal>}
    </>;
}
