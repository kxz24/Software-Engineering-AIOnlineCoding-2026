import React from "react";
import ReactDOM from "react-dom";
import { Pagination } from "./Pagination";

const pageInfo = {
    page: 2,
    pageSize: 10,
    total: 55,
    pageCount: 6,
    hasPrevious: true,
    hasNext: true,
};

describe("Pagination", () => {
    const mount = (onChange: (page: number) => void) => {
        const container = document.createElement("div");
        document.body.appendChild(container);
        ReactDOM.render(<Pagination page={pageInfo} onChange={onChange}/>, container);
        return container;
    };

    afterEach(() => {
        document.body.innerHTML = "";
    });

    it("展示总条数与页码并回调翻页", () => {
        const onChange = jest.fn();
        const container = mount(onChange);
        expect(container.textContent).toContain("55");
        const buttons = container.querySelectorAll("button");
        expect(buttons.length).toBeGreaterThan(0);
        const next = buttons[buttons.length - 1] as HTMLButtonElement;
        next.click();
        expect(onChange).toHaveBeenCalledWith(3);
    });

    it("没有数据时不渲染", () => {
        const container = document.createElement("div");
        ReactDOM.render(
            <Pagination page={{ ...pageInfo, total: 0 }} onChange={() => undefined}/>,
            container
        );
        expect(container.innerHTML).toBe("");
        ReactDOM.unmountComponentAtNode(container);
    });
});
