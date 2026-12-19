import React from "react";
import ReactDOM from "react-dom";
import { act } from "react-dom/test-utils";
import { useBundleWorkspace } from "./useBundleWorkspace";
import { examDraft, fetchProjectWorkspace, saveProjectWorkspace } from "../api/client";

jest.mock("../api/client", () => ({ examDraft: jest.fn(), fetchProjectWorkspace: jest.fn(), saveProjectWorkspace: jest.fn() }));

describe("工程题工作区并发保护", () => {
    const initial = { "a.py": "old" };
    const host = document.createElement("div");
    let workspace: ReturnType<typeof useBundleWorkspace>;
    function View({id}: {id:number}) {
        workspace = useBundleWorkspace(1, id, "draft", false, initial);
        return null;
    }
    const data = (content: string, version = 1) => ({ version, files: [{ path:"a.py", content, revision: version }] });
    beforeEach(() => { jest.clearAllMocks(); sessionStorage.clear(); localStorage.clear(); });
    afterEach(() => { act(() => { ReactDOM.unmountComponentAtNode(host); }); });

    it("切题后旧请求返回不会覆盖另一题", async () => {
        let finish: (value: any) => void;
        (fetchProjectWorkspace as jest.Mock).mockReturnValueOnce(new Promise(resolve => { finish = resolve; }))
            .mockResolvedValueOnce(data("second"));
        await act(async () => { ReactDOM.render(<View id={1}/>, host); });
        await act(async () => { ReactDOM.render(<View id={2}/>, host); });
        await act(async () => { finish(data("first")); });
        expect(workspace.files["a.py"]).toBe("second");
    });

    it("自动保存冲突时保留草稿，禁止用旧版本提交", async () => {
        (fetchProjectWorkspace as jest.Mock).mockResolvedValue(data("old"));
        (saveProjectWorkspace as jest.Mock).mockRejectedValue({ status:409, message:"conflict" });
        await act(async () => { ReactDOM.render(<View id={1}/>, host); });
        act(() => { workspace.update({ "a.py":"mine" }); });
        await act(async () => { await expect(workspace.snapshot()).rejects.toMatchObject({status:409}); });
        expect(workspace.status).toContain("冲突");
        expect(sessionStorage.getItem("draft-project-1")).toContain("mine");
        await act(async () => { await workspace.refresh(); });
        expect(workspace.files["a.py"]).toBe("mine");
    });

    it("保存中继续输入时，提交等待最新修改完成", async () => {
        (fetchProjectWorkspace as jest.Mock).mockResolvedValue(data("old"));
        (saveProjectWorkspace as jest.Mock).mockResolvedValueOnce(data("first", 2)).mockResolvedValueOnce(data("last", 3));
        await act(async () => { ReactDOM.render(<View id={1}/>, host); });
        await act(async () => {
            workspace.update({ "a.py":"first" });
            const result = workspace.snapshot();
            workspace.update({ "a.py":"last" });
            expect((await result).bundleSnapshot.workspaceVersion).toBe(3);
        });
        expect(saveProjectWorkspace).toHaveBeenCalledTimes(2);
    });
});

describe("算法题草稿", () => {
    const host = document.createElement("div");
    const initial = { "main.py": "starter" };
    const api = examDraft as jest.Mock;
    let workspace: ReturnType<typeof useBundleWorkspace>;
    const text = (value: string) => ({ "main.py": value });
    function View({ account = 1 }) {
        workspace = useBundleWorkspace(2, 3, "draft:" + account + ":2:3", false, initial, {}, "python");
        return null;
    }
    beforeEach(() => {
        jest.resetAllMocks();
        jest.useFakeTimers();
        sessionStorage.clear();
        localStorage.clear();
        Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
        api.mockResolvedValue({ draft: null });
    });
    afterEach(() => {
        act(() => { ReactDOM.unmountComponentAtNode(host); });
        jest.useRealTimers();
    });
    it("离线编辑、关闭后重开、重连同步，不跨账号恢复", async () => {
        await act(async () => { ReactDOM.render(<View/>, host); });
        Object.defineProperty(navigator, "onLine", { value: false });
        act(() => { workspace.update(text("mine")); ReactDOM.unmountComponentAtNode(host); });
        sessionStorage.clear();
        await act(async () => { ReactDOM.render(<View account={9}/>, host); });
        expect(workspace.files).toEqual(initial);
        await act(async () => { ReactDOM.render(<View/>, host); });
        expect(workspace.files).toEqual(text("mine"));
        Object.defineProperty(navigator, "onLine", { value: true });
        api.mockResolvedValueOnce({ draft: null }).mockResolvedValueOnce({ draft: { version: 1, code: "mine" } });
        await act(async () => { window.dispatchEvent(new Event("online")); });
        expect(api).toHaveBeenLastCalledWith(2, 3, { language: "python", code: "mine", version: 0 });
        expect(workspace.status).toBe("已保存");
    });
    it("冲突后显式保留本地，基于服务器新版本保存", async () => {
        await act(async () => { ReactDOM.render(<View/>, host); });
        api.mockRejectedValueOnce({ status: 409 });
        act(() => { workspace.update(text("manual")); });
        await act(async () => { await expect(workspace.snapshot()).rejects.toMatchObject({ status: 409 }); });
        expect(workspace.files).toEqual(text("manual"));
        api.mockResolvedValueOnce({ draft: { version: 2, code: "remote" } })
            .mockResolvedValueOnce({ draft: { version: 3, code: "manual" } });
        await act(async () => { await workspace.refresh("local"); });
        expect(api).toHaveBeenLastCalledWith(2, 3, { language: "python", code: "manual", version: 2 });
        expect(workspace.status).toBe("已保存");
    });
    it("连续修改防抖，保存失败保留本地，重试后恢复", async () => {
        await act(async () => { ReactDOM.render(<View/>, host); });
        act(() => { workspace.update(text("agent")); });
        act(() => { jest.advanceTimersByTime(900); workspace.update(text("manual")); });
        expect(api).toHaveBeenCalledTimes(1);
        expect(workspace.dirty).toBe(true);
        expect(jest.getTimerCount()).toBeGreaterThan(0);
        api.mockRejectedValueOnce({ status: 500 });
        await act(async () => { jest.advanceTimersByTime(1400); });
        expect(navigator.onLine).toBe(true);
        expect(api).toHaveBeenCalledTimes(2);
        expect(workspace.status).toBe("保存失败");
        expect(workspace.files).toEqual(text("manual"));
        api.mockResolvedValueOnce({ draft: null }).mockResolvedValueOnce({ draft: { version: 1, code: "manual" } });
        await act(async () => { jest.advanceTimersByTime(2100); });
        expect(workspace.status).toBe("已保存");
    });
});
