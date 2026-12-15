import React from "react";
import ReactDOM from "react-dom";
import { act, Simulate } from "react-dom/test-utils";
import { Provider } from "react-redux";
import { MemoryRouter, Route } from "react-router-dom";
import { store } from "../../store";
import { fetchExamReviews } from "../../api/agent";
import { ExamReviewPage } from "./ExamReviewPage";

jest.mock("../../api/agent", () => ({ fetchExamReviews: jest.fn() }));
jest.mock("../../components/AgentReviewPanel", () => ({
    AgentReviewPanel: ({ sessionId }: { sessionId: number }) => <div>已打开会话 {sessionId}</div>,
}));

let host: HTMLDivElement;
beforeEach(() => {
    host = document.createElement("div");
    document.body.appendChild(host);
    (fetchExamReviews as jest.Mock).mockResolvedValue({ title: "期末考试", sessions: [
        { student: "1001", nickname: "张同学", sessionId: 10, problem: "Arch", level: "AI 协作", rounds: 12 },
        { student: "1002", nickname: "王同学", sessionId: 11, problem: "FTP", level: "AI 建议", rounds: 5 },
    ] });
});
afterEach(() => { ReactDOM.unmountComponentAtNode(host); host.remove(); });

async function renderPage(path: string) {
    await act(async () => {
        ReactDOM.render(<Provider store={store}>
            <MemoryRouter initialEntries={[path]}>
                <Route path="/manage/:examId/reviews/:sessionId?" component={ExamReviewPage}/>
            </MemoryRouter>
        </Provider>, host);
    });
}

test("按题目筛选，返回列表时保留筛选条件", async () => {
    await renderPage("/manage/7/reviews");
    const input = host.querySelector("input")!;
    input.value = "arch";
    act(() => { Simulate.change(input); });
    expect(host.querySelectorAll("tbody tr")).toHaveLength(1);
    act(() => { host.querySelector<HTMLAnchorElement>("tbody a")!.click(); });
    expect(host.textContent).toContain("已打开会话 10");
    act(() => { host.querySelector<HTMLAnchorElement>(".page-head a")!.click(); });
    expect(host.querySelector("input")!.value).toBe("arch");
});

test("会话编号不属于本场考试时不打开详情", async () => {
    await renderPage("/manage/7/reviews/999");
    expect(host.textContent).toContain("本场考试没有对应的交互记录");
    expect(host.textContent).not.toContain("已打开会话");
});
