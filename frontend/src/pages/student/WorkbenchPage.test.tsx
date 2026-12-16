import React from "react";
import ReactDOM from "react-dom";
import { act, Simulate } from "react-dom/test-utils";
import { MemoryRouter, Route } from "react-router-dom";
import { fetchMyExam, fetchMyExamSubmissions, submitCode } from "../../api/client";
import { fetchAgentCapabilities } from "../../api/agent";
import { WorkbenchPage } from "./WorkbenchPage";

jest.mock("react-redux", () => ({ useSelector: () => ({ id: 7, name: "考生" }) }));
jest.mock("../../api/client", () => ({
    fetchMyExam: jest.fn(), fetchMyExamSubmissions: jest.fn(), submitCode: jest.fn(),
    fetchExamDrafts: jest.fn().mockResolvedValue({ drafts: [] }),
    saveExamDraft: jest.fn().mockResolvedValue({ draft: { problemId: 3, code: "", language: "c", version: 1, updated: "" } }),
    finishExam: jest.fn().mockResolvedValue({ message: "ok", finishedAt: "" }),
}));
jest.mock("../../api/agent", () => ({ fetchAgentCapabilities: jest.fn() }));
jest.mock("../../components/CodeEditor", () => ({
    CodeEditor: () => null, LanguageOptions: [], languageForPath: () => "plaintext",
}));
jest.mock("../../components/ProjectWorkspacePanel", () => ({ ProjectWorkspacePanel: () => null }));
jest.mock("../../components/TerminalPanel", () => ({ TerminalPanel: () => null }));
jest.mock("../../components/Toast", () => ({ toast: jest.fn() }));

describe("题包工程题差量提交", () => {
    const cases: [string, Record<string, string>, Record<string, string>][] = [
        ["只上传改动，不重复上传超过 200 KB 的初始材料", { "p3/src/main.c": "answer" }, { "src/main.c": "answer" }],
        ["保留将文件清空的修改", { "p3/src/main.c": "" }, { "src/main.c": "" }],
        ["未修改时上传空差量", {}, {}],
        ["恢复初始内容后不再上传该文件", { "p3/src/main.c": "starter", "p99/other.c": "other" }, {}],
    ];

    test.each(cases)("%s", async (_name, draft, expected) => {
        jest.clearAllMocks();
        localStorage.clear();
        localStorage.setItem("workbench-draft-7-1", JSON.stringify({
            version: 2, contents: draft, languages: {},
        }));
        (fetchMyExam as jest.Mock).mockResolvedValue({
            id: 1, title: "大题包考试", course: "测试", description: "", notice: "",
            status: "ongoing", endTime: new Date(Date.now() + 3600000).toISOString(),
            submitLimit: 5, aiMode: "closed", durationMinutes: 60,
            problems: [{
                problemId: 3, order: 0, score: 100, bestScore: 0, title: "工程题",
                type: "engineering", language: "c", difficulty: "hard",
                description: "修改 src/main.c", starterCode: "", samples: [],
                publicFiles: { "src/main.c": "starter", "large.txt": "x".repeat(220000) },
            }],
        });
        (fetchMyExamSubmissions as jest.Mock).mockResolvedValue({ submissions: [] });
        (fetchAgentCapabilities as jest.Mock).mockRejectedValue({ status: 403, message: "AI 已关闭" });
        (submitCode as jest.Mock).mockResolvedValue({
            remaining: 4, submission: { id: 1, status: "pending", created: new Date().toISOString() },
        });
        const confirm = jest.spyOn(window, "confirm").mockReturnValue(true);
        const host = document.createElement("div");
        document.body.appendChild(host);
        try {
            await act(async () => {
                ReactDOM.render(
                    <MemoryRouter initialEntries={["/exams/1/workbench"]}>
                        <Route path="/exams/:examId" component={WorkbenchPage}/>
                    </MemoryRouter>, host);
            });
            const save = host.querySelector<HTMLButtonElement>('[title="立即把当前代码写入本地草稿"]')!;
            act(() => { Simulate.click(save); });
            const stored = JSON.parse(localStorage.getItem("workbench-draft-7-1")!);
            expect(stored.contents).toEqual(Object.fromEntries(
                Object.entries(expected).map(([name, value]) => [`p3/${name}`, value])
            ));
            const button = Array.from(host.querySelectorAll("button"))
                .find(item => item.textContent!.includes("提交本题"))!;
            expect(button).toBeDefined();
            expect(button.disabled).toBe(false);
            await act(async () => { Simulate.click(button); });
            expect(submitCode).toHaveBeenCalledTimes(1);
            const files = (submitCode as jest.Mock).mock.calls[0][4];
            expect(Object.keys(files).sort()).toEqual(Object.keys(expected).sort());
            expect(files).toEqual(expected);
            expect(JSON.stringify({ files }).length).toBeLessThan(200000);
            expect(confirm).toHaveBeenCalledWith(expect.stringContaining(
                `本次提交 ${Object.keys(expected).length} 个修改文件`));
        } finally {
            act(() => { ReactDOM.unmountComponentAtNode(host); });
            host.remove();
            confirm.mockRestore();
            localStorage.clear();
        }
    });
});
