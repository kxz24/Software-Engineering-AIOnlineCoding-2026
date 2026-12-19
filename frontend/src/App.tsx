import React, { useEffect, useState } from "react";
import { Link, NavLink, Redirect, Route, Switch, useLocation } from "react-router-dom";
import { getToken, fetchUser, isAuthenticated, logout, removeToken, UserSelf } from "./api/client";
import { Role, roleHome, roleLabel } from "./roles";
import { NoticeCenter, Status, UserContext } from "./ui";
import { Account, Access } from "./pages/Access";
import { ExamList, Precheck, Results } from "./pages/Student";
import { Practice, PracticeList } from "./pages/Practice";
import { Workbench } from "./pages/Workbench";
import { AgentSettings } from "./pages/AgentSettings";
import { ExamReviewPage } from "./pages/teacher/ExamReviewPage";
import { ExamManage, Exams, Monitor } from "./pages/Management";
import { Accounts, ProblemBank, ProblemForm, ReportsQueue } from "./pages/Administration";

const studentNav = [["/exams", "我的考试"], ["/practice", "自由练习"], ["/reports", "成绩报告"]];
const teacherNav = [["/manage", "考试管理"], ["/manage/problems", "题库"], ["/manage/proctor", "监考"], ["/manage/comment-reports", "举报处理"], ["/manage/agent", "助教 API"]];

function Navigation({ items }: { items: string[][] }) {
    return <nav aria-label="主导航">{items.map(([path, label]) =>
        <NavLink key={path} to={path} activeClassName="current" isActive={(match, location) => {
            const current = location.pathname;
            if (path === "/manage") return current === path || current === "/manage/new" || /^\/manage\/\d+\/(edit|problems|reviews(?:\/\d+)?)$/.test(current);
            if (path === "/manage/proctor") return !!match || /^\/manage\/\d+\/proctor$/.test(current);
            return !!match;
        }}>{label}</NavLink>)}</nav>;
}

function Frame({ user, leave, children }: { user: UserSelf; leave: () => void; children: React.ReactNode }) {
    const student = user.role === "student";
    const items = user.role === "admin" ? [...teacherNav, ["/manage/accounts", "账号管理"]] : teacherNav;
    return <div className={student ? "platform student" : "platform management"}>
        <header className="site-bar">
            <Link className="wordmark" to={roleHome(user.role)}><span aria-hidden="true" className="brand-mark">&gt;_</span>AICoding</Link>
            {student && <Navigation items={studentNav}/>}
            <div className="account-links"><NoticeCenter/><Link to="/account">{user.nickname || user.username}</Link>
                <button className="text-button" onClick={leave}>退出</button></div>
        </header>
        {!student && <aside className="management-nav"><div className="role-label">{roleLabel(user.role)}</div><Navigation items={items}/></aside>}
        <main className="page">{children}</main>
    </div>;
}

