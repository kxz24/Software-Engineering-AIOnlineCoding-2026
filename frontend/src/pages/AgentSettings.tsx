import React from "react";
import { fetchAgentConfig, resetAgentConfig, saveAgentConfig } from "../api/agent";
import { Field, PageHead, Status, useAction, useResource, value } from "../ui";

export function AgentSettings() {
    const { data, error, reload } = useResource(fetchAgentConfig, []);
    const action = useAction();
    return <>
        <PageHead title="助教 API 配置"/>
        {error ? <Status error={error} retry={reload}/> : !data ? <Status/> :
            <form className="form sheet" key={String(data.configured)} onSubmit={event => {
                event.preventDefault();
                const form = event.currentTarget;
                action.run(async () => {
                    await saveAgentConfig(value(form, "baseUrl"), value(form, "model"), value(form, "apiKey"));
                    (form.elements.namedItem("apiKey") as HTMLInputElement).value = "";
                    reload();
                }, "配置已保存");
            }}>
                <strong>{data.configured ? "使用个人接口" : "使用平台默认配置"}</strong>
                <p>适用于你创建并启用助教的考试。对话、工程操作、审查和报告将共用此模型，学生的提问和相关代码会发送至该服务。</p>
                <Field label="接口地址（兼容 OpenAI）"><input type="url" name="baseUrl" required maxLength={512}
                    placeholder="https://api.deepseek.com/v1" defaultValue={data.baseUrl}/></Field>
                <Field label="模型名称"><input name="model" required maxLength={128} placeholder="deepseek-chat" defaultValue={data.model}/></Field>
                <Field label="API 密钥"><input name="apiKey" type="password" autoComplete="new-password" required={!data.configured}
                    placeholder={data.configured ? "留空保留原密钥，更换地址需重新填写" : "请输入密钥"}/></Field>
                {action.feedback}
                <div className="actions">
                    <button className="primary" disabled={action.busy}>保存配置</button>
                    {data.configured && <button type="button" disabled={action.busy} onClick={() => {
                        if (window.confirm("删除个人接口和密钥，恢复平台默认配置？")) {
                            action.run(async () => { await resetAgentConfig(); reload(); }, "已恢复平台默认配置");
                        }
                    }}>恢复平台默认</button>}
                </div>
            </form>}
    </>;
}
