import React, { useEffect, useRef, useState } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { terminalRequest, StudentProblem, SubmissionSource } from "../api/client";

interface Props {
    examId: number;
    problem: StudentProblem;
    code: SubmissionSource | { files: Record<string, string> } | null;
    prepareSource?: () => Promise<SubmissionSource>;
    finished: boolean;
}

export function TerminalPanel({ examId, problem, code, prepareSource, finished }: Props) {
    const host = useRef<HTMLDivElement>(null);
    const pendingClose = useRef<Promise<any>>(Promise.resolve());
    const active = useRef<(() => void) | null>(null);
    const generation = useRef(0);
    const [state, setState] = useState("idle");
    const [error, setError] = useState("");
    const [command, setCommand] = useState("");
    const [expanded, setExpanded] = useState(true);
    const [height, setHeight] = useState(280);
    const starting = state === "opening" || state === "queued" || state === "starting";
    const busy = starting || state === "running";
    const statusText: Record<string, string> = {
        opening: "正在提交启动请求…", queued: "已获名额，等待启动…", starting: "正在启动容器…", running: "已连接",
    };
    const base = `/api/v1/my/exams/${examId}/problems/${problem.problemId}/terminal`;
    const screenId = `terminal-${examId}-${problem.problemId}`;

    useEffect(() => {
        setState("idle"); setError(""); setCommand("");
        return () => { generation.current++; active.current?.(); active.current = null; };
    }, [base, finished]);

    const start = async () => {
        const current = ++generation.current;
        active.current?.(); active.current = null;
        setError(""); setState("opening");
        let close: (() => void) | null = null;
        try {
            await pendingClose.current;
            if (generation.current !== current) return;
            const source = prepareSource ? await prepareSource() : code;
            if (!source) throw new Error("请先编写代码或上传工程包");
            if (generation.current !== current) return;
            const opening = terminalRequest(base, "POST", source).then(async result => {
                if (generation.current === current) return result;
                await terminalRequest(base + "/" + result.sessionId, "DELETE");
                return null;
            });
            pendingClose.current = opening.catch(() => {});
            const result = await opening;
            if (!result) return;
            const url = base + "/" + result.sessionId;
            setState("queued");
            const terminal = new Terminal({ cursorBlink: true, fontSize: 13, screenReaderMode: true,
                theme: { background: "#0f172a", foreground: "#e2e8f0" } });
            const fit = new FitAddon(); terminal.loadAddon(fit);
            terminal.open(host.current!); fit.fit(); terminal.focus();
            let stopped = false, timer: number | undefined, cursor = "0-0";
            let input = Promise.resolve();
            const fitTimer = window.setInterval(() => fit.fit(), 500);
            close = () => {
                if (stopped) return;
                stopped = true; window.clearTimeout(timer); window.clearInterval(fitTimer); terminal.dispose();
                pendingClose.current = terminalRequest(url, "DELETE").catch(() => {});
            };
            active.current = close;
            const fail = (e: Error) => {
                if (stopped) return;
                setError(e.message); setState("closed"); close!();
            };
            const send = (body: object) => {
                input = input.then(async () => {
                    if (!stopped) await terminalRequest(url, "POST", body);
                }).catch(fail);
            };
            terminal.onData(data => send({ data }));
            terminal.onResize(({ cols, rows }) => send({ cols, rows }));
            send({ cols: terminal.cols, rows: terminal.rows });
            setCommand(result.command);
            const started = Date.now();
            const poll = async () => {
                try {
                    const next = await terminalRequest(url + "?wait=1&cursor=" + cursor, "GET");
                    if (stopped) return;
                    if (next.output) terminal.write(Uint8Array.from(atob(next.output), c => c.charCodeAt(0)));
                    cursor = next.cursor; setState(next.status);
                    if (next.status === "closed") {
                        terminal.write("\r\n[会话已结束]\r\n"); return;
                    }
                    if (next.status === "expired" ||
                        ((next.status === "queued" || next.status === "starting") && Date.now() - started > 45000)) {
                        throw new Error("终端启动超时，请稍后重试");
                    }
                    timer = window.setTimeout(poll, 0);
                } catch (e) { fail(e); }
            };
            void poll();
        } catch (e) {
            if (generation.current !== current) return;
            close?.(); setState("closed"); setError(e.message || "终端启动失败");
        }
    };
    const togglePanel = () => {
        if (expanded) {
            generation.current++;
            active.current?.(); active.current = null;
            setState("idle"); setError(""); setCommand("");
        }
        setExpanded(!expanded);
    };

    if (problem.type !== "algorithm" && problem.judgeProfile !== "script" && !problem.publicFiles) return null;
    return <section className="terminal-panel" aria-label="交互终端">
        <div className="terminal-toolbar">
            <strong>终端</strong>
            {expanded && <>
                <span role="status">{statusText[state] || "未连接"}</span>
                <button type="button" className="btn btn-secondary btn-sm" disabled={finished || !code || starting}
                        onClick={() => void start()}>{busy ? "重新载入代码" : "启动终端"}</button>
            </>}
            <button type="button" className="btn btn-secondary btn-sm" aria-expanded={expanded}
                    aria-controls={screenId} onClick={togglePanel}>{expanded ? "关闭终端" : "打开终端"}</button>
        </div>
        <div id={screenId} hidden={!expanded}>
            <p className="terminal-note">自行输入命令编译、运行与测试；Ctrl+C 中断，Ctrl+D 结束输入。会话最长 20 分钟，关闭页面后自动回收。</p>
            {busy && <p className="terminal-note">终端使用启动时的代码快照。编辑器修改后请重新载入；终端内的临时改动不写回编辑器。</p>}
            {command && <p className="terminal-note">运行命令：<code>{command}</code></p>}
            {error && <p className="terminal-error" role="alert">{error}</p>}
            <div className="terminal-screen" ref={host} style={{ height }}/>
            <label className="terminal-size">
                终端高度
                <input type="range" min={140} max={520} step={10} value={height}
                       onChange={event => setHeight(Number(event.target.value))}/>
            </label>
        </div>
    </section>;
}
