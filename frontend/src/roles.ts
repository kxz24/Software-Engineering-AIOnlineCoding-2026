export type Role = "student" | "teacher" | "admin";

const labels: Record<Role, string> = { student: "学生", teacher: "教师", admin: "管理员" };

export function roleLabel(role: Role) {
    return labels[role];
}

export function roleHome(role: Role) {
    return role === "student" ? "/exams" : "/manage";
}
