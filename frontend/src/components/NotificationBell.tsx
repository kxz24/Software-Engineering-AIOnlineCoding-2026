import React, { useEffect, useRef, useState } from "react";
import { useHistory } from "react-router-dom";
import { Icon } from "./Icon";
import { formatDateTime } from "../api/format";
import {
    NotificationItem,
    fetchNotifications,
    fetchUnreadCount,
    markAllNotificationsRead,
    markNotificationRead,
} from "../api/notifications";

const TypeLabels: Record<string, string> = {
    reply: "回复",
    like: "点赞",
    report: "举报",
    report_result: "举报处理",
    system: "系统",
};

/**
 * 顶部通知铃铛：30 秒轮询未读数，打开时加载最新一页，点击条目跳转并标记已读。
 */
export function NotificationBell() {
    const history = useHistory();
    const [open, setOpen] = useState(false);
    const [unread, setUnread] = useState(0);
    const [items, setItems] = useState<NotificationItem[]>([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const rootRef = useRef<HTMLDivElement>(null);

    const loadCount = () => {
        fetchUnreadCount()
            .then(result => setUnread(result.unreadCount))
            .catch(() => {
                // 通知失败不影响主流程
            });
    };

    useEffect(() => {
        loadCount();
        const timer = window.setInterval(loadCount, 30000);
        window.addEventListener("focus", loadCount);
        return () => {
            window.clearInterval(timer);
            window.removeEventListener("focus", loadCount);
        };
    }, []);

    useEffect(() => {
        if (!open) {
            return;
        }
        const handleClick = (event: MouseEvent) => {
            if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
                setOpen(false);
            }
        };
        document.addEventListener("mousedown", handleClick);
        return () => document.removeEventListener("mousedown", handleClick);
    }, [open]);

    const openPanel = () => {
        const next = !open;
        setOpen(next);
        if (!next) {
            return;
        }
        setLoading(true);
        setError(null);
        fetchNotifications(1, 8)
            .then(result => {
                setItems(result.notifications);
                setUnread(result.unreadCount);
            })
            .catch(e => setError(e.message))
            .finally(() => setLoading(false));
    };

    const handleItem = (item: NotificationItem) => {
        const go = () => {
            setOpen(false);
            if (item.link) {
                history.push(item.link);
            }
        };
        if (item.read) {
            go();
            return;
        }
        markNotificationRead(item.id)
            .then(result => {
                setUnread(result.unreadCount);
                setItems(current => current.map(entry =>
                    entry.id === item.id ? result.notification : entry));
                go();
            })
            .catch(() => go());
    };

    const handleReadAll = () => {
        markAllNotificationsRead()
            .then(() => {
                setUnread(0);
                setItems(current => current.map(entry => ({ ...entry, read: true })));
            })
            .catch(e => setError(e.message));
    };

    return (
        <div className="notification-root" ref={rootRef}>
            <span className="icon-btn plain notification-trigger"
                  title="通知"
                  onClick={openPanel}>
                <Icon name="bell" size={15}/>
                {unread > 0 && (
                    <span className="notification-dot">{unread > 99 ? "99+" : unread}</span>
                )}
            </span>
            {open && (
                <div className="notification-panel">
                    <div className="notification-head">
                        <span className="strong">通知</span>
                        <span className="muted" style={{ fontSize: 10.5 }}>
                            {unread > 0 ? `${unread} 条未读` : "暂无未读"}
                        </span>
                        {unread > 0 && (
                            <span className="link" style={{ marginLeft: "auto", fontSize: 10.5 }}
                                  onClick={handleReadAll}>
                                全部已读
                            </span>
                        )}
                    </div>
                    {loading && (
                        <div className="notification-empty muted">加载中…</div>
                    )}
                    {error && (
                        <div className="notification-empty" style={{ color: "var(--danger)" }}>{error}</div>
                    )}
                    {!loading && !error && items.length === 0 && (
                        <div className="notification-empty muted">暂无通知</div>
                    )}
                    {!loading && !error && items.map(item => (
                        <div key={item.id}
                             className={"notification-item" + (item.read ? " read" : "")}
                             onClick={() => handleItem(item)}>
                            <div className="notification-item-title">
                                <span className={"badge " + (
                                    item.type === "report" ? "red" :
                                    item.type === "like" ? "amber" : "blue"
                                )}>
                                    {TypeLabels[item.type] || item.type}
                                </span>
                                <span className="strong">{item.title}</span>
                            </div>
                            {item.content && (
                                <div className="notification-content">{item.content}</div>
                            )}
                            <div className="notification-time">
                                {item.actor && `${item.actor} · `}{formatDateTime(item.created)}
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
