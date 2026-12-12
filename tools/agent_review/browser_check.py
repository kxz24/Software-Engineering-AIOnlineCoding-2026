"""本机无头浏览器验收；不操控桌面。需要测试依赖 playwright 与本机 Chromium。"""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8767/demo/agent-review")
    parser.add_argument("--chromium", type=Path, required=True)
    parser.add_argument("--generate", action="store_true", help="同时真实调用评价与概述模型")
    parser.add_argument("--output", type=Path, default=ROOT / "tests/agent_review/results/browser")
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, executable_path=str(args.chromium))
        page = browser.new_page(viewport={"width": 1400, "height": 1050}, device_scale_factor=1)
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: requests.append(request.url))
        page.goto(args.url)
        expect(page.get_by_role("heading", name="考生结算", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name="统计指标", exact=True)).to_be_visible()
        page.get_by_role("button", name="指标解读说明").click()
        expect(page.get_by_role("note")).to_contain_text("故仅仅列出供面试官参考")
        assert not any("/calls/" in request for request in requests), "执行证据应按需读取"
        page.screenshot(path=str(output / "01-settlement.png"), full_page=True)
        turns = page.locator(".replay-turn")
        first = turns.nth(0)
        first.locator(".replay-expanded > summary").click()
        first.locator(".replay-calls > summary").click()
        first.locator(".replay-calls li button").first.click()
        expect(page.get_by_role("dialog")).to_be_visible()
        expect(page.locator(".replay-payload")).not_to_be_empty()
        expect(page.get_by_role("button", name="复制执行证据", exact=True)).to_be_enabled()
        expect(page.get_by_role("button", name="原始输入", exact=True)).to_have_count(0)
        page.screenshot(path=str(output / "02-call-detail.png"))
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)
        assert first.locator(".replay-calls").evaluate("node => node.open")
        assert first.locator(".replay-expanded").evaluate("node => node.open")
        page.get_by_label("选择回放案例").select_option("al")
        expect(page.locator(".settlement-alert")).to_be_visible(timeout=10000)
        page.screenshot(path=str(output / "03-alert.png"), full_page=True)
        page.locator(".settlement-refs button").first.click()
        expect(page.locator(".replay-highlight")).to_be_visible()
        page.get_by_label("切换评价模型").select_option("Qwen3.6-Flash")
        expect(page.locator("[role=status]")).to_have_count(0, timeout=10000)
        if args.generate:
            with page.expect_response(lambda response: response.url.endswith('/al/assessment') and response.request.method == 'POST', timeout=180000) as pending:
                page.get_by_role("button", name="重新生成评价", exact=True).click()
            assert pending.value.status == 200, pending.value.text()
            expect(page.locator(".settlement-alert")).to_be_visible()
            page.get_by_label("选择回放案例").select_option("ao")
            expect(page.locator(".replay-turn")).to_have_count(4)
            before = page.locator(".settlement-metrics dl").inner_text()
            with page.expect_response(lambda response: response.url.endswith('/ao/summary') and response.request.method == 'POST', timeout=240000) as pending:
                page.get_by_role("button", name="重新生成概述", exact=True).click()
            assert pending.value.status == 200, pending.value.text()
            expect(page.get_by_role("button", name="重新生成概述", exact=True)).to_be_enabled(timeout=10000)
            assert page.locator(".settlement-metrics dl").inner_text() == before, "评价/概述用量不能混入解答指标"
        page.goto(args.url + "?case=meeting")
        expect(page.locator(".replay-turn")).to_have_count(12)
        expect(page.locator(".settlement-overview")).to_be_visible()
        expect(page.locator(".settlement-points li").first).to_be_visible()
        expect(page.locator(".settlement-assessment blockquote")).to_have_count(0)
        assert "160366" in page.locator(".settlement-metrics dd").first.inner_text().replace(",", "")
        page.screenshot(path=str(output / "04-meeting.png"))
        page.get_by_role("button", name="跳转至第 9 轮", exact=True).click()
        active = page.locator(".replay-highlight")
        expect(active).to_have_attribute("data-turn-number", "9")
        active.locator(".replay-expanded > summary").click()
        expect(active.locator(".replay-expanded p")).to_be_visible()
        active.scroll_into_view_if_needed()
        page.screenshot(path=str(output / "05-meeting-evidence.png"))
        page.get_by_role("button", name="↑ 返回总评").click()
        expect(page.locator(".replay-highlight")).to_have_count(0)
        page.set_viewport_size({"width": 390, "height": 844})
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=str(output / "06-mobile.png"))
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "手机宽度溢出"
        page.set_viewport_size({"width": 620, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "窄屏不应横向溢出"
        assert not errors, errors
        (output / "checks.json").write_text(json.dumps({"status": "passed", "pageErrors": errors,
            "rawDetailRequests": [request for request in requests if "/calls/" in request],
            "liveGenerationChecked": args.generate,
            "checks": ["settlement", "metric-help", "lazy-payload", "raw-response", "escape-restores-context",
                       "alert", "evidence-jump", "model-preview", "narrow-screen", "12-turn-replay",
                       "case-deep-link", "jump-back", "mobile-390"]}, ensure_ascii=False, indent=2), encoding="utf-8")
        browser.close()
    print("browser checks passed")


if __name__ == "__main__":
    main()
