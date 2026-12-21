import React, { FormEvent, useState } from "react";
import { useDispatch } from "react-redux";
import { Link, useHistory, useLocation } from "react-router-dom";
import { Brand } from "../components/Brand";
import { Icon } from "../components/Icon";
import { login } from "../api/client";
import { Routes } from "../api/urls";
import { tokenSlice, userSlice } from "../store";
import { Role, roleHome, Roles } from "../roles";

/** 原型里的三个身份标签；真实角色仍以账号在后端记录的角色为准 */
const IdentityTabs: Role[] = ["student", "teacher", "admin"];

interface LocationState {
    from?: string;
}

export function LoginPage() {
    const dispatch = useDispatch();
    const history = useHistory();
    const location = useLocation<LocationState>();

    const [identity, setIdentity] = useState<Role>("student");
    const [username, setUsername] = useState(localStorage.getItem("rememberedUsername") || "");
    const [password, setPassword] = useState("");
    const [remember, setRemember] = useState(!!localStorage.getItem("rememberedUsername"));
    const [error, setError] = useState<string | null>(null);
    const [submitting, setSubmitting] = useState(false);
    const usernameLabel = identity === "admin" ? "管理员账号" : "学号 / 工号";

    const handleSubmit = async (event: FormEvent) => {
        event.preventDefault();
        if (submitting) {
            return;
        }
        if (!username.trim() || !password) {
            setError(`请输入${usernameLabel}与密码。`);
            return;
        }
        setSubmitting(true);
        setError(null);

        // 后端没起来时 fetch 会直接抛异常，这里统一转成界面上的错误提示
        const result = await login(username.trim(), password).catch(() => null);
        setSubmitting(false);

        if (result === null) {
            setError("暂时无法连接登录服务，请稍后重试。");
            return;
        }

        if (!result.success) {
            setError(result.message);
            return;
        }

        if (remember) {
            localStorage.setItem("rememberedUsername", username.trim());
        } else {
            localStorage.removeItem("rememberedUsername");
        }

        dispatch(tokenSlice.actions.setToken(result.jwt));
        dispatch(userSlice.actions.updateUserStatus({
            id: result.userId,
            username: result.username,
            nickname: result.nickname,
            role: result.role,
            created: "",
        }));

        history.push(location.state?.from || roleHome(result.role));
    };

    return (
        <div className="login-page">
            <div className="login-top">
                <Brand/>
                <span>在线编程考试平台</span>
            </div>

            <div className="login-wrap">
                <form className="login-card" onSubmit={handleSubmit}>
                    <h1 className="login-title">登录</h1>

                    <div className="role-tabs">
                        {IdentityTabs.map(tab => (
                            <button type="button" key={tab} className="role-tab" aria-pressed={identity === tab}
                                  onClick={() => setIdentity(tab)}>
                                {Roles[tab].label}
                            </button>
                        ))}
                    </div>

                    <div className="field">
                        <label className="label" htmlFor="login-username">{usernameLabel}</label>
                        <input className="input" id="login-username"
                               value={username}
                               autoComplete="username"
                               placeholder={identity === "admin" ? "请输入管理员账号" : "2023012345"}
                               onChange={e => setUsername(e.target.value)}/>
                    </div>
                    <div className="field">
                        <label className="label" htmlFor="login-password">密码</label>
                        <input className="input" id="login-password"
                               type="password"
                               value={password}
                               autoComplete="current-password"
                               placeholder="请输入密码"
                               onChange={e => setPassword(e.target.value)}/>
                    </div>

                    <div className="login-row">
                        <label className="check-row">
                            <input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)}/>
                            记住我
                        </label>
                        <Link className="link" to={Routes.forgotPassword}>忘记密码？</Link>
                    </div>

                    {error && (
                        <div className="login-error fade-in">
                            <Icon name="alert-triangle" size={12}/>{error}
                        </div>
                    )}

                    <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
                        {submitting ? "登录中…" : "登录"}
                    </button>

                    <div className="login-note">
                        没有账号？<Link className="link" to={Routes.register}>立即注册</Link>
                    </div>
                    <div className="login-foot">登录即表示同意《考试诚信与数据使用说明》</div>
                </form>
            </div>

        </div>
    );
}
