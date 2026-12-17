import React, { useEffect, useRef, useState } from "react";
import { AgentStreamEvent, cancelAgentHarnessJob, createAgentSession, fetchAgentCapabilities, fetchAgentChanges, fetchAgentMessages, revertAgentChange, streamAgentMessage } from "../api/agent";
import { DocumentText } from "./DocumentText";
import { errorText, Modal, Status, useAction, useResource } from "../ui";

type Context = { activeFile: string; code: string; workspaceFiles?: Record<string, string>; workspaceRevisions?: Record<string, number>; workspaceRevision?: number };
type Message = { role: string; content: string };

export function Assistant({ exam, problem, context, sync, disabled }: {
    exam: number; problem: number; context: () => Promise<Context>; sync: () => Promise<void>; disabled: boolean;
}) {
    const caps = useResource(() => fetchAgentCapabilities(exam, problem), [exam, problem]);
    const available = !!caps.data?.enabled && caps.data.ready;
    const session = useResource(() => available && !disabled ? createAgentSession(exam, problem) : Promise.resolve(undefined), [exam, problem, available, disabled]);
    const [messages, setMessages] = useState<Message[]>([]);
    const [draft, setDraft] = useState("");
    const [partial, setPartial] = useState("");
    const [reply, setReply] = useState<"answer" | "edit" | "solve" | "run">("answer");
    const [scope, setScope] = useState<"file" | "project">("file");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const [changesOpen, setChangesOpen] = useState(false);
    const [progress, setProgress] = useState("");
    const stream = useRef<AbortController>();
    const job = useRef<number>();
    const messageList = useRef<HTMLDivElement>(null);
    const sid = session.data?.sessionId;
    useEffect(() => {
        if (!sid) return;
        let active = true;
        fetchAgentMessages(sid).then(result => { if (active) setMessages(result.messages); })
            .catch(failure => { if (active) setError(errorText(failure)); });
        return () => {
            active = false;
            stream.current?.abort();
            if (job.current !== undefined) cancelAgentHarnessJob(sid, job.current).catch(() => undefined);
        };
    }, [sid]);
    useEffect(() => {
        const list = messageList.current;
        if (list) list.scrollTop = list.scrollHeight;
    }, [messages, partial]);

    async function stop() {
        if (sid && job.current !== undefined) {
            try { await cancelAgentHarnessJob(sid, job.current); }
            catch (failure) { setError(errorText(failure)); return; }
        }
        stream.current?.abort();
    }

    async function send() {
        if (!sid || stream.current || !draft.trim()) return;
        const controller = new AbortController();
        stream.current = controller;
        job.current = undefined;
        const content = draft.trim();
        setDraft("");
        setError("");
        setPartial("");
        setProgress("");
        setBusy(true);
        setMessages(previous => [...previous, { role: "user", content }]);
        let response = "";
        let changed = false;
        function receive(event: AgentStreamEvent) {
            if (event.type === "delta") { response += event.text; setPartial(response); }
            if (event.type === "error") setError(event.message);
            if (event.type === "change" && event.status === "applied") changed = true;
            if (event.type === "progress") {
                job.current = event.jobId;
                setProgress(event.status === "queued" ? "等待处理" : "处理中");
            }
        }
        try {
            await streamAgentMessage(sid, { content, action: reply, scope, ...await context() }, receive, controller.signal);
            if (changed) setProgress("有助教修改可查看");
        } catch (failure) {
            if (!controller.signal.aborted) setError(errorText(failure));
        } finally {
            if (response) setMessages(previous => [...previous, { role: "assistant", content: response }]);
            setPartial("");
            setBusy(false);
            if (!changed) setProgress("");
            stream.current = undefined;
            job.current = undefined;
        }
    }

    return <section className="work-panel assistant-panel" aria-label="助教">
        <header className="panel-title"><h2>助教</h2>{sid && <button className="text-button" onClick={() => setChangesOpen(true)}>修改记录</button>}</header>
        <div className="assistant-messages" ref={messageList}>
            {caps.error && <Status error={caps.error} retry={caps.reload}/>}
            {!caps.error && session.error && <Status error={session.error} retry={session.reload}/>}
            {!caps.error && caps.data && !available && <Status>助教当前不可用</Status>}
            {messages.filter(message => message.role === "assistant" || message.role === "user").map((message, index) =>
                <div className={"message " + message.role} key={index}><strong>{message.role === "user" ? "我" : "助教"}</strong><DocumentText text={message.content}/></div>)}
            {partial && <div className="message assistant"><strong>助教</strong><DocumentText text={partial}/></div>}
        </div>
        {error && <Status error={error}/>}
        {progress && <span className="assistant-progress" role="status">{progress}</span>}
        {available && sid && !disabled && <form className="assistant-composer" onSubmit={event => { event.preventDefault(); send(); }}>
            <textarea aria-label="发给助教" value={draft} onChange={event => setDraft(event.target.value)} rows={3}/>
            <div className="actions">
                {caps.data?.canEditCode && <select aria-label="授权" value={reply} onChange={event => setReply(event.target.value as typeof reply)}>
                    <option value="answer">仅建议</option><option value="run">允许运行</option><option value="edit">允许修改</option><option value="solve">允许求解</option>
                </select>}
                {caps.data?.canEditCode && reply !== "answer" && <select aria-label="修改范围" value={scope} onChange={event => setScope(event.target.value as typeof scope)}>
                    <option value="file">当前文件</option><option value="project">整个工作区</option>
                </select>}
                {busy ? <button type="button" onClick={stop}>停止</button> :
                    <button className="primary" disabled={!draft.trim()}>发送</button>}
            </div>
        </form>}
        {sid && changesOpen && <Changes session={sid} close={() => setChangesOpen(false)} sync={sync} disabled={disabled}/>}
    </section>;
}

function Changes({ session, close, sync, disabled }: { session: number; close: () => void; sync: () => Promise<void>; disabled: boolean }) {
    const resource = useResource(() => fetchAgentChanges(session), [session]);
    const action = useAction();
    return <Modal title="助教修改记录" close={close}>
        {resource.error && <Status error={resource.error} retry={resource.reload}/>}
        {action.feedback}
        {resource.data && <>
            {!resource.data.changes.length && <Status>暂无修改</Status>}
            {resource.data.changes.some(change => change.status === "applied") && !disabled &&
                <button className="primary" disabled={action.busy} onClick={() => action.run(sync, "已同步到编辑器")}>同步到编辑器</button>}
            {resource.data.changes.map(change => <details key={change.changeId}>
                <summary>{change.path} · {change.status === "applied" ? "已修改" : "已撤销"}</summary>
                <pre>{change.diff}</pre>
                {change.status === "applied" && !disabled && <button disabled={action.busy} onClick={() => action.run(async () => {
                    await revertAgentChange(change.changeId); resource.reload(); await sync();
                }, "已撤销")}>撤销修改</button>}
            </details>)}
        </>}
    </Modal>;
}
