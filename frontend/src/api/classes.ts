import { ApiError, getToken, request } from "./client";
import { Urls } from "./urls";

export interface ClassMemberInfo {
    id: number;
    username: string;
    nickname: string;
    joinedAt?: string | null;
}

export interface CourseStats {
    examCount: number;
    practiceCount: number;
    practiceDone: number;
    practicePending: number;
    discussionCount: number;
    myDiscussionCount: number;
    materialCount: number;
}

export interface CourseMaterial {
    id: number;
    title: string;
    description: string;
    url: string;
    fileName?: string;
    fileSize?: number;
    fileType?: string;
    hasFile?: boolean;
    createdBy: string;
    created: string | null;
    updated: string | null;
}

export interface CourseClass {
    id: number;
    name: string;
    status: "pending" | "approved" | "rejected";
    statusLabel: string;
    inviteCode?: string;
    owner: string;
    ownerUsername: string;
    memberCount: number;
    members?: ClassMemberInfo[];
    stats?: CourseStats;
    created: string | null;
    updated: string | null;
}

export interface StudentSearchResult {
    id: number;
    username: string;
    nickname: string;
}

export function fetchClasses(summary = false, signal?: AbortSignal): Promise<{ classes: CourseClass[] }> {
    return request(Urls.classes, { query: { summary: summary ? "1" : undefined }, signal });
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

export function fetchCourseMaterials(classId: number): Promise<{
    course: CourseClass;
    materials: CourseMaterial[];
}> {
    return request(Urls.classMaterials(classId));
}

export function createCourseMaterial(
    classId: number,
    payload: { title: string; url?: string; description?: string; file?: File | null }
): Promise<CourseMaterial> {
    if (!payload.file) {
        return request(Urls.classMaterials(classId), {
            method: "POST",
            body: { title: payload.title, url: payload.url, description: payload.description },
        });
    }
    const form = new FormData();
    form.append("title", payload.title);
    form.append("url", payload.url || "");
    form.append("description", payload.description || "");
    form.append("file", payload.file);
    return request(Urls.classMaterials(classId), { method: "POST", body: form });
}

export async function downloadCourseMaterial(
    classId: number,
    materialId: number,
    fileName: string
): Promise<void> {
    let response: Response;
    try {
        response = await fetch(Urls.classMaterialDownload(classId, materialId), {
            headers: { Authorization: getToken() || "" },
        });
    } catch (e) {
        throw new ApiError("无法连接后端服务。", 0);
    }
    if (!response.ok) {
        const json = await response.json().catch(() => ({}));
        throw new ApiError((json as { message?: string }).message || "下载失败。", response.status);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = fileName || "资料";
    link.click();
    URL.revokeObjectURL(url);
}

export function deleteCourseMaterial(classId: number, materialId: number): Promise<{ message: string }> {
    return request(Urls.classMaterialDetail(classId, materialId), { method: "DELETE" });
}

export function reviewClass(classId: number, action: "approve" | "reject"): Promise<CourseClass> {
    return request(Urls.classApproval(classId), { method: "PATCH", body: { action } });
}

export function joinClass(code: string): Promise<{ message: string; class: CourseClass }> {
    return request(Urls.classJoin, { method: "POST", body: { code } });
}

export function searchStudents(keyword: string): Promise<{ students: StudentSearchResult[] }> {
    return request(`${Urls.classStudents}?keyword=${encodeURIComponent(keyword)}`);
}
