import { useEffect, useMemo, useReducer } from "react";
import { fetchProjectWorkspace, ProjectWorkspace, saveProjectWorkspace, WorkspaceSource } from "../api/client";

type Files = Record<string, string>;
interface State {
    files: Files;
    initial: Files;
    token?: WorkspaceSource;
    dirty: boolean;
    error: string;
    writing?: Promise<ProjectWorkspace>;
    epoch: number;
    closed: boolean;
    loading: boolean;
    request: number;
}
function version(data: ProjectWorkspace): WorkspaceSource {
    return {
        workspaceVersion: data.version,
        workspaceRevisions: Object.fromEntries(data.files.map(file => [file.path, file.revision])),
    };
}

export function useBundleWorkspace(exam: number, id: number, draft: string, finished: boolean, initial?: Files | null, legacy?: Files) {
    const [, redraw] = useReducer(count => count + 1, 0);
    const key = draft + "-project-" + id;
    const state = useMemo<State>(() => ({
        initial: initial || {}, files: {}, dirty: false, closed: false, error: "", epoch: 0, loading: true, request: 0,
    // 按考生、考试、题目隔离未保存的本地状态。
    // eslint-disable-next-line react-hooks/exhaustive-deps
    }), [key, initial]);
    const notify = () => { if (!state.closed) redraw(); };
    const backup = () => {
        try {
            if (state.dirty) sessionStorage.setItem(key, JSON.stringify({ files: state.files, token: state.token }));
            else sessionStorage.removeItem(key);
        } catch { state.error = "草稿空间不足，请立即保存"; }
    };
    const refresh = async (initial = false) => {
        if (!id || state.closed || state.dirty || state.writing) return;
        const seq = ++state.request;
        try {
            const data = await fetchProjectWorkspace(exam, id);
            if (state.closed || seq !== state.request || state.dirty) return;
            state.files = Object.fromEntries(data.files.map(f => [f.path, f.content]));
            state.token = version(data);
            state.epoch++;
            state.error = "";
            if (initial && !finished) {
                const local = JSON.parse(sessionStorage.getItem(key) || "null");
                if (local && local.files && local.token) {
                    state.dirty = true;
                    if (JSON.stringify(local.token) !== JSON.stringify(state.token)) {
                        state.error = "版本冲突，已保留本页草稿";
                    }
                    state.token = local.token;
                    state.files = local.files;
                } else if (legacy && state.token.workspaceVersion === 1 && data.files.every(row => row.revision === 1)) {
                    // 旧工作台的本地草稿只在尚未编辑的工作区中恢复一次。
                    const prefix = "p" + id + "/";
                    const restored = { ...state.files };
                    for (const row of data.files) {
                        const text = legacy[prefix + row.path] ?? legacy[row.path];
                        if (typeof text === "string" && text !== row.content) {
                            restored[row.path] = text;
                            state.dirty = true;
                        }
                    }
                    if (state.dirty) { state.files = restored; backup(); }
                }
            }
        } catch (e) { state.error = e.message; }
        finally { state.loading = false; notify(); }
    };
    const snapshot = async (): Promise<{bundleSnapshot: WorkspaceSource}> => {
        if (!state.token || state.closed) throw Error("工程工作区尚未加载");
        while (state.dirty) {
            if (state.writing) {
                await state.writing;
                continue;
            }
            const sent = state.files;
            state.error = "";
            const changes = Object.fromEntries(Object.entries(sent).filter(([path, text]) => state.initial[path] !== text));
            state.writing = saveProjectWorkspace(exam, id, changes, state.token, true);
            notify();
            try {
                const data = await state.writing;
                state.token = version(data);
                state.dirty = sent !== state.files;
                backup();
            } catch (e) {
                state.error = e.status === 409 ? "版本冲突，已保留本页草稿" : e.message;
                throw e;
            } finally {
                state.writing = undefined;
                notify();
            }
        }
        if (state.closed) throw Error("已切换题目");
        return { bundleSnapshot: state.token };
    };
    const update = (files: Files, reset = false) => {
        if (!state.token || state.closed || finished) return;
        state.request++;
        state.files = files;
        state.dirty = true;
        if (!state.error.includes("冲突")) state.error = "";
        if (reset) state.epoch++;
        backup();
        notify();
    };
    useEffect(() => {
        state.closed = false;
        if (id) refresh(true);
        return () => { state.closed = true; };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [state]);
    useEffect(() => {
        if (!state.dirty || state.error || finished) return;
        const timer = window.setTimeout(() => { snapshot().catch(() => {}); }, 800);
        return () => window.clearTimeout(timer);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [state, state.files, state.dirty, state.error, finished]);

    const recover = () => {
        if (state.dirty) {
            const link = document.createElement("a");
            link.href = URL.createObjectURL(new Blob([JSON.stringify(state.files, null, 2)], {type:"application/json"}));
            link.download = "draft-" + id + ".json";
            link.click();
            window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
            if (!window.confirm("已导出本页草稿。确认放弃本地修改并加载服务器版本？")) return;
            state.dirty = false;
            backup();
        }
        state.loading = true;
        notify();
        refresh();
    };
    return {
        files: state.files, snapshot, refresh, update, recover, epoch: state.epoch,
        ready: !!state.token && !state.loading, error: state.error,
        status: state.error || (state.loading ? "加载中…" : state.writing ? "保存中…" : state.dirty ? "待保存" : "已保存"),
    };
}
