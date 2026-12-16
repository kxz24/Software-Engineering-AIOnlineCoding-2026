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
    classes: "/api/v1/classes", // GET 列表 / POST 创建
    classJoin: "/api/v1/classes/join", // POST 学生加入
    classStudents: "/api/v1/classes/students", // GET 教师搜索学生
    classDetail: (classId: number) => `/api/v1/classes/${classId}`,
    classMembers: (classId: number) => `/api/v1/classes/${classId}/members`,
    classMember: (classId: number, studentId: number) => `/api/v1/classes/${classId}/members/${studentId}`,
    classInviteCode: (classId: number) => `/api/v1/classes/${classId}/invite-code`,
    classApproval: (classId: number) => `/api/v1/classes/${classId}/approval`,
    classMaterials: (classId: number) => `/api/v1/classes/${classId}/materials`,
    classMaterialDetail: (classId: number, materialId: number) =>
        `/api/v1/classes/${classId}/materials/${materialId}`,
    classMaterialDownload: (classId: number, materialId: number) =>
        `/api/v1/classes/${classId}/materials/${materialId}/download`,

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
    myExamFinish: (examId: number) => `/api/v1/my/exams/${examId}/finish`, // POST 结束考试
    myExamDrafts: (examId: number) => `/api/v1/my/exams/${examId}/drafts`, // GET 服务端草稿
    myExamDraft: (examId: number, problemId: number) =>
        `/api/v1/my/exams/${examId}/problems/${problemId}/draft`, // GET / PUT 单题草稿
    mySubmission: (examId: number, problemId: number) =>
        `/api/v1/my/exams/${examId}/problems/${problemId}/submissions`, // GET / POST
    projectWorkspace: (examId: number, problemId: number) =>
        `/api/v1/my/exams/${examId}/problems/${problemId}/project-workspace`,
    projectAsset: (examId: number, problemId: number, asset: string) =>
        `/api/v1/my/exams/${examId}/problems/${problemId}/project-files/${asset}`,

    submissionDetail: (submissionId: number) =>
        `/api/v1/submissions/${submissionId}`, // GET 单条提交详情（轮询判题结果）
};

/**
 * 前端页面路由。
 *
 * 与 docs/prototype/页面跳转对照表.md 的页面编号一一对应：
 *   02 我的考试 / 03 考试须知 / 04 做题工作台 / 05 提交结果 / 06 成绩报告
 *   07 考试管理 / 08 创建考试 / 09 题目配置 / 10 监考中心
 */
export const Routes = {
    login: "/login",
    register: "/register",
    forgotPassword: "/forgot-password",

    examList: "/exams",
    examPrecheck: (examId: string | number) => `/exams/${examId}/precheck`,
    examWorkbench: (examId: string | number) => `/exams/${examId}/workbench`,
    examResult: (examId: string | number) => `/exams/${examId}/result`,
    examReport: (examId: string | number) => `/exams/${examId}/report`,
    /** 成绩报告首页：列出可查看报告的考试 */
    reports: "/reports",
    /** 个人中心（学生 / 教师 / 管理员） */
    account: "/account",
    /** 课程（学生） */
    classes: "/classes",
    courseDetail: (courseId: string | number) => `/courses/${courseId}`,
    /** 课程管理（教师 / 管理员） */
    manageClasses: "/manage/classes",
    /** 学生端自由练习 */
    practice: "/practice",
    practiceProblem: (problemId: string | number) => `/practice/${problemId}`,

    examManage: "/manage",
    examCreate: "/manage/new",
    examEdit: (examId: string | number) => `/manage/${examId}/edit`,
    problemConfig: (examId: string | number) => `/manage/${examId}/problems`,
    examReviews: (examId: number, sessionId?: number) =>
        `/manage/${examId}/reviews${sessionId ? "/" + sessionId : ""}`,
    /** 监考中心首页：选择要监考的考试 */
    proctorHome: "/manage/proctor",
    proctor: (examId: string | number) => `/manage/${examId}/proctor`,

    /** 题库管理（教师 / 管理员） */
    problemBank: "/manage/problems",
    /** 账号管理（管理员） */
    accounts: "/manage/accounts",
    /** 评论举报审核（教师 / 管理员） */
    commentReports: "/manage/comment-reports",
};
