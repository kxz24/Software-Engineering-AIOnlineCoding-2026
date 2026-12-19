import { useEffect, useMemo, useReducer, useRef } from "react";
import { examDraft, fetchProjectWorkspace, saveProjectWorkspace, WorkspaceSource } from "../api/client";

type Files = Record<string, string>;
interface Copy { files: Files; token: WorkspaceSource }
interface State {
    files: Files;
    token?: WorkspaceSource;
    dirty: boolean;
    error: string;
    writing?: Promise<Copy>;
    closed: boolean;
    request: number;
    firstEdit: number;
    failures: number;
    retryAt: number;
    storageError: boolean;
    conflict: boolean;
    slot: string;
    previous: string | null;
    checked: boolean;
}
export function stored<T>(key: string, fallback: T): T {
    try { return JSON.parse(localStorage.getItem(key) || "null") || fallback; }
    catch { return fallback; }
}

export function draftSlots(key: string) {
    try { return Object.keys(localStorage).filter(name => name.startsWith(key + ":pending:")); }
    catch { return []; }
}

function equal(a: Files, b: Files) {
    return Object.keys(a).length === Object.keys(b).length && Object.keys(a).every(path => a[path] === b[path]);
}

export function useBundleWorkspace(exam: number, id: number, draft: string, finished: boolean,
                                   initial?: Files | null, legacy?: Files, language?: string, visible = true) {
    const [, redraw] = useReducer(count => count + 1, 0);
    const key = draft + "-project-" + id;
    const shown = useRef(visible);
    shown.current = visible;
    const base = Object.keys(initial || {})[0];
    const state = useMemo<State>(() => {
        const slots = draftSlots(key);
        let slot = "";
        let saved;
        try {
            slot = sessionStorage.getItem(key + ":slot") || "";
            saved = JSON.parse(sessionStorage.getItem(key) || "null");
        } catch { /* 仍可使用持久草稿 */ }
        if (!slots.includes(slot) && !saved) slot = slots.sort().pop() || "";
        const pending = saved || stored<Copy | null>(slot, null);
        const copy = pending || stored<Copy | null>(key, null);
        return {
            files: copy?.files || initial || {}, token: copy?.token, dirty: !!pending, closed: false,
            error: "", request: 0, firstEdit: 0, failures: 0, retryAt: 0, checked: false,
            storageError: false, conflict: false, slot, previous: pending ? JSON.stringify(pending) : null,
        };
    }, [key, initial]);
    const notify = () => { if (!state.closed) redraw(); };
    function backup() {
        const copy = JSON.stringify({ files: state.files, token: state.token });
        try {
            // 复制标签页也会复制 sessionStorage。若原标签已继续输入，改用独立的备份。
            if (state.slot && localStorage.getItem(state.slot) !== state.previous) state.slot = "";
            if (state.dirty) {
                if (!state.slot) state.slot = key + ":pending:" + Date.now() + ":" + Math.random();
                localStorage.setItem(state.slot, copy);
                state.previous = copy;
                sessionStorage.setItem(key + ":slot", state.slot);
                sessionStorage.setItem(key, copy);
            } else {
                if (state.slot) localStorage.removeItem(state.slot);
                state.slot = "";
                state.previous = null;
                sessionStorage.removeItem(key);
                sessionStorage.removeItem(key + ":slot");
                localStorage.setItem(key, copy);
            }
            state.storageError = false;
        } catch {
            state.storageError = true;
            if (state.dirty) {
                try { sessionStorage.setItem(key, copy); } catch { /* 保留内存中的编辑 */ }
            }
        }
    }
    async function transfer(copy?: Copy): Promise<Copy> {
        if (language) {
            const { draft: remote } = await examDraft(exam, id, copy && {
                code: copy.files[base], language, version: copy.token.workspaceVersion,
            });
            return { files: { [base]: remote?.code ?? initial![base] },
                token: { workspaceVersion: remote?.version || 0, workspaceRevisions: {} } };
        }
        const data = copy ? await saveProjectWorkspace(exam, id,
            Object.fromEntries(Object.entries(copy.files).filter(([path, text]) => initial?.[path] !== text)), copy.token)
            : await fetchProjectWorkspace(exam, id);
        return { files: Object.fromEntries(data.files.map(f => [f.path, f.content])),
            token: { workspaceVersion: data.version,
                workspaceRevisions: Object.fromEntries(data.files.map(file => [file.path, file.revision])) } };
    }
    function failure(e: any) {
        state.conflict = state.conflict || e.status === 409;
        state.error = e.status === 0 ? "仅本地保存" : "保存失败";
        state.retryAt = Date.now() + Math.min(60000, 2000 * Math.pow(2, state.failures++));
        if (e.status === 401 && !state.closed) window.dispatchEvent(new Event("session-expired"));
        notify();
    }
    async function snapshot(): Promise<{ bundleSnapshot: WorkspaceSource }> {
        if (!state.token || finished || state.closed) throw Error("工作区不可用");
        while (state.dirty) {
            if (state.conflict) throw Error("版本冲突");
            if (!navigator.onLine) throw Error("仅本地保存");
            if (state.writing) { await state.writing; continue; }
            const sent = state.files;
            state.request++;
            state.error = "";
            state.writing = transfer({ files: sent, token: state.token });
            notify();
            try {
                const data = await state.writing;
                state.token = data.token;
                state.dirty = sent !== state.files;
                state.firstEdit = 0;
                state.failures = state.retryAt = 0;
                state.checked = true;
                backup();
            } catch (e) {
                failure(e);
                throw e;
            } finally {
                state.writing = undefined;
                notify();
            }
        }
        return { bundleSnapshot: state.token };
    }
    async function refresh(choice?: "local" | "server") {
        if (!id || state.closed || finished || state.writing || (state.conflict && !choice)) return;
        const seq = ++state.request;
        try {
            const remote = await transfer();
            if (state.closed || seq !== state.request) return;
            if (!state.checked && !state.token && legacy && !choice) {
                const files = { ...remote.files };
                for (const path of Object.keys(files)) {
                    const text = legacy["p" + id + "/" + path] ?? legacy[path];
                    if (typeof text === "string") files[path] = text;
                }
                if (!equal(files, remote.files)) {
                    state.files = files;
                    state.dirty = true;
                    if (remote.token.workspaceVersion === (language ? 0 : 1) &&
                        Object.values(remote.token.workspaceRevisions).every(v => v === 1)) state.token = remote.token;
                }
            }
            state.checked = true;
            state.failures = state.retryAt = 0;
            state.error = "";
            if (choice === "server" || !state.dirty || equal(state.files, remote.files)) {
                state.files = remote.files;
                state.dirty = false;
            } else if (!choice && JSON.stringify(remote.token) !== JSON.stringify(state.token)) {
                state.conflict = true;
                backup();
                return;
            }
            state.conflict = false;
            state.token = remote.token;
            backup();
            if (state.dirty) await snapshot().catch(() => undefined);
        } catch (e) { if (seq === state.request) failure(e); }
        finally { notify(); }
    }
    function update(files: Files) {
        if (state.closed || finished || (!state.token && !language)) return;
        if (!state.token) state.token = { workspaceVersion: 0, workspaceRevisions: {} };
        state.request++;
        state.files = files;
        state.dirty = true;
        if (!state.firstEdit) state.firstEdit = Date.now();
        backup();
        notify();
    }
    useEffect(() => {
        state.closed = false;
        if (!id || finished) return;
        const flush = () => { if (state.dirty && !state.conflict) snapshot().catch(() => undefined); };
        const reconnect = () => { if (navigator.onLine && (shown.current || state.dirty)) refresh(); };
        reconnect();
        window.addEventListener("online", reconnect);
        window.addEventListener("focus", reconnect);
        window.addEventListener("pagehide", flush);
        return () => {
            window.removeEventListener("pagehide", flush);
            window.removeEventListener("online", reconnect);
            window.removeEventListener("focus", reconnect);
            flush();
            state.closed = true;
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [state, finished, id]);
    useEffect(() => {
        if (!visible && state.dirty && !finished) snapshot().catch(() => undefined);
        if (visible && state.checked && navigator.onLine && !state.dirty) refresh();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [visible]);
    useEffect(() => {
        if ((!state.dirty && !state.error) || state.conflict || finished || state.writing || !navigator.onLine) return;
        const delay = Math.max(state.retryAt - Date.now(), Math.min(1400, state.firstEdit + 8000 - Date.now()), 0);
        const timer = window.setTimeout(() => {
            if (state.error || !state.checked) refresh();
            else snapshot().catch(() => undefined);
        }, delay);
        return () => window.clearTimeout(timer);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [state, state.files, state.dirty, state.retryAt, state.conflict, state.writing, finished]);
    return {
        files: state.files, snapshot, refresh, update, dirty: state.dirty,
        ready: !!state.token || !!language, error: state.error, conflict: state.conflict,
        status: state.conflict ? "版本冲突" : state.writing ? "保存中" : state.storageError ? "保存失败" :
            state.error || (state.dirty || !state.checked ? "仅本地保存" : "已保存"),
    };
}
