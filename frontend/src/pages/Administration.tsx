import React, { useState } from "react";
import { Link, useHistory, useParams } from "react-router-dom";
import {
    adminCreateUser, AdminUser, adminUpdateUser, createProblem, deleteProblem, fetchAuditLogs, fetchProblem, fetchProblems,
    fetchUsers, importProblemSamples, importProject, importUsers, ImportResult, ProblemDetail, retryProjectPreparation, SamplePayload, updateProblem,
} from "../api/client";
import { formatDateTime } from "../api/format";
import { fetchCommentReports, handleCommentReport, CommentReport } from "../api/practice";
import { Role, roleLabel } from "../roles";
import { Field, levels, Modal, PageHead, Pager, Status, Table, useAction, useResource, value } from "../ui";

const preparation: Record<string, string> = { pending: "等待准备", preparing: "准备中", ready: "可用", failed: "准备失败" };

export function ProblemBank() {
    const [keyword, setKeyword] = useState("");
    const [type, setType] = useState("");
    const [importing, setImporting] = useState(false);
    const history = useHistory();
    const bank = useResource(() => fetchProblems(), []);
    const action = useAction();
    const rows = bank.data?.problems.filter(item => (!type || item.type === type) && item.title.toLowerCase().includes(keyword.trim().toLowerCase()));
    return <>
        <PageHead title="题库"><button onClick={() => setImporting(true)}>导入工程题</button><Link className="button primary" to="/manage/problems/new">新建题目</Link></PageHead>
        <div className="actions filters">
            <input aria-label="搜索题目" placeholder="搜索题目" type="search" value={keyword} onChange={event => setKeyword(event.target.value)}/>
            <select aria-label="题型" value={type} onChange={event => setType(event.target.value)}>
                <option value="">全部题型</option><option value="algorithm">算法题</option><option value="engineering">工程题</option>
            </select>
        </div>
        {bank.error && <Status error={bank.error} retry={bank.reload}/>}
        {rows ? <Table headings={["题目", "题型", "语言", "难度", "用例（公开 / 隐藏）", "状态"]}>
            {rows.map(item => <tr key={item.id}><td><Link to={"/manage/problems/" + item.id}>{item.title}</Link></td>
                <td>{item.type === "engineering" ? "工程题" : "算法题"}</td><td>{item.language}</td><td>{levels[item.difficulty]}</td>
                <td>{item.sampleCount} / {item.hiddenCount}</td><td>{item.preparationStatus ? preparation[item.preparationStatus] : item.practiceEnabled ? "开放练习" : "—"}</td>
            </tr>)}
        </Table> : !bank.error && <Status/>}
        {importing && <Modal title="导入工程题" close={() => setImporting(false)}>
            <form className="form" onSubmit={event => {
                event.preventDefault();
                const file = new FormData(event.currentTarget).get("bundle");
                if (file instanceof File && file.size) action.run(async () => {
                    const item = await importProject(file);
                    history.push("/manage/problems/" + item.id);
                });
            }}><Field label="工程题包"><input name="bundle" type="file" accept=".zip" required/></Field>
                {action.feedback}<button className="primary" disabled={action.busy}>导入题包</button></form>
        </Modal>}
    </>;
}

export function ProblemForm() {
    const id = Number(useParams<{ problemId?: string }>().problemId || 0);
    const problem = useResource(() => id ? fetchProblem(id) : Promise.resolve(undefined), [id]);
    const current = problem.data?.id === id ? problem.data : undefined;
    return <>
        <PageHead title={id ? current?.title || "编辑题目" : "新建题目"}><Link to="/manage/problems">返回题库</Link></PageHead>
        {problem.error && <Status error={problem.error} retry={problem.reload}/>}
        {!id || current ? <ProblemFields key={id} current={current} reload={problem.reload}/> : !problem.error && <Status/>}
    </>;
}

const uploadFields = [
    ["starterArchive", "工程模板", ".zip"],
    ["workspaceTemplate", "工作区模板", ".zip"],
    ["publicScript", "公开评测脚本", ".py"],
    ["hiddenScript", "隐藏评测脚本", ".py"],
] as const;

