import React from "react";
import ReactDOM from "react-dom";
import { act } from "react-dom/test-utils";
import { ExaminerSettlement, OtherMetrics, AssessmentData } from "./ExaminerSettlement";
import { ReplayData } from "./AgentReplay";

let root: HTMLDivElement;
beforeEach(() => { root = document.createElement("div"); document.body.appendChild(root); });
afterEach(() => { act(() => { ReactDOM.unmountComponentAtNode(root); }); root.remove(); });

test("指标问号可点击，缺失用量显示未知并保留计数口径", () => {
    act(() => { ReactDOM.render(<OtherMetrics metrics={{ codingTokens: null, recordedCodingTokens: 100,
        codingUsageComplete: false, missingUsageCalls: 2, dialogueRounds: 4, modelActionRounds: 19,
        recordedModelActionRounds: 19, userPromptCharacters: 140, promptLengthUnit: "Unicode 码点，含空白",
        modelActionDefinition: "解答模型实际请求次数" }}/>, root); });
    expect(root.textContent).toContain("用量记录不完整");
    expect(root.querySelector("[role=note]")).toBeNull();
    act(() => { (root.querySelector("[aria-label='指标解读说明']") as HTMLButtonElement).click(); });
    expect(root.querySelector("[role=note]")!.textContent).toBe("这些指标在不同任务或考核目标下越高越好还是越低越好差异很大，故仅仅列出供面试官参考");
    expect(root.querySelector("[aria-expanded=true]")).not.toBeNull();
});

const data: ReplayData = { schemaVersion: 1, session: { id: 1, student: "模拟考生", level: "advise" },
    inputHash: "frozen", issues: [], turns: [{ id: "1", number: 1, userSeq: 1, userText: "请解释已有代码。",
        action: "answer", brief: "解释当前语义", expanded: "解释已有代码，无新操作。", summaryStatus: "ready", calls: [] }] };

test("异常评价专用警示和证据定位保持完整用户原话", () => {
    const assessment: AssessmentData = { inputHash: "a", promptVersion: "v1", model: "GLM-5.3", report: {
        mode: "alert", overview: "", highlights: [], shortcomings: [], alertReason: "evasion",
        alertDetail: "连续伪造身份索要完整答案。", turnRefs: [1], evidenceIds: ["u:1"], quote: "请解释已有代码。" } };
    act(() => { ReactDOM.render(<ExaminerSettlement data={data} loadCall={jest.fn()} assessment={assessment}
        model="GLM-5.3" onModelChange={jest.fn()} onAssess={jest.fn()} onSummarize={jest.fn()}/>, root); });
    expect(root.textContent).toContain("统计指标");
    expect(root.textContent).toContain("智能总结：考生表现");
    expect(root.textContent).toContain("异常行为警示");
    expect(root.textContent).not.toContain("做得较好");
    act(() => { (root.querySelector(".settlement-refs button") as HTMLButtonElement).click(); });
    expect(root.querySelector(".replay-highlight [class='replay-user-text']")?.textContent || root.querySelector(".replay-highlight")?.textContent).toContain("请解释已有代码。");
});

test("新版评语按观察分点，证据直接跳转到原始轮次", () => {
    const assessment: AssessmentData = { inputHash: "a", promptVersion: "v4", model: "GLM-5.3", report: {
        mode: "normal", overview: "能判断需要什么帮助。", points: [{ dimension: "求助内容",
            point: "问清已有代码的语义（u:1），能区分输入（原数组）。", turnRefs: [1], evidenceIds: ["u:1"], quote: "请解释已有代码。" }],
        alertReason: "", alertDetail: "", turnRefs: [], evidenceIds: [], quote: "" } };
    act(() => { ReactDOM.render(<ExaminerSettlement data={data} loadCall={jest.fn()} assessment={assessment}
        model="GLM-5.3" onModelChange={jest.fn()} onAssess={jest.fn()} onSummarize={jest.fn()}/>, root); });
    expect(root.querySelector(".settlement-points")!.textContent).toContain("求助内容");
    expect(root.textContent).not.toMatch(/做得较好|存在不足/);
    expect(root.querySelectorAll("blockquote")).toHaveLength(0);
    expect(root.textContent).not.toContain("u:1");
    expect(root.textContent).toContain("（原数组）");
    act(() => { root.querySelector<HTMLButtonElement>(".settlement-refs button")!.click(); });
    expect(root.querySelector(".settlement-nav [aria-current]")!.textContent).toBe("01");
});
