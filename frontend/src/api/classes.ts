import { ApiError, getToken } from "./client";
import { Urls } from "./urls";

export interface ClassMemberInfo {
    id: number;
    username: string;
    nickname: string;
    joinedAt?: string | null;
}

export interface CourseClass {
    id: number;
    name: string;
    inviteCode?: string;
    owner: string;
    ownerUsername: string;
    memberCount: number;
    members?: ClassMemberInfo[];
    created: string | null;
    updated: string | null;
}

export interface StudentSearchResult {
    id: number;
    username: string;
    nickname: string;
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
        throw new ApiError((json as { message?: string }).message || "请求失败。", response.status);
    }
    return json as T;
}

export function fetchClasses(): Promise<{ classes: CourseClass[] }> {
    return request(Urls.classes);
}

export function createClass(name: string): Promise<CourseClass> {
    return request(Urls.classes, { method: "POST", body: { name } });
}

export function fetchClass(classId: number): Promise<CourseClass> {
    return request(Urls.classDetail(classId));
}

export function regenerateClassCode(classId: number): Promise<CourseClass> {
    return request(Urls.classInviteCode(classId), { method: "POST" });
}

export function addClassMembers(classId: number, usernames: string[]): Promise<{
    message: string;
    added: number;
    memberCount: number;
    class: CourseClass;
}> {
    return request(Urls.classMembers(classId), { method: "POST", body: { usernames } });
}

export function removeClassMember(classId: number, studentId: number): Promise<{
    message: string;
    class: CourseClass;
}> {
    return request(Urls.classMember(classId, studentId), { method: "DELETE" });
}

export function joinClass(code: string): Promise<{ message: string; class: CourseClass }> {
    return request(Urls.classJoin, { method: "POST", body: { code } });
}

export function searchStudents(keyword: string): Promise<{ students: StudentSearchResult[] }> {
    return request(`${Urls.classStudents}?keyword=${encodeURIComponent(keyword)}`);
}
