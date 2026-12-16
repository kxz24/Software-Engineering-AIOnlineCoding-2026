/* 页面冒烟测试：用 mock 数据把每个页面渲染一遍，确保组件不抛异常。
 * 运行方式：npm test -- --watchAll=false */
import React from "react";
import ReactDOM from "react-dom";
import { Provider } from "react-redux";
import { MemoryRouter, Route } from "react-router-dom";
import { store } from "./store";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import { ExamListPage } from "./pages/student/ExamListPage";
import { PrecheckPage } from "./pages/student/PrecheckPage";
import { WorkbenchPage } from "./pages/student/WorkbenchPage";
import { ResultPage } from "./pages/student/ResultPage";
import { ReportPage } from "./pages/student/ReportPage";
import { ReportsPage } from "./pages/student/ReportsPage";
import { PracticeListPage } from "./pages/student/PracticeListPage";
import { PracticePage } from "./pages/student/PracticePage";
import { StudentClassesPage } from "./pages/student/StudentClassesPage";
import { StudentCoursePage } from "./pages/student/StudentCoursePage";
import { AccountPage } from "./pages/AccountPage";
import { ExamManagePage } from "./pages/teacher/ExamManagePage";
import { ExamCreatePage } from "./pages/teacher/ExamCreatePage";
import { ProblemConfigPage } from "./pages/teacher/ProblemConfigPage";
import { ProctorPage } from "./pages/teacher/ProctorPage";
import { ProblemBankPage } from "./pages/teacher/ProblemBankPage";
import { AccountsPage } from "./pages/teacher/AccountsPage";
import { ClassManagePage } from "./pages/teacher/ClassManagePage";
import { NotFoundPage } from "./pages/NotFoundPage";

const Pages: { name: string; path: string; component: React.ComponentType<any> }[] = [
    { name: "login", path: "/login", component: LoginPage },
    { name: "register", path: "/register", component: RegisterPage },
    { name: "exam-list", path: "/exams", component: ExamListPage },
    { name: "precheck", path: "/exams/:examId/precheck", component: PrecheckPage },
    { name: "workbench", path: "/exams/:examId/workbench", component: WorkbenchPage },
    { name: "result", path: "/exams/:examId/result", component: ResultPage },
    { name: "report", path: "/exams/:examId/report", component: ReportPage },
    { name: "reports", path: "/reports", component: ReportsPage },
    { name: "practice-list", path: "/practice", component: PracticeListPage },
    { name: "practice", path: "/practice/:problemId", component: PracticePage },
    { name: "student-classes", path: "/classes", component: StudentClassesPage },
    { name: "student-course", path: "/courses/:courseId", component: StudentCoursePage },
    { name: "account", path: "/account", component: AccountPage },
    { name: "manage", path: "/manage", component: ExamManagePage },
    { name: "create", path: "/manage/new", component: ExamCreatePage },
    { name: "problems", path: "/manage/:examId/problems", component: ProblemConfigPage },
    { name: "proctor", path: "/manage/:examId/proctor", component: ProctorPage },
    { name: "proctor-home", path: "/manage/proctor", component: ProctorPage },
    { name: "manage-classes", path: "/manage/classes", component: ClassManagePage },
    { name: "problem-bank", path: "/manage/problems", component: ProblemBankPage },
    { name: "accounts", path: "/manage/accounts", component: AccountsPage },
    { name: "not-found", path: "/whatever", component: NotFoundPage },
];

describe("页面冒烟渲染", () => {
    Pages.forEach(page => {
        it(`renders ${page.name}`, () => {
            const entry = page.path.replace(":examId", "exam-mid-2026");
            const container = document.createElement("div");
            ReactDOM.render(
                <Provider store={store}>
                    <MemoryRouter initialEntries={[entry]}>
                        <Route path={page.path} component={page.component}/>
                    </MemoryRouter>
                </Provider>,
                container
            );
            expect(container.innerHTML.length).toBeGreaterThan(200);
            ReactDOM.unmountComponentAtNode(container);
        });
    });
});
