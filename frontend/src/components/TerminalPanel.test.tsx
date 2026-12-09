import React from "react";
import ReactDOM from "react-dom";
import { act, Simulate } from "react-dom/test-utils";
import { TerminalPanel } from "./TerminalPanel";
import { terminalRequest } from "../api/client";

let mockOnInput: (data: string) => void;
const mockDispose = jest.fn();
jest.mock("@xterm/xterm", () => ({ Terminal: jest.fn().mockImplementation(() => ({
    loadAddon: jest.fn(), open: jest.fn(), focus: jest.fn(), write: jest.fn(), dispose: mockDispose,
    onData: (callback: (data: string) => void) => { mockOnInput = callback; },
    onResize: jest.fn(), cols: 80, rows: 24,
})) }));
jest.mock("@xterm/addon-fit", () => ({ FitAddon: jest.fn().mockImplementation(() => ({ fit: jest.fn() })) }));
jest.mock("../api/client", () => ({ terminalRequest: jest.fn() }));

describe("交互终端", () => {
    let container: HTMLDivElement;
    const problem: any = { problemId: 1, type: "algorithm", language: "python" };
    const render = (p = problem) => ReactDOM.render(
        <TerminalPanel examId={1} problem={p} code="print(input())" finished={false}/>, container);
    beforeEach(() => {
        container = document.createElement("div"); document.body.appendChild(container);
        (terminalRequest as jest.Mock).mockImplementation(async (url, method) => {
            if (method === "GET") return { status: "running", cursor: "0-0", output: "" };
            if (url.endsWith("/terminal")) return { sessionId: "session-1", command: "python3 main.py" };
            return {};
        });
    });
    afterEach(() => { act(() => { ReactDOM.unmountComponentAtNode(container); }); container.remove(); jest.clearAllMocks(); });

    it("发送键盘输入并在切题时回收会话", async () => {
        act(() => { render(); });
        await act(async () => { container.querySelector<HTMLButtonElement>("button")!.click(); });
        await act(async () => { mockOnInput("12\r"); });
        expect(terminalRequest).toHaveBeenCalledWith(expect.stringContaining("/session-1"), "POST", { data: "12\r" });
        act(() => { render({ ...problem, problemId: 2 }); });
        expect(terminalRequest).toHaveBeenCalledWith(expect.stringContaining("/session-1"), "DELETE");
        expect(mockDispose).toHaveBeenCalled();
        expect(container.textContent).toContain("未连接");
    });

    it("调整终端高度并在关闭窗口时回收会话", async () => {
        act(() => { render(); });
        await act(async () => { container.querySelector<HTMLButtonElement>("button")!.click(); });
        const height = container.querySelector<HTMLInputElement>('input[type="range"]')!;
        act(() => { height.value = "400"; Simulate.change(height); });
        const screen = container.querySelector<HTMLDivElement>(".terminal-screen")!;
        expect(screen.style.height).toBe("400px");

        const toggle = container.querySelector<HTMLButtonElement>("[aria-expanded]")!;
        const panel = document.getElementById(toggle.getAttribute("aria-controls")!)!;
        act(() => { toggle.click(); });
        expect(panel.hidden).toBe(true);
        expect(toggle.textContent).toBe("打开终端");
        expect(terminalRequest).toHaveBeenCalledWith(expect.stringContaining("/session-1"), "DELETE");
        expect(mockDispose).toHaveBeenCalled();

        act(() => { toggle.click(); });
        expect(panel.hidden).toBe(false);
        expect(screen.style.height).toBe("400px");
        expect(container.textContent).toContain("未连接");
    });

    it("关闭启动中的终端后先回收旧会话，再创建新会话", async () => {
        let finishOpening: (result: object) => void = () => {};
        const request = terminalRequest as jest.Mock;
        request.mockImplementationOnce(() => new Promise(resolve => { finishOpening = resolve; }));
        act(() => { render(); });
        await act(async () => { container.querySelector<HTMLButtonElement>("button")!.click(); });

        const toggle = container.querySelector<HTMLButtonElement>("[aria-expanded]")!;
        act(() => { toggle.click(); });
        act(() => { toggle.click(); });
        await act(async () => { container.querySelector<HTMLButtonElement>("button")!.click(); });
        expect(request.mock.calls).toHaveLength(1);

        await act(async () => { finishOpening({ sessionId: "first-session", command: "python3 main.py" }); });
        expect(request.mock.calls[1]).toEqual([expect.stringContaining("/first-session"), "DELETE"]);
        expect(request.mock.calls[2]).toEqual(["/api/v1/my/exams/1/problems/1/terminal", "POST", "print(input())"]);
    });

    it("显示启动错误并允许重新启动", async () => {
        (terminalRequest as jest.Mock).mockRejectedValueOnce(new Error("终端服务暂时不可用"));
        act(() => { render(); });
        await act(async () => { container.querySelector<HTMLButtonElement>("button")!.click(); });
        expect(container.querySelector('[role="alert"]')!.textContent).toBe("终端服务暂时不可用");
        expect(container.querySelector<HTMLButtonElement>("button")!.disabled).toBe(false);
    });
});