function ProblemFields({ current, reload }: { current?: ProblemDetail; reload: () => void }) {
    const history = useHistory();
    const action = useAction();
    const importAction = useAction();
    const [type, setType] = useState(current?.type || "algorithm");
    const [profile, setProfile] = useState(current?.judgeProfile || "script");
    const [samples, setSamples] = useState<SamplePayload[]>(current?.samples || []);
    const [deleteOpen, setDeleteOpen] = useState(false);
    const [sampleImportOpen, setSampleImportOpen] = useState(false);
    const [sampleMessage, setSampleMessage] = useState("");
    function updateSample(index: number, patch: Partial<SamplePayload>) {
        setSamples(previous => previous.map((sample, item) => index === item ? { ...sample, ...patch } : sample));
    }
    return <section className="stack">
        {current?.preparationStatus && <div className="actions"><span>环境：{preparation[current.preparationStatus]}</span>
            {current.preparationMessage && <span>{current.preparationMessage}</span>}
            {current.preparationStatus === "failed" && <button disabled={importAction.busy} onClick={() => importAction.run(async () => {
                await retryProjectPreparation(current.id); reload();
            }, "已重新排队")}>重试准备</button>}
            {current.preparationStatus !== "ready" && <button onClick={reload}>刷新状态</button>}
        </div>}
        <form className="form sheet" onSubmit={event => {
            event.preventDefault();
            const form = event.currentTarget;
            const payload = {
                title: value(form, "title").trim(), description: value(form, "description"), type, language: value(form, "language"),
                difficulty: value(form, "difficulty"), image: value(form, "image"), starterCode: value(form, "starterCode"),
                timeLimitMs: Number(value(form, "timeLimitMs")), memoryLimitMb: Number(value(form, "memoryLimitMb")),
                outputLimitKb: Number(value(form, "outputLimitKb")), practiceEnabled: type === "algorithm" && value(form, "practiceEnabled") === "on",
                judgeProfile: type === "engineering" ? profile : undefined, samples,
            };
            const data = new FormData(form);
            const files: Partial<Record<typeof uploadFields[number][0], File>> = {};
            uploadFields.forEach(([name]) => {
                const file = data.get(name);
                if (file instanceof File && file.size) files[name] = file;
            });
            const uploads = Object.keys(files).length ? files : undefined;
            action.run(async () => {
                const next = current ? await updateProblem(current.id, payload, uploads) : await createProblem(payload, uploads);
                if (current) reload(); else history.replace("/manage/problems/" + next.id);
            }, "题目已保存");
        }}>
            <Field label="题目名称"><input name="title" defaultValue={current?.title} required maxLength={128}/></Field>
            <div className="field-grid">
                <Field label="题型"><select value={type} onChange={event => setType(event.target.value as typeof type)}>
                    <option value="algorithm">算法题</option><option value="engineering">工程题</option></select></Field>
                <Field label="语言">{type === "algorithm" ? <select name="language" defaultValue={current?.language || "python"}>
                    <option value="python">Python</option><option value="cpp">C++</option><option value="c">C</option><option value="java">Java</option>
                </select> : <input name="language" defaultValue={current?.language || "c"} required/>}</Field>
                <Field label="难度"><select name="difficulty" defaultValue={current?.difficulty || "medium"}>
                    {Object.entries(levels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
                <Field label="镜像"><input name="image" defaultValue={current?.image}/></Field>
                <Field label="时间上限（毫秒）"><input type="number" name="timeLimitMs" min={1} defaultValue={current?.timeLimitMs || 1000} required/></Field>
                <Field label="内存上限（兆字节）"><input type="number" name="memoryLimitMb" min={1} defaultValue={current?.memoryLimitMb || 128} required/></Field>
                <Field label="输出上限（千字节）"><input type="number" name="outputLimitKb" min={1} defaultValue={current?.outputLimitKb || 64} required/></Field>
                {type === "engineering" && <Field label="评测方案"><select value={profile} onChange={event => setProfile(event.target.value)}>
                    <option value="script">脚本评测</option><option value="ftp">文件传输协议功能评测</option></select></Field>}
            </div>
            <Field label="题面"><textarea name="description" defaultValue={current?.description}/></Field>
            <Field label="初始代码"><textarea className="code" name="starterCode" defaultValue={current?.starterCode}/></Field>
            {type === "algorithm" && <label className="check"><input type="checkbox" name="practiceEnabled" defaultChecked={current?.practiceEnabled}/>开放自由练习</label>}
            {type === "engineering" && profile === "script" && !current?.hasProjectBundle &&
                <details><summary>工程文件</summary><div className="field-grid">{uploadFields.map(([name, label, extension]) =>
                    <Field key={name} label={label}><input type="file" name={name} accept={extension}/></Field>)}</div></details>}
            <details>
                <summary>测试用例（{samples.length}）</summary>
                <div className="stack">
                    {samples.map((sample, index) => <section key={index} className="sample-edit">
                        <div className="actions"><strong>用例 {index + 1}</strong><button type="button" onClick={() =>
                            setSamples(previous => previous.filter((_, item) => item !== index))}>移除</button></div>
                        <Field label="名称"><input value={sample.name} onChange={event => updateSample(index, { name: event.target.value })}/></Field>
                        <label className="check"><input type="checkbox" checked={sample.isSample}
                            onChange={event => updateSample(index, { isSample: event.target.checked })}/>公开样例</label>
                        <div className="field-grid"><Field label="输入"><textarea value={sample.input} onChange={event => updateSample(index, { input: event.target.value })}/></Field>
                            <Field label="预期输出"><textarea value={sample.expected} onChange={event => updateSample(index, { expected: event.target.value })}/></Field></div>
                    </section>)}
                    <div className="actions"><button type="button" onClick={() => setSamples(previous => [...previous, { name: "", input: "", expected: "", isSample: false }])}>添加用例</button>
                        <button type="button" onClick={() => setSampleImportOpen(true)}>导入用例</button></div>
                </div>
            </details>
            {action.feedback}
            <div className="actions"><button className="primary" disabled={action.busy}>保存题目</button>
                {current && <button className="danger" type="button" onClick={() => setDeleteOpen(true)}>删除题目</button>}</div>
        </form>
        {sampleImportOpen && <Modal title="导入测试用例" close={() => setSampleImportOpen(false)}>
            <form className="form" onSubmit={event => {
                event.preventDefault();
                const file = new FormData(event.currentTarget).get("samples");
                if (file instanceof File && file.size) importAction.run(async () => {
                    const summary = await importProblemSamples(file, current?.id);
                    setSamples(previous => [...previous, ...summary.samples.filter(sample => !previous.some(existing =>
                        existing.input === sample.input && existing.expected === sample.expected))]);
                    setSampleMessage("已读取 " + summary.count + " 条，重复 " + summary.duplicateCount + " 条");
                    setSampleImportOpen(false);
                });
            }}><Field label="用例文件"><input name="samples" type="file" required/></Field>
                {importAction.feedback}<button className="primary" disabled={importAction.busy}>读取用例</button></form>
        </Modal>}
        {sampleMessage && <Status>{sampleMessage}</Status>}
        {deleteOpen && current && <Modal title="删除题目" close={() => setDeleteOpen(false)}>
            <p>{current.title}</p>{action.feedback}<button className="danger" disabled={action.busy} onClick={() => action.run(async () => {
                await deleteProblem(current.id); history.replace("/manage/problems");
            })}>确认删除</button>
        </Modal>}
    </section>;
}

export function Accounts() {
    const [filter, setFilter] = useState("");
    const [search, setSearch] = useState("");
    const [editing, setEditing] = useState<AdminUser | true>();
    const [importing, setImporting] = useState(false);
    const [audit, setAudit] = useState(false);
    const list = useResource(() => fetchUsers(), []);
    const rows = list.data?.users.filter(user => (!filter || user.role === filter) &&
        (user.username + " " + user.nickname + " " + user.email).toLowerCase().includes(search.trim().toLowerCase()));
    return <>
        <PageHead title="账号管理"><button onClick={() => setAudit(true)}>操作记录</button><button onClick={() => setImporting(true)}>批量导入</button>
            <button className="primary" onClick={() => setEditing(true)}>创建账号</button></PageHead>
        <div className="actions filters"><input aria-label="搜索账号" type="search" placeholder="搜索账号" value={search} onChange={event => setSearch(event.target.value)}/>
            <select aria-label="角色" value={filter} onChange={event => setFilter(event.target.value)}>
                <option value="">全部角色</option><option value="student">学生</option><option value="teacher">教师</option><option value="admin">管理员</option>
            </select></div>
        {list.error && <Status error={list.error} retry={list.reload}/>}
        {rows ? <Table headings={["账号", "姓名", "角色", "邮箱", ""]}>{rows.map(user => <tr key={user.id}>
            <td>{user.username}</td><td>{user.nickname}</td><td>{roleLabel(user.role)}</td><td>{user.email || "—"}</td>
            <td><button onClick={() => setEditing(user)}>编辑</button></td></tr>)}</Table> : !list.error && <Status/>}
        {editing && <AccountEditor user={editing === true ? undefined : editing} close={() => setEditing(undefined)} done={list.reload}/>}
        {importing && <AccountImport close={() => setImporting(false)} done={list.reload}/>}
        {audit && <Audit close={() => setAudit(false)}/>}
    </>;
}

function AccountEditor({ user, close, done }: { user?: AdminUser; close: () => void; done: () => void }) {
    const action = useAction();
    return <Modal title={user ? "编辑账号" : "创建账号"} close={close}>
        <form className="form" onSubmit={event => {
            event.preventDefault();
            const form = event.currentTarget;
            const payload = { nickname: value(form, "nickname"), email: value(form, "email"), role: value(form, "role") as Role };
            const password = value(form, "password");
            action.run(async () => {
                if (user) await adminUpdateUser(user.id, { ...payload, password: password || undefined });
                else await adminCreateUser({ ...payload, username: value(form, "username"), password });
                done(); close();
            });
        }}>
            {!user && <Field label="账号"><input name="username" required/></Field>}
            <Field label="姓名"><input name="nickname" defaultValue={user?.nickname} required/></Field>
            <Field label="角色"><select name="role" defaultValue={user?.role || "student"}><option value="student">学生</option>
                <option value="teacher">教师</option><option value="admin">管理员</option></select></Field>
            <Field label="邮箱"><input name="email" type="email" defaultValue={user?.email}/></Field>
            <Field label={user ? "重置密码（选填）" : "初始密码"}><input name="password" type="password" required={!user} autoComplete="new-password"/></Field>
            {action.feedback}<button className="primary" disabled={action.busy}>保存账号</button>
        </form>
    </Modal>;
}

function AccountImport({ close, done }: { close: () => void; done: () => void }) {
    const [content, setContent] = useState("");
    const [result, setResult] = useState<ImportResult>();
    const action = useAction();
    const read = useAction();
    return <Modal title="批量导入账号" close={close}>
        <form className="form" onSubmit={event => {
            event.preventDefault();
            action.run(async () => { setResult(await importUsers(content)); done(); });
        }}>
            <Field label="选择名单文件"><input type="file" accept=".csv,.txt" disabled={read.busy} onChange={event => {
                const file = event.target.files?.[0];
                if (file) read.run(async () => setContent(await file.text()));
            }}/></Field>
            <Field label="名单内容"><textarea name="content" value={content} onChange={event => setContent(event.target.value)} required/></Field>
            {read.feedback}{action.feedback}<button className="primary" disabled={action.busy || read.busy}>导入名单</button>
        </form>
        {result && <section className="section"><h3>已导入 {result.created} / {result.total}</h3>
            <Table headings={["行号", "账号", "结果"]}>{result.results.map(item => <tr key={item.line}>
                <td>{item.line}</td><td>{item.username}</td><td>{item.ok ? "成功" : item.message}</td></tr>)}</Table>
        </section>}
    </Modal>;
}

function Audit({ close }: { close: () => void }) {
    const audit = useResource(fetchAuditLogs, []);
    return <Modal title="操作记录" close={close}>{audit.data ?
        <Table headings={["时间", "账号", "操作"]}>{audit.data.logs.map(item => <tr key={item.id}>
            <td>{formatDateTime(item.created)}</td><td>{item.username}</td><td>{item.action} · {item.detail}</td></tr>)}</Table> :
        <Status error={audit.error} retry={audit.reload}/>}</Modal>;
}

export function ReportsQueue() {
    const [status, setStatus] = useState("pending");
    const [page, setPage] = useState(1);
    const [selected, setSelected] = useState<CommentReport>();
    const list = useResource(() => fetchCommentReports(status, page), [status, page]);
    const resolve = useAction();
    return <>
        <PageHead title="举报处理"/>
        <div className="filters"><select aria-label="举报状态" value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
            <option value="pending">待处理</option><option value="resolved">已处理</option><option value="dismissed">已驳回</option>
        </select></div>
        {list.error && <Status error={list.error} retry={list.reload}/>}
        {list.data ? <>
            <Table headings={["举报对象", "原因", "举报人", "时间", ""]}>{list.data.reports.map(item => <tr key={item.id}>
                <td>{item.author || item.authorUsername}</td><td>{item.reasonLabel}</td><td>{item.reporter || item.reporterUsername}</td>
                <td>{formatDateTime(item.created)}</td><td><button onClick={() => setSelected(item)}>查看</button></td></tr>)}</Table>
            <Pager page={page} previous={list.data.pagination.hasPrevious} next={list.data.pagination.hasNext} change={setPage}/>
        </> : !list.error && <Status/>}
        {selected && <Modal title="举报详情" close={() => setSelected(undefined)}>
            <p>{selected.reasonLabel}{selected.detail && " · " + selected.detail}</p>
            <p className="prose">{selected.content}</p>{selected.code && <pre>{selected.code}</pre>}
            {selected.status === "pending" ? <form className="form" onSubmit={event => {
                event.preventDefault();
                const resolution = (event.nativeEvent as Event & { submitter?: HTMLElement }).submitter?.getAttribute("value") as "resolve" | "delete" | "dismiss" | undefined;
                if (!resolution) return;
                const note = value(event.currentTarget, "note");
                resolve.run(async () => { await handleCommentReport(selected.id, resolution, note); list.reload(); setSelected(undefined); });
            }}>
                <Field label="处理备注"><textarea name="note"/></Field>{resolve.feedback}
                <div className="actions"><button className="primary" value="resolve" disabled={resolve.busy}>标为已处理</button>
                    <button className="danger" value="delete" disabled={resolve.busy}>删除讨论</button>
                    <button value="dismiss" disabled={resolve.busy}>驳回</button></div>
            </form> : selected.resolutionNote && <p>{selected.resolutionNote}</p>}
        </Modal>}
    </>;
}
