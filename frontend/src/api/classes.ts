import { request } from "./client";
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

export function joinClass(code: string): Promise<{ message: string; class: CourseClass }> {
    return request(Urls.classJoin, { method: "POST", body: { code } });
}

export function searchStudents(keyword: string): Promise<{ students: StudentSearchResult[] }> {
    return request(`${Urls.classStudents}?keyword=${encodeURIComponent(keyword)}`);
}
