import React from "react";
import { useSelector } from "react-redux";
import { matchPath, NavLink, useHistory } from "react-router-dom";
import { Store } from "../store";
import { Brand } from "../components/Brand";
import { BackButton } from "../components/BackButton";
import { Icon } from "../components/Icon";
import { NotificationBell } from "../components/NotificationBell";
import { Routes } from "../api/urls";
import { roleLabel } from "../roles";
import { logout, removeToken } from "../api/client";

interface Props {
    /** 面包屑，最后一项为当前页 */
    breadcrumb: string[];
    children: React.ReactNode;
}

export function TeacherLayout({ breadcrumb, children }: Props) {
    const user = useSelector((s: Store) => s.user);
    const history = useHistory();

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
        <div className="teacher-shell">
            <header className="teacher-topbar">
                <Brand/>
                <div className="topbar-actions">
                    <NotificationBell/>
                    <div className="user-inline">
                        <div className="avatar sm">{(user?.nickname || "师").slice(0, 1)}</div>
                        <div>
                            <div className="user-name">{user?.nickname || "未登录"}</div>
                            <div className="user-role">
                                {user ? `${roleLabel(user.role)} · ${user.username}` : "未登录"}
                            </div>
                        </div>
                        <button type="button" className="icon-btn plain" aria-label="退出登录" title="退出登录" onClick={handleLogout}>
                            <Icon name="log-out" size={16}/>
                        </button>
                    </div>
                </div>
            </header>
            <aside className="teacher-sidebar">
                <nav className="side-nav" aria-label="工作台">
                    <div className="side-label">工作台</div>
                    <NavLink to={Routes.examManage} className="side-link" activeClassName="active"
                             isActive={(_, location) => !!matchPath(location.pathname, {
                                 path: [Routes.examManage, Routes.examCreate, Routes.examEdit(":id"),
                                     Routes.problemConfig(":id"), "/manage/:id/reviews/:sessionId?"],
                                 exact: true,
                             })}>
                        <Icon name="file-text" size={16}/>考试管理
                    </NavLink>
                    <NavLink to={Routes.manageClasses} className="side-link" activeClassName="active">
                        <Icon name="users" size={16}/>课程管理
                    </NavLink>
                    <NavLink to={Routes.problemBank} className="side-link" activeClassName="active">
                        <Icon name="book-open" size={16}/>题库管理
                    </NavLink>
                    <NavLink to={Routes.proctorHome} className="side-link" activeClassName="active"
                             isActive={(match, location) => !!match || !!matchPath(location.pathname, Routes.proctor(":id"))}>
                        <Icon name="monitor" size={16}/>监考中心
                    </NavLink>
                    <NavLink to={Routes.commentReports} className="side-link" activeClassName="active">
                        <Icon name="flag" size={16}/>评论举报
                    </NavLink>
                    <NavLink to={Routes.account} className="side-link" activeClassName="active">
                        <Icon name="settings" size={16}/>个人中心
                    </NavLink>
                    {user?.role === "admin" && (
                        <>
                            <div className="side-label">配置</div>
                            <NavLink to={Routes.accounts} className="side-link" activeClassName="active">
                                <Icon name="shield" size={16}/>账号管理
                            </NavLink>
                        </>
                    )}
                </nav>
            </aside>
            <main className="teacher-content">
                <div className="page-path">
                    <BackButton/>
                    <div className="breadcrumb">
                        {breadcrumb.map((crumb, index) => {
                            const last = index === breadcrumb.length - 1;
                            return (
                                <React.Fragment key={crumb + index}>
                                    <span className={last ? "current" : undefined}>{crumb}</span>
                                    {!last && <Icon name="chevron-right" size={12}/>}
                                </React.Fragment>
                            );
                        })}
                    </div>
                </div>
                {children}
            </main>
        </div>
    );
}
