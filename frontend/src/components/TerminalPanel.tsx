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
    const starting = state === "opening" || state === "queued" || state === "starting";
    const busy = starting || state === "running";
    const statusText: Record<string, string> = {
        opening: "正在提交启动请求…", queued: "已获名额，等待启动…", starting: "正在启动容器…", running: "已连接",
    };
    const base = `/api/v1/my/exams/${examId}/problems/${problem.problemId}/terminal`;

    const stop = React.useCallback(() => {
        generation.current++;
        active.current?.();
        active.current = null;
    }, []);

    useEffect(() => {
        setState("idle"); setError(""); setCommand("");
        return stop;
    }, [base, finished, stop]);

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
            // 等待切题前尚未返回的会话完成清理，避免抢占同一终端名额。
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
            let stopped = false, timer: number | undefined, cursor = "0-0";
            let input = Promise.resolve();
            let dispose = () => {};
            let stopResize = () => {};
            const disconnect = () => {
                if (stopped) return;
                stopped = true;
                window.clearTimeout(timer);
                stopResize();
                pendingClose.current = terminalRequest(url, "DELETE").catch(() => {});
            };
            close = () => {
                disconnect();
                dispose();
                dispose = () => {};
            };
            active.current = close;
            const terminal = new Terminal({ cursorBlink: true, fontSize: 13, screenReaderMode: true,
                theme: { background: "#0f172a", foreground: "#e2e8f0" } });
            dispose = () => terminal.dispose();
            const fit = new FitAddon();
            terminal.loadAddon(fit);
            terminal.open(host.current!);
            fit.fit();
            terminal.focus();
            const resize = () => {
                if (!stopped && host.current?.clientWidth) fit.fit();
            };
            // TypeScript 3.9 的 DOM 类型尚未包含 ResizeObserver。
            const { ResizeObserver } = window as Window & {
                ResizeObserver?: new (callback: () => void) => {
                    observe(target: Element): void;
                    disconnect(): void;
                };
            };
            if (ResizeObserver) {
                const observer = new ResizeObserver(resize);
                observer.observe(host.current!);
                stopResize = () => observer.disconnect();
            } else {
                window.addEventListener("resize", resize);
                stopResize = () => window.removeEventListener("resize", resize);
            }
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
                        terminal.write("\r\n[会话已结束]\r\n");
                        disconnect();
                        return;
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
    if (problem.type !== "algorithm" && problem.judgeProfile !== "script" && !problem.publicFiles) return null;
    return <section className="terminal-panel" aria-label="交互终端">
        <div className="terminal-toolbar">
            <strong>终端</strong><span role="status">{statusText[state] || "未连接"}</span>
            <button type="button" className="btn btn-secondary btn-sm" disabled={finished || !code || starting}
                    onClick={() => void start()}>{busy ? "重新载入代码" : "启动终端"}</button>
            <button type="button" className="btn btn-secondary btn-sm" disabled={!busy}
                    onClick={() => { stop(); setCommand(""); setState("idle"); }}>关闭终端</button>
        </div>
        {busy && <p className="terminal-note">修改代码后需重新载入，终端改动不会保存。</p>}
        {command && <p className="terminal-note">运行命令：<code>{command}</code></p>}
        {error && <p className="terminal-error" role="alert">{error}</p>}
        <div className="terminal-screen" ref={host} hidden={state === "idle" || !!error}/>
    </section>;
}
