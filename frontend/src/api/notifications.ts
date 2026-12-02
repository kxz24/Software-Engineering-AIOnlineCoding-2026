/**
 * 站内通知接口。
 */
import { ApiError, getToken } from "./client";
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

async function request<T>(url: string, options: {
    method?: string;
    body?: unknown;
} = {}): Promise<T> {
    let response: Response;
    try {
        response = await fetch(url, {
            method: options.method || "GET",
            headers: {
                "Content-Type": "application/json",
                "Authorization": getToken() || "",
            },
            body: options.body === undefined ? undefined : JSON.stringify(options.body),
        });
    } catch (e) {
        throw new ApiError("无法连接后端服务。", 0);
    }
    const json = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new ApiError((json as { message?: string }).message || "通知请求失败。", response.status);
    }
    return json as T;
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
