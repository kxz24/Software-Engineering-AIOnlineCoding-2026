import React, { FormEvent, useState } from "react";
import { useHistory } from "react-router-dom";
import { Brand } from "../components/Brand";
import { Icon } from "../components/Icon";
import { toast } from "../components/Toast";
import { ApiError, forgotPassword, resetPassword } from "../api/client";
import { Routes } from "../api/urls";

/**
 * 忘记密码：邮箱验证码两步流程。
 * 开发环境未配置 SMTP 时，后端会在响应里返回验证码供课程演示使用。
 */
export function ForgotPasswordPage() {
    const history = useHistory();
    const [step, setStep] = useState<1 | 2>(1);
    const [username, setUsername] = useState("");
    const [email, setEmail] = useState("");
    const [code, setCode] = useState("");
    const [password, setPassword] = useState("");
    const [confirm, setConfirm] = useState("");
    const [message, setMessage] = useState("");
    const [debugCode, setDebugCode] = useState("");
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    const requestCode = (event: FormEvent) => {
        event.preventDefault();
        if (busy) {
            return;
        }
        if (!username.trim() || !email.trim()) {
            setError("请填写账号和注册邮箱。");
            return;
        }
        setBusy(true);
        setError(null);
        forgotPassword(username.trim(), email.trim())
            .then(result => {
                setMessage(result.message);
                setDebugCode(result.debugCode || "");
                if (result.debugCode) {
                    setCode(result.debugCode);
                }
                setStep(2);
            })
            .catch((e: ApiError) => setError(e.message))
            .finally(() => setBusy(false));
    };

    const submitReset = (event: FormEvent) => {
        event.preventDefault();
        if (busy) {
            return;
        }
        if (!code.trim()) {
            setError("请输入邮箱验证码。");
            return;
        }
        if (password.length < 6 || password.length > 64) {
            setError("新密码长度需在 6-64 个字符之间。");
            return;
        }
        if (password !== confirm) {
            setError("两次输入的新密码不一致。");
            return;
        }
        setBusy(true);
        setError(null);
        resetPassword(username.trim(), code.trim(), password)
            .then(() => {
                toast("密码已重置，请使用新密码登录", "success");
                history.push(Routes.login);
            })
            .catch((e: ApiError) => setError(e.message))
            .finally(() => setBusy(false));
    };

    return (
        <div className="login-page">
            <div className="login-top">
                <Brand/>
            </div>
            <div className="login-wrap">
                <form className="login-card" onSubmit={step === 1 ? requestCode : submitReset}>
                    <div className="login-title">找回密码</div>
                    <div className="login-sub">
                        {step === 1
                            ? "验证账号绑定的邮箱，获取六位重置验证码"
                            : "输入验证码并设置新密码"}
                    </div>

                    {step === 1 ? (
                        <>
                            <div className="field">
                                <div className="label">学号 / 工号</div>
                                <input className="input"
                                       value={username}
                                       autoComplete="username"
                                       placeholder="请输入注册账号"
                                       onChange={e => setUsername(e.target.value)}/>
                            </div>
                            <div className="field">
                                <div className="label">注册邮箱</div>
                                <input className="input"
                                       type="email"
                                       value={email}
                                       autoComplete="email"
                                       placeholder="用于接收验证码"
                                       onChange={e => setEmail(e.target.value)}/>
                            </div>
                            <div className="login-note" style={{ marginTop: 2 }}>
                                还没有绑定邮箱？先登录后在个人中心补充邮箱。
                            </div>
                        </>
                    ) : (
                        <>
                            <div className="login-note" style={{ marginBottom: 10 }}>
                                {message}
                            </div>
                            {debugCode && (
                                <div className="login-error"
                                     style={{ background: "#eff6ff", borderColor: "#bfdbfe", color: "#1d4ed8" }}>
                                    <Icon name="check-circle" size={12}/>
                                    演示环境验证码：{debugCode}（已自动填入）
                                </div>
                            )}
                            <div className="field">
                                <div className="label">六位验证码</div>
                                <input className="input"
                                       value={code}
                                       placeholder="10 分钟内有效"
                                       onChange={e => setCode(e.target.value.replace(/[^0-9]/g, "").slice(0, 6))}/>
                            </div>
                            <div className="field">
                                <div className="label">新密码（6-64 位）</div>
                                <input className="input"
                                       type="password"
                                       value={password}
                                       autoComplete="new-password"
                                       onChange={e => setPassword(e.target.value)}/>
                            </div>
                            <div className="field">
                                <div className="label">确认新密码</div>
                                <input className="input"
                                       type="password"
                                       value={confirm}
                                       autoComplete="new-password"
                                       onChange={e => setConfirm(e.target.value)}/>
                            </div>
                        </>
                    )}

                    {error && (
                        <div className="login-error fade-in">
                            <Icon name="alert-triangle" size={12}/>{error}
                        </div>
                    )}

                    <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
                        {busy
                            ? "处理中…"
                            : (step === 1 ? "获取验证码" : "重置密码")}
                    </button>

                    <div className="login-note">
                        {step === 2 && (
                            <span className="link" onClick={() => { setStep(1); setError(null); }}>
                                重新获取验证码
                            </span>
                        )}
                        {step === 2 && " · "}
                        <span className="link" onClick={() => history.push(Routes.login)}>
                            返回登录
                        </span>
                    </div>
                    <div className="login-bottom">清华大学软件学院 · 软件工程课程项目</div>
                </form>
            </div>
        </div>
    );
}
