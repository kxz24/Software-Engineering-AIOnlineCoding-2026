import React from "react";
import { useSelector } from "react-redux";
import { NavLink, useHistory } from "react-router-dom";
import { Store } from "../store";
import { Brand } from "../components/Brand";
import { BackButton } from "../components/BackButton";
import { Icon } from "../components/Icon";
import { NotificationBell } from "../components/NotificationBell";
import { Routes } from "../api/urls";
import { roleLabel } from "../roles";
import { logout, removeToken } from "../api/client";

/** 学生端的一级入口，对应原型的顶部导航（考试须知随「进入考试」流程进入） */
export type StudentNav = "exams" | "reports" | "precheck" | "practice" | "classes" | "account";

interface Props {
    active: StudentNav;
    children: React.ReactNode;
}

export function StudentLayout({ active, children }: Props) {
    const user = useSelector((s: Store) => s.user);
    const history = useHistory();

    const navItems: { key: StudentNav; label: string; to: string }[] = [
        { key: "classes", label: "我的课程", to: Routes.classes },
        { key: "exams", label: "我的考试", to: Routes.examList },
        { key: "practice", label: "自由练习", to: Routes.practice },
        { key: "reports", label: "成绩报告", to: Routes.reports },
        { key: "account", label: "个人中心", to: Routes.account },
    ];

    /** 退出登录：后端无状态，清掉本地令牌即可；后端未启动时也要能退出 */
    const handleLogout = async () => {
        try {
            await logout();
        } catch (e) {
            removeToken();
        }
        history.push(Routes.login);
        window.location.reload();
    };

    return (
        <div className="student-page">
            <header className="student-nav">
                <div className="student-nav-left">
                    <Brand/>
                    <nav className="nav-links">
                        {navItems.map(item => (
                            <NavLink key={item.key}
                                     to={item.to}
                                     className="nav-link" activeClassName="active"
                                     isActive={() => active === item.key || (active === "precheck" && item.key === "exams")}>
                                {item.label}
                            </NavLink>
                        ))}
                    </nav>
                </div>
                <div className="student-nav-right">
                    <NotificationBell/>
                    <div className="user-inline">
                        <div className="avatar sm">{(user?.nickname || "考").slice(0, 1)}</div>
                        <div>
                            <div className="user-name">{user?.nickname || "未登录"}</div>
                            <div className="user-role">
                                {user ? `${roleLabel(user.role)} · ${user.username}` : "未登录"}
                            </div>
                        </div>
                        <button type="button" aria-label="退出登录" className="icon-btn plain" title="退出登录" onClick={handleLogout}>
                            <Icon name="log-out" size={15}/>
                        </button>
                    </div>
                </div>
            </header>
            <main className="student-content">
                <div className="page-path"><BackButton/></div>
                {children}
            </main>
        </div>
    );
}
