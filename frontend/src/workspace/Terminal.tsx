import React, { useEffect, useRef, useState } from "react";
import { Terminal as XTerm } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { SubmissionSource, terminalRequest } from "../api/client";
import { errorText, Status } from "../ui";

declare const ResizeObserver: new (callback: () => void) => { observe(node: Element): void; disconnect(): void };

export function Terminal({ endpoint, source, disabled }: { endpoint: string; source: () => Promise<SubmissionSource | object>; disabled: boolean }) {
    const host = useRef<HTMLDivElement>(null);
    const terminal = useRef<XTerm>();
    const fit = useRef<FitAddon>();
    const session = useRef("");
    const resume = useRef({ url: "", cursor: "0-0" });
    const mounted = useRef(true);
    const run = useRef({ generation: 0 });
    const queue = useRef<Promise<unknown>>(Promise.resolve());
    const [state, setState] = useState("未连接");
    const [failure, setFailure] = useState("");
    const [busy, setBusy] = useState(false);
    const [connected, setConnected] = useState(false);

    function send(payload: object) {
        const url = session.current;
        if (!url) return;
        queue.current = queue.current.catch(() => undefined).then(() => {
            if (session.current === url) return terminalRequest(url, "POST", payload);
        }).catch(error => { if (mounted.current && session.current === url) setFailure(errorText(error)); });
    }

    useEffect(() => {
        mounted.current = true;
        const cursor = run.current;
        const term = new XTerm({ fontFamily: "Consolas, monospace", fontSize: 14, theme: { background: "#202026", foreground: "#f5f4f4", cursor: "#f5f4f4" } });
        const plugin = new FitAddon();
        term.loadAddon(plugin);
        term.open(host.current!);
        terminal.current = term;
        fit.current = plugin;
        const element = host.current!;
        const observer = new ResizeObserver(() => {
            if (element.clientWidth && element.clientHeight) plugin.fit();
        });
        observer.observe(element);
        term.onData(data => {
            for (let start = 0; start < data.length; start += 8000) send({ data: data.slice(start, start + 8000) });
        });
        term.onResize(({ cols, rows }) => send({ cols: Math.max(2, Math.min(500, cols)), rows: Math.max(2, Math.min(500, rows)) }));
        return () => {
            mounted.current = false;
            cursor.generation++;
            observer.disconnect();
            term.dispose();
            terminal.current = undefined;
            const url = session.current || resume.current.url;
            session.current = "";
            if (url) terminalRequest(url, "DELETE").catch(() => undefined);
        };
    }, []);

    async function start() {
        if (busy || session.current) return;
        const attempt = ++run.current.generation;
        setBusy(true);
        setFailure("");
        setState("正在连接");
        try {
            let url = resume.current.url;
            if (!url) {
                const body = await source();
                if (attempt !== run.current.generation) return;
                const result = await terminalRequest(endpoint, "POST", body);
                url = endpoint + "/" + result.sessionId;
                if (attempt !== run.current.generation) { await terminalRequest(url, "DELETE"); return; }
                terminal.current?.reset();
                if (result.command) terminal.current?.writeln(result.command);
                resume.current = { url, cursor: "0-0" };
            }
            session.current = url;
            setConnected(true);
            setBusy(false);
            fit.current?.fit();
            const term = terminal.current;
            if (term) { send({ cols: Math.min(500, Math.max(2, term.cols)), rows: Math.min(500, Math.max(2, term.rows)) }); term.focus(); }
            let cursor = resume.current.cursor;
            while (attempt === run.current.generation && session.current === url) {
                const next = await terminalRequest(url + "?wait=1&cursor=" + encodeURIComponent(cursor), "GET");
                if (attempt !== run.current.generation) break;
                if (next.output) terminal.current?.write(Uint8Array.from(atob(next.output), char => char.charCodeAt(0)));
                cursor = resume.current.cursor = next.cursor;
                if (next.status === "closed" || next.status === "expired") {
                    resume.current.url = "";
                    session.current = "";
                    setConnected(false);
                    setState(next.status === "expired" ? "会话已过期" : "已关闭");
                    break;
                }
                setState(next.status === "queued" ? "等待终端" : "已连接");
            }
        } catch (error) {
            if (attempt === run.current.generation) {
                session.current = "";
                if ([403, 404, 410].includes(error.status)) resume.current.url = "";
                setFailure(errorText(error));
                setState("已断开");
                setConnected(false);
            }
        } finally {
            if (attempt === run.current.generation) setBusy(false);
        }
    }

    async function stop() {
        const url = session.current;
        if (!url) return;
        run.current.generation++;
        resume.current.url = "";
        setBusy(true);
        setFailure("");
        session.current = "";
        try {
            await terminalRequest(url, "DELETE");
            if (mounted.current) setState("已关闭");
        } catch (error) {
            if (mounted.current) { setFailure(errorText(error)); setState("已断开"); }
        } finally {
            if (mounted.current) { setConnected(false); setBusy(false); }
        }
    }

    return <section className="terminal-panel" aria-label="交互终端">
        <div className="terminal-toolbar"><span role="status">{state}</span>
            {connected ? <button onClick={stop} disabled={busy}>关闭会话</button> : <button onClick={start} disabled={busy || disabled}>{state === "已断开" || state === "会话已过期" ? "重新连接" : "连接终端"}</button>}</div>
        {failure && <Status error={failure}/>}
        <div className="terminal-screen" ref={host}/>
    </section>;
}
