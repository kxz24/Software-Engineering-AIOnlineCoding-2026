import React from "react";
import ReactDOM from "react-dom";
import { act, Simulate } from "react-dom/test-utils";
import { FileTree } from "./FileTree";

test("展开目录、区分同名文件，并在新建文件后定位到所在目录", () => {
    const root = document.createElement("div");
    const select = jest.fn();
    const paths = ["client/main.c", "server/src/main.c"];
    function render(active: string) {
        act(() => { ReactDOM.render(<FileTree paths={paths} active={active} select={select}/>, root); });
    }
    const button = (path: string) => root.querySelector('button[title="' + path + '"]');
    render(paths[0]);
    expect(button(paths[1])!.textContent).toBe("main.c");
    act(() => { Simulate.click(button(paths[1])!); });
    expect(select).toHaveBeenCalledWith(paths[1]);
    act(() => { Simulate.click(button("server/")!); });
    expect(button(paths[1])).toBeNull();
    expect(button(paths[0])!.getAttribute("aria-current")).toBe("true");
    paths.push("server/src/new.c");
    render(paths[2]);
    expect(button(paths[2])!.getAttribute("aria-current")).toBe("true");
    act(() => { ReactDOM.unmountComponentAtNode(root); });
});
