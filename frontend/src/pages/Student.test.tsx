import React from "react";
import ReactDOM from "react-dom";
import { act } from "react-dom/test-utils";
import { MemoryRouter, Route } from "react-router-dom";
import { fetchMyExam, fetchMyExams } from "../api/client";
import { ExamList, Precheck } from "./Student";

jest.mock("../api/client", () => ({ fetchMyExam: jest.fn(), fetchMyExams: jest.fn() }));

const host = document.createElement("div");
afterEach(() => {
    ReactDOM.unmountComponentAtNode(host);
    jest.useRealTimers();
    jest.resetAllMocks();
});

test("考试时间状态和个人答题情况独立显示", async () => {
    const groups = [["full", "full"], ["full", "unsubmitted"], ["exhausted"], ["full", "exhausted"]];
    (fetchMyExams as jest.Mock).mockResolvedValue({ exams: groups.map((answerStates, id) => ({
        id, title: "试卷" + id, studentStatus: "ongoing", answerStates, mySubmissions: 2,
    })) });
    await act(async () => { ReactDOM.render(<MemoryRouter><ExamList/></MemoryRouter>, host); });
    const rows = host.querySelectorAll("tbody tr");
    expect(rows[0].textContent).toContain("进行中全部满分查看答题情况");
    expect(rows[1].textContent).toContain("1题满分继续考试");
    expect(rows[2].textContent).toContain("次数已用完查看答题情况");
    expect(rows[3].textContent).toContain("1题满分，其余次数已用完");
});

test("判题完成自动更新分数、通过数和剩余次数", async () => {
    jest.useFakeTimers();
    const detail = (progress: object) => ({
        id: 3, status: "ongoing", submitLimit: 2, title: "期末考试",
        problems: [{ problemId: 4, title: "排序", score: 60, progress }],
    });
    (fetchMyExam as jest.Mock)
        .mockResolvedValueOnce(detail({ state: "judging", used: 1, score: null }))
        .mockResolvedValueOnce(detail({ state: "full", used: 1, score: 60, passed: 8, total: 8 }));
    await act(async () => {
        ReactDOM.render(<MemoryRouter initialEntries={["/exams/3/precheck"]}>
            <Route path="/exams/:examId/precheck" component={Precheck}/>
        </MemoryRouter>, host);
    });
    expect(host.textContent).toContain("判题中");
    await act(async () => { jest.advanceTimersByTime(3000); });
    expect(Array.from(host.querySelectorAll("tbody td"), cell => cell.textContent))
        .toEqual(["排序", "已满分", "60 / 60", "8 / 8", "1"]);
    expect(host.querySelector('a[href="/exams/3/result"]')).toBeTruthy();
});
