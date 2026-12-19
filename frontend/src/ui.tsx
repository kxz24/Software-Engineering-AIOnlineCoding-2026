import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, UserSelf } from "./api/client";
import { fetchNotifications, fetchUnreadCount, markAllNotificationsRead, markNotificationRead } from "./api/notifications";
import { formatDateTime } from "./api/format";

export const UserContext = React.createContext<UserSelf | null>(null);

export function useResource<T>(load: (signal: AbortSignal) => Promise<T>, dependencies: React.DependencyList,
                               interval = 0, pending?: (data: T) => boolean) {
    const [data, setData] = useState<T>();
    const [error, setError] = useState("");
    const [timedOut, setTimedOut] = useState(false);
    const [revision, setRevision] = useState(0);
    const reload = React.useCallback(() => setRevision(value => value + 1), []);
    useEffect(() => {
        let active = true;
        let timer: number;
        let failures = 0;
        let since = 0;
        const controller = new AbortController();
        async function read() {
            let delay = interval;
            try {
                const next = await load(controller.signal);
                if (!active) return;
                failures = 0;
                setData(next);
                setError("");
                if (pending && pending(next)) {
                    if (!since) since = Date.now();
                    const expired = Date.now() - since >= 120000;
                    setTimedOut(expired);
                    delay = expired ? (interval ? Math.max(60000, interval) : 0) : 3000;
                } else {
                    since = 0;
                    setTimedOut(false);
                }
            } catch (failure) {
                if (!active) return;
                setError(errorText(failure));
                if (failure instanceof ApiError && failure.status === 401) {
                    window.dispatchEvent(new Event("session-expired"));
                    return;
                }
                if (pending || interval) delay = Math.min(60000, 3000 * Math.pow(2, failures++));
            }
            if (active && delay) timer = window.setTimeout(read, document.hidden ? Math.max(15000, delay) : delay);
        }
        read();
        if (pending) {
            window.addEventListener("focus", reload);
            window.addEventListener("online", reload);
        }
        return () => {
            active = false;
            controller.abort();
            clearTimeout(timer);
            window.removeEventListener("focus", reload);
            window.removeEventListener("online", reload);
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [...dependencies, revision, interval]);
    return { data, error, reload, timedOut };
}

export function errorText(error: unknown) {
    return error instanceof Error ? error.message : String(error);
}

export function useAction() {
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState("");
    const [failure, setFailure] = useState("");
    const lock = useRef(false);
    async function run(action: () => Promise<unknown>, success = "") {
        if (lock.current) return;
        lock.current = true;
        setBusy(true);
        setMessage("");
        setFailure("");
        try {
            await action();
            setMessage(success);
        } catch (error) {
            setFailure(errorText(error));
            if (error instanceof ApiError && error.status === 401) {
                window.dispatchEvent(new Event("session-expired"));
            }
        } finally {
            lock.current = false;
            setBusy(false);
        }
    }
    const feedback = failure ? <p className="feedback error" role="alert">{failure}</p>
        : message ? <p className="feedback" role="status">{message}</p> : null;
    return { run, busy, feedback };
}

export function Status({ error, retry, children }: { error?: string; retry?: () => void; children?: React.ReactNode }) {
    return <div className={error ? "feedback error" : "feedback"} role={error ? "alert" : "status"}>
        {error || children || "加载中…"} {error && retry && <button className="text-button" onClick={retry}>重试</button>}
    </div>;
}

export function PageHead({ title, children }: { title: string; children?: React.ReactNode }) {
    return <header className="page-heading"><h1>{title}</h1>{children && <div className="actions">{children}</div>}</header>;
}

export function Field({ label, children }: { label: string; children: React.ReactNode }) {
    return <label className="field"><span>{label}</span>{children}</label>;
}

export function Table({ headings, children, empty }: { headings: string[]; children: React.ReactNode; empty?: string }) {
    return <div className="table-scroll"><table><thead><tr>{headings.map((heading, index) =>
        <th key={index} scope="col">{heading}</th>)}</tr></thead><tbody>{React.Children.count(children) ? children :
        <tr><td className="empty" colSpan={headings.length}>{empty || "暂无记录"}</td></tr>}</tbody></table></div>;
}

export function Modal({ title, close, children }: { title: string; close: () => void; children: React.ReactNode }) {
    const dialog = useRef<HTMLDialogElement>(null);
    const closeRef = useRef(close);
    closeRef.current = close;
    useEffect(() => {
        const previous = document.activeElement as HTMLElement | null;
        const element = dialog.current!;
        function cancel(event: Event) { event.preventDefault(); closeRef.current(); }
        element.addEventListener("cancel", cancel);
        element.showModal();
        return () => { element.removeEventListener("cancel", cancel); element.close(); previous?.focus(); };
    }, []);
    return <dialog ref={dialog} aria-label={title}
        onClick={event => { if (event.target === dialog.current) close(); }}>
        <section className="modal-content">
            <header><h2>{title}</h2><button type="button" className="icon-button" aria-label="关闭" onClick={close}>×</button></header>
            {children}
        </section>
    </dialog>;
}

export const examStates: Record<string, string> = { upcoming: "待开始", ongoing: "进行中", finished: "已结束", draft: "草稿", published: "已发布", archived: "已归档" };
export const levels: Record<string, string> = { easy: "简单", medium: "中等", hard: "困难" };

export function Dates({ start, end }: { start: string | null; end: string | null }) {
    return <span className="time-range">{formatDateTime(start)}<span>至 {formatDateTime(end)}</span></span>;
}

export function NoticeCenter() {
    const [open, setOpen] = useState(false);
    const [page, setPage] = useState(1);
    const unread = useResource(fetchUnreadCount, [], 30000);
    return <>
        <button className="text-button" type="button" onClick={() => setOpen(true)}>通知{unread.data?.unreadCount ? " (" + unread.data.unreadCount + ")" : ""}</button>
        {open && <NoticeDialog page={page} setPage={setPage} close={() => setOpen(false)} refresh={unread.reload}/>}
    </>;
}

function NoticeDialog({ page, setPage, close, refresh }: { page: number; setPage: (value: number) => void; close: () => void; refresh: () => void }) {
    const list = useResource(() => fetchNotifications(page), [page]);
    const action = useAction();
    return <Modal title="通知" close={close}>
        {action.feedback}
        {list.error && <Status error={list.error} retry={list.reload}/>}
        {list.data ? <>
            {!!list.data.unreadCount && <button type="button" disabled={action.busy} onClick={() => action.run(async () => {
                await markAllNotificationsRead(); list.reload(); refresh();
            })}>全部标为已读</button>}
            <ul className="record-list">{list.data.notifications.map(item => <li key={item.id}>
                {item.link.startsWith("/") && !item.link.startsWith("//") ?
                    <Link to={item.link} onClick={() => {
                        if (!item.read) markNotificationRead(item.id).then(refresh).catch(refresh);
                        close();
                    }}>{item.title}</Link> : <strong>{item.title}</strong>}
                {!item.read && <span className="state active">未读</span>}
                <p>{item.content}</p>
                <time>{formatDateTime(item.created)}</time>
            </li>)}</ul>
            {!list.data.notifications.length && <Status>暂无通知</Status>}
            <Pager page={page} previous={list.data.pagination.hasPrevious} next={list.data.pagination.hasNext} change={setPage}/>
        </> : !list.error && <Status/>}
    </Modal>;
}

export function Pager({ page, previous, next, change }: { page: number; previous: boolean; next: boolean; change: (page: number) => void }) {
    if (page === 1 && !next) return null;
    return <nav className="actions page-nav" aria-label="分页">
        <button disabled={!previous} onClick={() => change(page - 1)}>上一页</button>
        <span>第 {page} 页</span>
        <button disabled={!next} onClick={() => change(page + 1)}>下一页</button>
    </nav>;
}

export function value(form: HTMLFormElement, field: string) {
    return String(new FormData(form).get(field) ?? "");
}
