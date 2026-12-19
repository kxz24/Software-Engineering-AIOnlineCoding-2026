import { fetchExamStatus, submitCode } from "../api/client";
import { pendingAttempt, submitOnce } from "./submission";

jest.mock("../api/client", () => ({ fetchExamStatus: jest.fn(), submitCode: jest.fn() }));
const post = submitCode as jest.Mock;
const status = fetchExamStatus as jest.Mock;
const key = "draft:1:2:3:submit";
const prepare = jest.fn();
beforeEach(() => {
    localStorage.clear();
    jest.resetAllMocks();
    prepare.mockResolvedValue("before");
    status.mockResolvedValue({ submissions: [] });
    Object.defineProperty(window, "crypto", { configurable: true, value: {
        getRandomValues: (a: Uint32Array) => a.fill(123),
    } });
});

test("响应丢失后查询原记录，不重新提交", async () => {
    post.mockRejectedValue({ status: 0 });
    status.mockImplementation(async () => ({ submissions: [
        { id: 89, problemId: 3, requestId: pendingAttempt(key)!.requestId },
    ] }));
    expect(await submitOnce(key, 2, 3, "python", prepare, null)).toBe(89);
    expect(post).toHaveBeenCalledTimes(1);
    expect(pendingAttempt(key)).toBeNull();
});

test.each(["before", { bundleSnapshot: { workspaceVersion: 1, workspaceRevisions: { a: 2 } } }])(
    "刷新后明确重试只发送原始内容 %p", async source => {
        prepare.mockResolvedValue(source);
        post.mockRejectedValueOnce({ status: 502 }).mockResolvedValueOnce({ submission: { id: 9 } });
        await expect(submitOnce(key, 2, 3, "python", prepare, null)).rejects.toThrow("结果未知");
        prepare.mockResolvedValue("after");
        const retry = pendingAttempt(key);
        expect(retry!.source).toEqual(source);
        await submitOnce(key, 2, 3, "python", prepare, retry);
        expect(post.mock.calls[1]).toEqual(post.mock.calls[0]);
        expect(prepare).toHaveBeenCalledTimes(1);
    });

test("连续确认只允许一个未决请求", async () => {
    post.mockRejectedValue({ status: 0 });
    await Promise.all([1, 2].map(() => submitOnce(key, 2, 3, "python", prepare, null).catch(() => null)));
    expect(post).toHaveBeenCalledTimes(1);
});
