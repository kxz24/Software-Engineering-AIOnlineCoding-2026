/**
 * 站内通知接口。
 */
import { request } from "./client";
import { Urls } from "./urls";

export interface NotificationItem {
    id: number;
    type: "reply" | "like" | "report" | "report_result" | "system";
    title: string;
    content: string;
    link: string;
    actor: string;
    read: boolean;
    created: string;
}

export interface NotificationPage {
    page: number;
    pageSize: number;
    total: number;
    pageCount: number;
    hasPrevious: boolean;
    hasNext: boolean;
}

export function fetchNotifications(page: number = 1, pageSize: number = 8): Promise<{
    notifications: NotificationItem[];
    pagination: NotificationPage;
    unreadCount: number;
}> {
    return request(`${Urls.notifications}?page=${page}&pageSize=${pageSize}`);
}

export function fetchUnreadCount(): Promise<{ unreadCount: number }> {
    return request(Urls.notificationsUnread);
}

export function markNotificationRead(notificationId: number): Promise<{
    notification: NotificationItem;
    unreadCount: number;
}> {
    return request(Urls.notificationRead(notificationId), { method: "PATCH" });
}

export function markAllNotificationsRead(): Promise<{
    message: string;
    count: number;
    unreadCount: number;
}> {
    return request(Urls.notificationsReadAll, { method: "POST" });
}
