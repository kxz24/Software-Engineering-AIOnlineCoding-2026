"""本机 Demo 服务：只读取明示的冻结示例，模型密钥保留在服务端环境中。"""
import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
from threading import Lock
from urllib.parse import urlsplit, parse_qs

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(HERE))
from agent.review_evidence import call_evidence, public_replay
from demo_data import (FIXTURES, all_records, call_record, read_json, replay_data,
                       assessment_source, assessment_data)

LOCKS = {}


def case_index():
    index = read_json(FIXTURES / "index.json")
    # 本地题包的原始记录保存在被 Git 忽略的目录，只读取明确登记的案例。
    extra = ROOT / "tmp" / "agent-review" / "index.json"
    if extra.is_file():
        index["cases"].extend(c for c in read_json(extra)["cases"]
                              if re.fullmatch(r"local-[a-z0-9_-]+", c["id"]))
    return index


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "frontend/build"), **kwargs)

    def json_response(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def case_folder(self, case_id):
        if not re.fullmatch(r"[a-z0-9_-]+", case_id):
            raise ValueError("无效案例")
        allowed = {case["id"] for case in case_index()["cases"]}
        if case_id not in allowed:
            raise FileNotFoundError("案例不存在")
        if case_id.startswith("local-"):
            return ROOT / "tmp" / "agent-review" / case_id
        return FIXTURES / case_id

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path.startswith("/review-demo/"):
            try:
                parts = parsed.path.split("/")[2:]
                if parts == ["index"]:
                    return self.json_response(case_index())
                folder = self.case_folder(parts[0])
                if len(parts) == 2 and parts[1] == "assessment":
                    from agent.replay_summary import MODELS
                    model = parse_qs(parsed.query).get("model", [MODELS[0]])[0]
                    if model not in MODELS:
                        raise ValueError("未配置的模型")
                    return self.json_response(assessment_data(folder, model))
                if len(parts) == 1:
                    model = parse_qs(parsed.query).get("model", ["DeepSeek-V4-Pro-0813"])[0]
                    from agent.replay_summary import MODELS
                    if model not in MODELS:
                        raise ValueError("未配置的模型")
                    return self.json_response(public_replay(replay_data(folder, model)))
                if len(parts) == 3 and parts[1] == "calls":
                    raw = call_record(folder, parts[2])
                    raw["toolResults"] = raw.get("toolResults", []) + [
                        call_record(folder, item) for item in raw.get("toolResultIds", [])]
                    return self.json_response(call_evidence(raw))
                raise FileNotFoundError()
            except (ValueError, KeyError, FileNotFoundError) as exc:
                return self.json_response({"message": str(exc) or "记录不存在"}, 404)
        if parsed.path.startswith("/demo/agent-review"):
            # 只有独立的本机演示服务注入标记，OJ 的常规构建不开放演示路由。
            page = (ROOT / "frontend/build/index.html").read_bytes()
            page = page.replace(b"<head>", b'<head><meta name="local-review-demo">', 1)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        return super().do_GET()

    def do_POST(self):
        from agent.replay_summary import MODELS, generate_replay_summary, ReplaySummaryError
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.headers.get('Host')}":
            return self.json_response({"message": "只接受同源请求"}, 403)
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.json_response({"message": "需要 JSON 请求"}, 415)
        parts = urlsplit(self.path).path.split("/")[2:]
        if len(parts) != 2 or parts[1] not in ("summary", "assessment"):
            return self.json_response({"message": "接口不存在"}, 404)
        try:
            folder = self.case_folder(parts[0])
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size < 4096:
                raise ValueError("无效请求大小")
            body = json.loads(self.rfile.read(size))
            model = body.get("model", MODELS[0])
            if model not in MODELS:
                raise ValueError("未配置的模型")
            lock = LOCKS.setdefault(str(folder), Lock())
            if not lock.acquire(blocking=False):
                return self.json_response({"message": "本案例正在生成概述"}, 409)
            try:
                if parts[1] == "assessment":
                    from agent.assessment import generate_assessment
                    content, attempts = generate_assessment(assessment_source(folder), model)
                    (folder / f"assessment-{model}.json").write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
                    (folder / f"assessment-attempts-{model}.json").write_text(json.dumps(attempts, ensure_ascii=False, indent=2), encoding="utf-8")
                    return self.json_response(assessment_data(folder, model))
                summary, attempts = generate_replay_summary(read_json(folder / "replay.json"), all_records(folder), model)
                (folder / f"summary-{model}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
                (folder / f"attempts-{model}.json").write_text(json.dumps(attempts, ensure_ascii=False, indent=2), encoding="utf-8")
                return self.json_response(public_replay(replay_data(folder, model)))
            finally:
                lock.release()
        except ReplaySummaryError as exc:
            from datetime import datetime
            failure = folder / (parts[1] + "-failed-" + datetime.now().strftime("%Y%m%d%H%M%S%f") + ".json")
            failure.write_text(json.dumps(exc.attempts, ensure_ascii=False, indent=2), encoding="utf-8")
            return self.json_response({"message": "模型生成失败，请检查服务端记录"}, 502)
        except (ValueError, KeyError, FileNotFoundError) as exc:
            return self.json_response({"message": str(exc)}, 400)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--env-file", type=Path)
    args = parser.parse_args()
    if args.env_file:
        from dotenv import load_dotenv
        load_dotenv(args.env_file, override=True)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.settings")
    import django
    django.setup()
    if not (ROOT / "frontend/build/index.html").exists():
        raise SystemExit("请先在 frontend 中运行 npm run build")
    print(f"Demo: http://127.0.0.1:{args.port}/demo/agent-review", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
