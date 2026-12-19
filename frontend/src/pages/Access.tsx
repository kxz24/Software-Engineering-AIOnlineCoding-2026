import React, { FormEvent, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { changePassword, fetchProfile, forgotPassword, login, register, resetPassword, updateProfile, UserSelf } from "../api/client";
import { formatDateTime } from "../api/format";
import { roleLabel } from "../roles";
import { Field, Modal, PageHead, Status, useAction, useResource, value } from "../ui";

export function Access({ onUser }: { onUser: (user: UserSelf) => void }) {
    const { pathname } = useLocation();
    const signup = pathname === "/register";
    const recovery = pathname === "/forgot-password";
    const [account, setAccount] = useState("");
    const [message, setMessage] = useState("");
    const action = useAction();

    function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const form = event.currentTarget;
        const username = value(form, "username").trim();
        const password = value(form, "password");
        action.run(async () => {
            if (recovery) {
                if (account) {
                    const result = await resetPassword(account, value(form, "code"), password);
                    setAccount("");
                    setMessage(result.message);
                } else {
                    const result = await forgotPassword(username, value(form, "email"));
                    setMessage(result.message + (result.debugCode ? " 验证码：" + result.debugCode : ""));
                    setAccount(username);
                }
                return;
            }
            const result = signup ? await register(username, password, value(form, "nickname").trim(), "student", value(form, "email").trim()) :
                await login(username, password);
            if (!result.success) throw new Error(result.message);
            const user = { id: result.userId, role: result.role, nickname: result.nickname, username: result.username, created: "" };
            if (user.role === "student") {
                try { localStorage.setItem("offlineStudent", JSON.stringify(user)); } catch { /* 本地空间不足 */ }
            }
            onUser(user);
        });
    }
    const title = signup ? "注册学生账号" : recovery ? "找回密码" : "登录";
    return <main className="access">
        <section className="access-brand"><div className="wordmark"><span className="brand-mark" aria-hidden="true">&gt;_</span>AICoding</div>
            <p>在线编程考试平台</p></section>
        <section className="access-form">
            <h1>{title}</h1>
            <form className="form" onSubmit={submit} key={pathname + account}>
                {(!recovery || !account) && <Field label="账号"><input name="username" autoComplete="username" required/></Field>}
                {signup && <Field label="姓名"><input name="nickname" required/></Field>}
                {(signup || (recovery && !account)) && <Field label="邮箱"><input type="email" name="email" autoComplete="email" required={recovery}/></Field>}
                {recovery && account && <Field label="验证码"><input name="code" autoComplete="one-time-code" required/></Field>}
                {(!recovery || account) && <Field label={recovery ? "新密码" : "密码"}><input type="password" name="password"
                    autoComplete={!signup && !recovery ? "current-password" : "new-password"} required/></Field>}
                {action.feedback}{recovery && message && <Status>{message}</Status>}
                <button type="submit" className="primary" disabled={action.busy}>{recovery ? account ? "设置新密码" : "发送验证码" : title}</button>
            </form>
            <nav className="access-links" aria-label="账号操作">
                {pathname !== "/login" ? <Link to="/login">返回登录</Link> :
                    <><Link to="/register">注册学生账号</Link><Link to="/forgot-password">忘记密码</Link></>}
            </nav>
        </section>
    </main>;
}

export function Account() {
    const profile = useResource(fetchProfile, []);
    const save = useAction();
    const password = useAction();
    const [passwordOpen, setPasswordOpen] = useState(false);
    return <><PageHead title="个人中心"/>
        {profile.error && <Status error={profile.error} retry={profile.reload}/>}
        {profile.data ? <form className="form sheet" onSubmit={event => {
            event.preventDefault();
            const form = event.currentTarget;
            save.run(async () => { await updateProfile({ nickname: value(form, "nickname"), email: value(form, "email") }); profile.reload(); }, "已保存");
        }}>
            <dl className="metadata"><div><dt>账号</dt><dd>{profile.data.username}</dd></div><div><dt>角色</dt><dd>{roleLabel(profile.data.role)}</dd></div>
                <div><dt>创建时间</dt><dd>{formatDateTime(profile.data.created)}</dd></div></dl>
            <Field label="姓名"><input name="nickname" defaultValue={profile.data.nickname} required/></Field>
            <Field label="邮箱"><input name="email" defaultValue={profile.data.email} type="email"/></Field>
            {save.feedback}<div className="actions"><button className="primary" disabled={save.busy}>保存资料</button>
                <button type="button" onClick={() => setPasswordOpen(true)}>修改密码</button></div>
        </form> : !profile.error && <Status/>}
        {passwordOpen && <Modal title="修改密码" close={() => setPasswordOpen(false)}>
            <form className="form" onSubmit={event => {
                event.preventDefault();
                const form = event.currentTarget;
                password.run(async () => { await changePassword(value(form, "old"), value(form, "new")); form.reset(); }, "密码已更新");
            }}>
                <Field label="当前密码"><input type="password" name="old" required autoComplete="current-password"/></Field>
                <Field label="新密码"><input type="password" name="new" required autoComplete="new-password"/></Field>
                {password.feedback}<button className="primary" disabled={password.busy}>更新密码</button>
            </form>
        </Modal>}
    </>;
}
