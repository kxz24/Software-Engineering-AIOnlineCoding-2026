import React from "react";
import ReactDOM from "react-dom";
import { act } from "react-dom/test-utils";
import { useBundleWorkspace } from "./useBundleWorkspace";
import { fetchProjectWorkspace, saveProjectWorkspace } from "../api/client";

jest.mock("../api/client", () => ({ fetchProjectWorkspace: jest.fn(), saveProjectWorkspace: jest.fn() }));

describe("工程题工作区并发保护", () => {
    const initial = { "a.py": "old" };
    const host = document.createElement("div");
    let workspace: ReturnType<typeof useBundleWorkspace>;
    function View({id}: {id:number}) {
        workspace = useBundleWorkspace(1, id, "draft", false, initial);
        return null;
    }
    const data = (content: string, version = 1) => ({ version, files: [{ path:"a.py", content, revision: version }] });
    beforeEach(() => { jest.clearAllMocks(); sessionStorage.clear(); });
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
