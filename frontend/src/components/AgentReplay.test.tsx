import React from "react";
import ReactDOM from "react-dom";
import { act } from "react-dom/test-utils";
import { AgentReplay, ReplayData } from "./AgentReplay";

describe("考官三级回放", () => {
    let host: HTMLDivElement;
    const data: ReplayData = {
        schemaVersion: 1, session: { id: 8 }, inputHash: "snapshot", issues: [],
        turns: [1, 2].map(number => ({
            id: String(number), number, userSeq: number, action: "answer", userText: "原话\n  <script>保留</script>",
            brief: "读取目标文件并解释当前实现", expanded: "核对文件内容，解释实现与检查结果。", summaryStatus: "ready",
            calls: [{ id: String(number), code: "Q001", kind: "answer", model: "test", summary: "读取当前文件并说明已有实现",
                status: "recorded", source: "test", issues: [] }],
        })),
    };
    beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); });
    afterEach(() => { act(() => { ReactDOM.unmountComponentAtNode(host); }); host.remove(); });

    test("多文件合并成一张修改卡片，保留消息轮次和末轮后的修改", () => {
        const edits = [
            { id: "1", afterTurn: 1, brief: "新增边界判断。", changes: [
                { path: "a.py", diff: "+<script>test</script>" }, { path: "b.py", diff: "-old" },
            ] },
            { id: "2", afterTurn: 2, brief: "", changes: [{ path: "a.py", diff: "+new", matchesReply: true }] },
        ];
        act(() => { ReactDOM.render(<AgentReplay data={{ ...data, edits, summaryVersion: "v7" }}
            loadCall={jest.fn()} onGenerate={jest.fn()}/>, host); });
        const events = host.querySelectorAll(".replay-turn,.replay-edit");
        expect(events).toHaveLength(4);
        expect(events[0].textContent).toContain("第 1 轮");
        expect(events[1].textContent).toContain("用户修改代码");
        expect(events[1].textContent).toContain("新增边界判断。");
        expect(events[1].textContent).toContain("2 个文件");
        expect(events[1].querySelector("details")!.open).toBe(false);
        expect(events[1].querySelector("script")).toBeNull();
        expect(events[2].textContent).toContain("第 2 轮");
        expect(events[3].textContent).toContain("末轮之后");
        expect(events[3].textContent).toContain("与此前 AI 答复中的代码块一致");
        expect(host.querySelector(".replay-toolbar")!.textContent).toContain("2 轮用户消息");
        expect(host.querySelector(".replay-toolbar button")!.textContent).toContain("补充修改概述");
    });

    test("完整原话保持文本，两个轮次可独立展开", () => {
        act(() => { ReactDOM.render(<AgentReplay data={data} loadCall={jest.fn()}/>, host); });
        const originals = host.querySelectorAll(".replay-user pre");
        expect(originals[0].textContent).toBe(data.turns[0].userText);
        expect(host.querySelector("script")).toBeNull();
        const panels = host.querySelectorAll<HTMLDetailsElement>(".replay-expanded");
        panels[0].open = true;
        expect(panels[0].open).toBe(true);
        expect(panels[1].open).toBe(false);
        expect(host.querySelector("[role=dialog]")).toBeNull();
    });

    test("工程任务保留考生收到的答复，和模型概述分开", () => {
        const jobResult = { status: "done", reply: "只检查了副本，未改动工程。", error: "" };
        const turns = [{ ...data.turns[0], action: "solve", jobResult }];
        act(() => { ReactDOM.render(<AgentReplay data={{...data, turns}} loadCall={jest.fn()}/>, host); });
        expect(host.querySelector(".replay-original pre")!.textContent).toBe(jobResult.reply);
        expect(host.querySelector(".replay-brief p")!.textContent).toBe(turns[0].brief);
        expect(host.querySelector(".replay-turn header")!.textContent).toContain("实现并验证");
    });

    test("长消息默认保留完整原话并可展开阅读", () => {
        const long = "很长的原始输入".repeat(100);
        const turns = [{ ...data.turns[0], userText: long }];
        act(() => { ReactDOM.render(<AgentReplay data={{...data, turns}} loadCall={jest.fn()}/>, host); });
        expect(host.querySelector(".replay-limited")!.textContent).toBe(long);
        act(() => { host.querySelector<HTMLButtonElement>(".replay-show-all")!.click(); });
        expect(host.querySelector(".replay-limited")).toBeNull();
        expect(host.querySelector(".replay-user pre")!.textContent).toBe(long);
    });

    test("点击才读取执行证据，关闭详情保留列表与概述展开状态", async () => {
        const original = "工具回执".repeat(10000);
        const load = jest.fn().mockResolvedValue({
            id: "1", sections: [{ title: "工具执行记录", text: original }],
            request: { messages: [{ role: "system", content: "私有上下文" }] },
        });
        act(() => { ReactDOM.render(<AgentReplay data={data} loadCall={load}/>, host); });
        expect(load).not.toHaveBeenCalled();
        const expanded = host.querySelector<HTMLDetailsElement>(".replay-expanded")!;
        const calls = host.querySelector<HTMLDetailsElement>(".replay-calls")!;
        expanded.open = true; calls.open = true;
        await act(async () => {
            host.querySelector<HTMLButtonElement>(".replay-calls li button")!.click();
            await Promise.resolve();
        });
        expect(load).toHaveBeenCalledWith("1");
        expect(host.querySelector(".replay-payload")!.textContent).toContain(original);
        expect(host.textContent).not.toMatch(/私有上下文|原始输入|完整记录/);
        expect(host.textContent).toContain("复制执行证据");
        act(() => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); });
        expect(host.querySelector("[role=dialog]")).toBeNull();
        expect(expanded.open).toBe(true);
        expect(calls.open).toBe(true);
    });

    test("证据读取失败显示错误，不伪造为空记录", async () => {
        const load = jest.fn().mockRejectedValue(new Error("原档读取失败"));
        act(() => { ReactDOM.render(<AgentReplay data={data} loadCall={load}/>, host); });
        await act(async () => {
            host.querySelector<HTMLButtonElement>(".replay-calls li button")!.click();
            await Promise.resolve();
        });
        expect(host.querySelector("[role=alert]")!.textContent).toBe("原档读取失败");
        expect(host.querySelector(".replay-payload")).toBeNull();
    });
});