export function App() {
    const [user, setUser] = useState<UserSelf | null>(null);
    const [loading, setLoading] = useState(isAuthenticated);
    const [failure, setFailure] = useState("");
    const [retry, setRetry] = useState(0);
    const location = useLocation();
    useEffect(() => {
        let active = true;
        if (!isAuthenticated()) return;
        const token = getToken();
        fetchUser().then(result => {
            if (!active || token !== getToken()) return;
            if (result.success) {
                setUser(result.user);
                if (result.user.role === "student") {
                    try { localStorage.setItem("offlineStudent", JSON.stringify(result.user)); } catch { /* 本地空间不足 */ }
                }
            }
            else if (result.authorized) setFailure(result.message);
            else removeToken();
        }).catch(() => {
            if (!active || token !== getToken()) return;
            if (/^\/exams\/\d+\/workbench$/.test(window.location.pathname)) {
                try {
                    const cached = JSON.parse(localStorage.getItem("offlineStudent") || "null");
                    if (cached?.role === "student") { setUser(cached); return; }
                } catch { /* 重新验证登录 */ }
            }
            setFailure("无法读取登录状态。");
        })
            .finally(() => { if (active) setLoading(false); });
        return () => { active = false; };
    }, [retry]);
    useEffect(() => {
        function expire() { removeToken(); setUser(null); }
        window.addEventListener("session-expired", expire);
        const changed = (event: StorageEvent) => {
            if (event.key === "token" && event.oldValue !== event.newValue) window.location.reload();
        };
        window.addEventListener("storage", changed);
        return () => {
            window.removeEventListener("storage", changed);
            window.removeEventListener("session-expired", expire);
        };
    }, []);
    async function leave() {
        try { await logout(); } catch { /* 服务离线时也应退出本地会话。 */ }
        finally { removeToken(); setUser(null); }
    }
    const publicRoute = ["/login", "/register", "/forgot-password"].includes(location.pathname);
    if (loading) return <main className="access"><Status/></main>;
    if (failure) return <main className="access"><Status error={failure} retry={() => {
        setFailure(""); setLoading(true); setRetry(value => value + 1);
    }}/></main>;
    if (!user) return publicRoute ? <Access key={location.pathname} onUser={setUser}/> :
        <Redirect to={{ pathname: "/login", state: { from: location.pathname + location.search + location.hash } }}/>;
    if (publicRoute) {
        const from = (location.state as { from?: string } | undefined)?.from;
        return <Redirect to={from && from.startsWith("/") && !from.startsWith("//") ? from : roleHome(user.role)}/>;
    }
    const current = user;
    function wrap(Component: React.ComponentType, roles: Role[], fullscreen = false) {
        if (!roles.includes(current.role)) return <Redirect to={roleHome(current.role)}/>;
        return fullscreen ? <Component/> : <Frame user={current} leave={leave}><Component/></Frame>;
    }
    const learners: Role[] = ["student"];
    const staff: Role[] = ["teacher", "admin"];
    return <UserContext.Provider value={current}><Switch>
        <Route path="/" exact render={() => <Redirect to={roleHome(current.role)}/>}/>
        <Route path="/exams" exact render={() => wrap(ExamList, learners)}/>
        <Route path="/reports" exact render={() => wrap(ExamList, learners)}/>
        <Route path="/exams/:examId/precheck" exact render={() => wrap(Precheck, learners)}/>
        <Route path="/exams/:examId/workbench" exact render={() => wrap(Workbench, learners, true)}/>
        <Route path={["/exams/:examId/result", "/exams/:examId/report"]} exact render={() => wrap(Results, learners)}/>
        <Route path="/practice" exact render={() => wrap(PracticeList, learners)}/>
        <Route path="/practice/:problemId" exact render={() => wrap(Practice, learners)}/>
        <Route path="/account" exact render={() => wrap(Account, ["student", "teacher", "admin"])}/>
        <Route path="/manage/:examId/reviews/:sessionId?" exact render={() => wrap(ExamReviewPage, staff)}/>
        <Route path="/manage" exact render={() => wrap(Exams, staff)}/>
        <Route path={["/manage/new", "/manage/:examId/edit", "/manage/:examId/problems"]} exact render={() => wrap(ExamManage, staff)}/>
        <Route path={["/manage/proctor", "/manage/:examId/proctor"]} exact render={() => wrap(Monitor, staff)}/>
        <Route path="/manage/problems" exact render={() => wrap(ProblemBank, staff)}/>
        <Route path={["/manage/problems/new", "/manage/problems/:problemId"]} exact render={() => wrap(ProblemForm, staff)}/>
        <Route path="/manage/comment-reports" exact render={() => wrap(ReportsQueue, staff)}/>
        <Route path="/manage/agent" exact render={() => wrap(AgentSettings, staff)}/>
        <Route path="/manage/accounts" exact render={() => wrap(Accounts, ["admin"])}/>
        <Route render={() => <Frame user={current} leave={leave}><h1>页面不存在</h1><Link to={roleHome(current.role)}>返回首页</Link></Frame>}/>
    </Switch></UserContext.Provider>;
}
