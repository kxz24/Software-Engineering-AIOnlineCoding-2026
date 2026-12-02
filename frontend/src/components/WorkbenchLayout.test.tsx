import React, { useEffect } from "react";
import ReactDOM from "react-dom";
import { act, Simulate } from "react-dom/test-utils";
import { SplitPane } from "./SplitPane";
import { WorkbenchLayout } from "./WorkbenchLayout";

let host: HTMLDivElement;
beforeEach(() => {
    host = document.createElement("div");
    document.body.appendChild(host);
});
afterEach(() => {
    act(() => { ReactDOM.unmountComponentAtNode(host); });
    host.remove();
});

const Pointer = Simulate as typeof Simulate & Record<"pointerDown" | "pointerMove" | "pointerUp" | "pointerCancel", (element: Element, data?: object) => void>;

function separator(label: string): HTMLElement {
    return host.querySelector<HTMLElement>('[role="separator"][aria-label="' + label + '"]')!;
}

it.each(["horizontal", "vertical"] as const)("%s 分隔条支持拖动、边界限制和取消拖动", direction => {
    act(() => { ReactDOM.render(<SplitPane label="分隔" direction={direction} initialSize={30}
        first={<div>题目</div>} second={<div>编辑器</div>}/>, host); });
    const handle = separator("分隔");
    const capture = jest.fn();
    handle.setPointerCapture = capture;
    handle.releasePointerCapture = jest.fn();
    host.firstElementChild!.getBoundingClientRect = () => ({ width: 1008, height: 508 } as DOMRect);
    const point = (value: number) => ({ pointerId: 1, button: 0,
        clientX: direction === "horizontal" ? value : 0,
        clientY: direction === "vertical" ? value : 0 });
    act(() => Pointer.pointerDown(handle, point(100)));
    expect(capture).toHaveBeenCalledWith(1);
    act(() => Pointer.pointerMove(handle, point(direction === "horizontal" ? 200 : 150)));
    expect(handle.getAttribute("aria-valuenow")).toBe("40");
    act(() => Pointer.pointerMove(handle, point(5000)));
    expect(handle.getAttribute("aria-valuenow")).toBe("90");
    act(() => Pointer.pointerCancel(handle));
    act(() => Pointer.pointerMove(handle, point(100)));
    expect(handle.getAttribute("aria-valuenow")).toBe("90");
    act(() => Simulate.doubleClick(handle));
    expect(handle.getAttribute("aria-valuenow")).toBe("30");
    act(() => Pointer.pointerDown(handle, point(100)));
    act(() => Pointer.pointerUp(handle, point(100)));
    act(() => Pointer.pointerMove(handle, point(300)));
    expect(handle.releasePointerCapture).toHaveBeenCalledWith(1);
    expect(handle.getAttribute("aria-valuenow")).toBe("30");
});

it("键盘按分隔方向调整，支持上下限和恢复比例", () => {
    act(() => { ReactDOM.render(<SplitPane label="高度" direction="vertical" initialSize={36}
        first={<div/>} second={<div/>}/>, host); });
    const handle = separator("高度");
    const press = (key: string) => act(() => Simulate.keyDown(handle, { key }));
    press("ArrowDown");
    expect(handle.getAttribute("aria-valuenow")).toBe("38");
    press("ArrowRight");
    expect(handle.getAttribute("aria-valuenow")).toBe("38");
    press("Home");
    press("ArrowUp");
    expect(handle.getAttribute("aria-valuenow")).toBe("10");
    press("End");
    press("ArrowDown");
    expect(handle.getAttribute("aria-valuenow")).toBe("90");
    press("Enter");
    expect(handle.getAttribute("aria-valuenow")).toBe("36");
});

it("隐藏和恢复窗口保留输入、组件实例及调整后的比例", () => {
    const unmount = jest.fn();
    function Agent() {
        useEffect(() => () => unmount(), []);
        return <textarea aria-label="助教草稿" defaultValue=""/>;
    }
    act(() => { ReactDOM.render(<WorkbenchLayout workspace={<nav>任务列表</nav>}
        problem={<article>题目内容</article>} editor={<textarea aria-label="代码"/>}
        agent={<Agent/>}/>, host); });
    const draft = host.querySelector<HTMLTextAreaElement>('[aria-label="助教草稿"]')!;
    const editor = host.querySelector<HTMLTextAreaElement>('[aria-label="代码"]')!;
    draft.value = "保留我的提问";
    editor.value = "保留我的代码";
    act(() => Simulate.keyDown(separator("调整助教宽度"), { key: "ArrowLeft" }));
    const toggle = (label: string) => act(() => Simulate.click(
        Array.from(host.querySelectorAll("button")).find(button => button.textContent!.trim() === label)!));
    toggle("助教");
    expect(draft.closest("[hidden]")).not.toBeNull();
    expect(host.querySelector('[aria-label="调整助教宽度"]')).toBeNull();
    toggle("工作区");
    toggle("题目");
    expect(host.querySelectorAll('[role="separator"]').length).toBe(0);
    expect(editor.closest("[hidden]")).toBeNull();
    toggle("助教");
    expect(draft.closest("[hidden]")).toBeNull();
    expect(separator("调整助教宽度").getAttribute("aria-valuenow")).toBe("66");
    expect(host.querySelector('[aria-label="助教草稿"]')).toBe(draft);
    expect(draft.value).toBe("保留我的提问");
    expect(editor.value).toBe("保留我的代码");
    expect(unmount).not.toHaveBeenCalled();
    toggle("恢复默认布局");
    expect(host.querySelectorAll("[hidden]").length).toBe(0);
    expect(host.querySelectorAll('[role="separator"]').length).toBe(3);
    expect(separator("调整助教宽度").getAttribute("aria-valuenow")).toBe("68");
    expect(separator("调整工作区宽度").getAttribute("aria-valuenow")).toBe("18");
    expect(separator("调整题目高度").getAttribute("aria-valuenow")).toBe("36");
    expect(host.querySelector('[aria-label="代码"]')).toBe(editor);
    expect(unmount).not.toHaveBeenCalled();
});
