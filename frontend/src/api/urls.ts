/**
 * 后端接口地址。
 * 开发时由 package.json 的 proxy 转发到 127.0.0.1:8000，
 * 部署后由 Nginx 把 /api/v1 转发到后端容器。
 */
export const Urls = {
    register: "/api/v1/register", // POST
    login: "/api/v1/login", // PATCH
    logout: "/api/v1/logout", // PATCH
    user: "/api/v1/user", // GET
    profile: "/api/v1/profile", // GET / PATCH 个人中心
    profilePassword: "/api/v1/profile/password", // PATCH 修改密码
    passwordForgot: "/api/v1/password/forgot", // POST 申请重置验证码
    passwordReset: "/api/v1/password/reset", // POST 验证码重置密码
    notifications: "/api/v1/notifications", // GET 站内通知
    notificationsUnread: "/api/v1/notifications/unread-count", // GET 未读数
    notificationsReadAll: "/api/v1/notifications/read-all", // POST 全部已读
    notificationRead: (notificationId: number) =>
        `/api/v1/notifications/${notificationId}/read`, // PATCH 单条已读

    users: "/api/v1/users", // GET 管理员列表 / POST 创建
    usersImport: "/api/v1/users/import", // POST 批量导入
    userDetail: (userId: number) => `/api/v1/users/${userId}`, // GET / PATCH
    audit: "/api/v1/audit", // GET 管理员

    problems: "/api/v1/problems", // GET 教师列表 / POST 创建
    projectImport: "/api/v1/problems/import-project", // POST ZIP
    projectPrepare: (problemId: number) => `/api/v1/problems/${problemId}/prepare`,
    problemDetail: (problemId: number) => `/api/v1/problems/${problemId}`, // GET / PATCH / DELETE
    problemSampleImport: "/api/v1/problems/samples/import", // POST multipart 批量用例

    exams: "/api/v1/exams", // GET 教师 / POST 创建
    examDetail: (examId: number) => `/api/v1/exams/${examId}`, // GET / PATCH / DELETE
    examProblems: (examId: number) => `/api/v1/exams/${examId}/problems`, // PUT 组卷
    examCandidates: (examId: number) => `/api/v1/exams/${examId}/candidates`, // PUT 名单
    examAction: (examId: number, action: "publish" | "withdraw" | "archive") =>
        `/api/v1/exams/${examId}/${action}`, // POST 状态流转
    examSubmissions: (examId: number) => `/api/v1/exams/${examId}/submissions`, // GET 提交记录

    myExams: "/api/v1/my/exams", // GET 学生
    myExamDetail: (examId: number) => `/api/v1/my/exams/${examId}`, // GET
    myExamSubmissions: (examId: number) => `/api/v1/my/exams/${examId}/submissions`, // GET
    sampleRuns: (examId: number, problemId: number) =>
        `/api/v1/my/exams/${examId}/problems/${problemId}/sample-runs`,
    mySubmission: (examId: number, problemId: number) =>
        `/api/v1/my/exams/${examId}/problems/${problemId}/submissions`, // GET / POST
    projectWorkspace: (examId: number, problemId: number) =>
        `/api/v1/my/exams/${examId}/problems/${problemId}/project-workspace`,
    projectAsset: (examId: number, problemId: number, asset: string) =>
        `/api/v1/my/exams/${examId}/problems/${problemId}/project-files/${asset}`,

    submissionDetail: (submissionId: number) =>
        `/api/v1/submissions/${submissionId}`, // GET 单条提交详情（轮询判题结果）
};
