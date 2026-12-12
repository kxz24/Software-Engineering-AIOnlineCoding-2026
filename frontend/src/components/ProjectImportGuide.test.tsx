import React from "react";
import ReactDOM from "react-dom";
import { act, Simulate } from "react-dom/test-utils";
import { inspectZip, ProjectImportGuide } from "./ProjectImportGuide";
import { readFileSync } from "fs";
import { TextDecoder } from "util";

describe("工程题导入引导", () => {
    const host = document.createElement("div");
    const bytes = readFileSync("public/project-template.zip");
    const archive = {
        name: "template.zip", size: bytes.length,
        arrayBuffer: async () => Uint8Array.from(bytes).buffer,
    } as File;
    beforeAll(() => { Object.defineProperty(window, "TextDecoder", { configurable: true, value: TextDecoder }); });
    afterEach(() => { act(() => { ReactDOM.unmountComponentAtNode(host); }); });

    it("根目录检查可读取下载模板，损坏或超限文件不能继续", async () => {
        await expect(inspectZip(archive)).resolves.toBe(9);
        await expect(inspectZip({ ...archive, size: 9 * 1024 * 1024 })).rejects.toThrow("8 MB");
        await expect(inspectZip({ ...archive, arrayBuffer: async () => new ArrayBuffer(12) })).rejects.toThrow("ZIP");
    });

    it("题面和运行配置独立展示，确认后只上传一次", async () => {
        const upload = jest.fn().mockResolvedValue(undefined);
        act(() => { ReactDOM.render(<ProjectImportGuide onImport={upload}/>, host); });
        const confirm = host.querySelector<HTMLButtonElement>("aside .pkg-primary")!;
        expect(confirm.disabled).toBe(true);
        expect(host.querySelector("pre")!.textContent).toContain("runCommand");
        expect(host.querySelector("pre")!.textContent).not.toContain("description");
        act(() => { Simulate.click(host.querySelectorAll("nav button")[1]); });
        expect(host.querySelector("pre")!.textContent).toContain("## 输入与输出");
        const input = host.querySelector("input")!;
        Object.defineProperty(input, "files", { value: [archive] });
        await act(async () => { Simulate.change(input); });
        expect(upload).not.toHaveBeenCalled();
        expect(confirm.disabled).toBe(false);
        await act(async () => { Simulate.click(confirm); });
        expect(upload).toHaveBeenCalledTimes(1);
        expect(upload).toHaveBeenCalledWith(archive);
    });
});
