import React from "react";
import ReactDOM from "react-dom";
import { act, Simulate } from "react-dom/test-utils";
import { MemoryRouter } from "react-router-dom";
import { createClass, fetchClasses } from "../../api/classes";
import { toast } from "../../components/Toast";
import { ClassManagePage } from "./ClassManagePage";

jest.mock("react-redux", () => ({ useSelector: () => ({ role: "teacher" }) }));
jest.mock("../../layouts/TeacherLayout", () => ({ TeacherLayout: ({ children }: any) => children }));
jest.mock("../../components/Toast", () => ({ toast: jest.fn() }));
jest.mock("../../api/classes", () => ({
    fetchClasses: jest.fn(),
    createClass: jest.fn(),
    fetchCourseMaterials: async () => ({ materials: [] }),
}));

describe("新建课程", () => {
    let host: HTMLDivElement;
    const render = async () => {
        await act(async () => {
            ReactDOM.render(<MemoryRouter><ClassManagePage/></MemoryRouter>, host);
        });
        return {
            input: host.querySelector<HTMLInputElement>(".page-actions input")!,
            button: host.querySelector<HTMLButtonElement>(".page-actions button")!,
        };
    };
    beforeEach(() => {
        jest.resetAllMocks();
        host = document.createElement("div");
        document.body.appendChild(host);
        (fetchClasses as jest.Mock).mockResolvedValue({ classes: [] });
    });
    afterEach(() => {
        act(() => { ReactDOM.unmountComponentAtNode(host); });
        host.remove();
    });

    it("空名称时提示并聚焦，填写后创建并选中课程", async () => {
        const { input, button } = await render();
        act(() => { button.click(); });
        expect(document.activeElement).toBe(input);
        expect(toast).toHaveBeenCalledWith("请输入课程名称", "warning");
        expect(createClass).not.toHaveBeenCalled();
        const course = { id: 1, name: "软工", inviteCode: "ABCD1234", memberCount: 0, status: "approved" };
        (createClass as jest.Mock).mockResolvedValue(course);
        (fetchClasses as jest.Mock).mockResolvedValue({ classes: [course] });
        input.value = " 软工 ";
        act(() => { Simulate.change(input); });
        await act(async () => { button.click(); });
        expect(createClass).toHaveBeenCalledWith("软工");
        expect(host.textContent).toContain("ABCD1234");
        expect(input.value).toBe("");
    });

    it("中文输入法选词时不提交，过长的名称不创建", async () => {
        const { input, button } = await render();
        input.value = "软工";
        act(() => { Simulate.change(input); });
        act(() => { Simulate.keyDown(input, { key: "Enter", nativeEvent: new KeyboardEvent("keydown", { isComposing: true }) }); });
        expect(createClass).not.toHaveBeenCalled();
        input.value = "课".repeat(81);
        act(() => { Simulate.change(input); });
        act(() => { button.click(); });
        expect(toast).toHaveBeenCalledWith("课程名称不能超过 80 个字符", "warning");
        expect(createClass).not.toHaveBeenCalled();
    });

    it("列表请求失败后可重试，重试不创建课程", async () => {
        (fetchClasses as jest.Mock).mockRejectedValueOnce(new Error("网络错误"));
        const { button } = await render();
        expect(button.textContent).toBe("重新加载课程");
        await act(async () => { button.click(); });
        expect(button.textContent).toBe("新建课程");
        expect(createClass).not.toHaveBeenCalled();
    });
});
