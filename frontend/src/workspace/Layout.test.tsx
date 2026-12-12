import React, { useState } from "react";
import ReactDOM from "react-dom";
import { act, Simulate } from "react-dom/test-utils";
import { Split } from "./Layout";

let root: HTMLDivElement;

beforeEach(() => { root = document.createElement("div"); document.body.appendChild(root); });
afterEach(() => { act(() => { ReactDOM.unmountComponentAtNode(root); }); root.remove(); });

function Example() {
    const [show, setShow] = useState(true);
    const [reset, setReset] = useState(0);
    return <>
        <button id="toggle" onClick={() => setShow(value => !value)}>终端</button>
        <button id="reset" onClick={() => setReset(value => value + 1)}>复位</button>
        <Split reset={reset} initial={70} minimum={24} maximum={77} vertical hideSecond={!show} label="调整终端高度"
            first={<textarea defaultValue="source"/>} second={<input defaultValue="terminal command"/>}/>
    </>;
}

test("键盘调整底部高度，布局复位后恢复默认尺寸", () => {
    act(() => { ReactDOM.render(<Example/>, root); });
    const separator = root.querySelector('[role="separator"]') as HTMLElement;
    act(() => { Simulate.keyDown(separator, { key: "ArrowUp" }); });
    expect(separator.getAttribute("aria-valuenow")).toBe("67");
    act(() => { Simulate.keyDown(separator, { key: "End" }); });
    expect(separator.getAttribute("aria-valuenow")).toBe("77");
    act(() => { Simulate.click(root.querySelector("#reset")!); });
    expect(separator.getAttribute("aria-valuenow")).toBe("70");
});

test("隐藏面板不会重新挂载编辑器和终端", () => {
    act(() => { ReactDOM.render(<Example/>, root); });
    const editor = root.querySelector("textarea")!;
    const terminal = root.querySelector("input")!;
    terminal.value = "running command";
    act(() => { Simulate.click(root.querySelector("#toggle")!); });
    expect(terminal.parentElement?.hidden).toBe(true);
    act(() => { Simulate.click(root.querySelector("#toggle")!); });
    expect(root.querySelector("textarea")).toBe(editor);
    expect(root.querySelector("input")).toBe(terminal);
    expect(terminal.value).toBe("running command");
});
