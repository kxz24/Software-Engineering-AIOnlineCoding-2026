import { fetchAgentConfig, fetchExamReviews } from "./agent";
import { importProblemSamples, importProject, removeToken, setToken } from "./client";
import { markNotificationRead } from "./notifications";
import { fetchPracticeSubmissions } from "./practice";

const original = window.fetch;
const send = jest.fn();

beforeEach(() => {
    window.fetch = send.mockResolvedValue({ ok: true, json: async () => ({}) });
    setToken("test-token");
});

afterEach(() => {
    window.fetch = original;
    send.mockReset();
    removeToken();
});

it("保留各模块的请求路径、分页参数和登录凭据", async () => {
    await fetchAgentConfig();
    await fetchExamReviews(3);
    await fetchPracticeSubmissions(5, 2, 8);
    await markNotificationRead(7);
    expect(send.mock.calls.map(([url, options]) => [url, options.method])).toEqual([
        ["/api/v1/agent/config", "GET"],
        ["/api/v1/exams/3/agent/reviews", "GET"],
        ["/api/v1/practice/problems/5/submissions?page=2&pageSize=8", "GET"],
        ["/api/v1/notifications/7/read", "PATCH"],
    ]);
    for (const [, options] of send.mock.calls) expect(options.headers.Authorization).toBe("test-token");
});

it("题包和用例上传由浏览器填写表单边界", async () => {
    const file = new File(["data"], "test.zip");
    await importProject(file);
    await importProblemSamples(file, 5);
    for (const [, options] of send.mock.calls) {
        expect(options.headers["Content-Type"]).toBeUndefined();
        expect(options.body.get("file").name).toBe(file.name);
    }
    expect(send.mock.calls[1][1].body.get("problemId")).toBe("5");
});
