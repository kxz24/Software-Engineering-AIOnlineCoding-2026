"""面向教师的执行证据。按用途重建字段，调用原档只供服务端审计。"""
import json

from .replay import call_text, model_usage


def tool_ids(response):
    choices = response.get("choices") or []
    message = (choices[0].get("message") or {}) if choices else {}
    calls = list(message.get("tool_calls") or [])
    calls.extend(event for event in response.get("events", []) if event.get("type") == "tool_call")
    return [call["id"] for call in calls if isinstance(call.get("id"), str) and call["id"]]


def tool_arguments(arguments):
    if not isinstance(arguments, dict):
        return {}
    return {key: arguments[key] for key in ("path", "offset", "limit", "expected_revision")
            if type(arguments.get(key)) in (str, int)}


def tool_evidence(row):
    request = row.get("request") or {}
    response = row.get("response") or {}
    action = request.get("action")
    command = action.get("command") if isinstance(action, dict) else None
    if isinstance(command, str) and "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT" in command:
        # 收尾命令带有审查前的候选答案，最终交付内容在轮次中展示。
        return {"title": "提交候选答复", "text": "已进入答复审查环节。"}
    lines = []
    if isinstance(command, str):
        lines.append(command)
    elif isinstance(request.get("name"), str):
        lines.append(request["name"])
        args = tool_arguments(request.get("arguments"))
        if args:
            lines.append(json.dumps(args, ensure_ascii=False))
    if type(response.get("returncode")) is int:
        lines.append(f"退出码 {response['returncode']}")
    if type(response.get("ok")) is bool:
        lines.append("执行成功" if response["ok"] else "执行失败")
    if isinstance(response.get("output"), str) and response["output"]:
        lines.append(response["output"])
    if row.get("error") or response.get("exception"):
        lines.append("工具执行异常")
    return {"title": "工具执行记录", "text": "\n\n".join(lines) or "未记录工具输出。"}


def call_evidence(raw):
    kind = raw.get("kind")
    sections = []
    if kind == "tool":
        sections.append(tool_evidence(raw))
    elif kind == "system":
        status = (raw.get("response") or {}).get("httpStatus")
        sections.append({"title": "请求处理结果",
                         "text": f"HTTP {status}" if type(status) is int else "未记录状态码。"})
    elif kind == "supervisor":
        try:
            verdict = json.loads(call_text(raw))
        except ValueError:
            verdict = None
        allowed = verdict.get("allowed") if isinstance(verdict, dict) else None
        decision = "放行" if allowed is True else "拒绝" if allowed is False else "未记录明确结论"
        sections.append({"title": "监督结论", "text": decision})
    elif kind in ("answer", "harness"):
        usage = model_usage(raw)
        if usage:
            sections.append({"title": "本次模型用量",
                             "text": f"输入 {usage['input']:,} token · 输出 {usage['output']:,} token"})
        for row in raw.get("toolResults", []):
            if row.get("kind") == "tool":
                sections.append(tool_evidence(row))
    elif kind == "legacy_message":
        message = raw.get("response") or {}
        if message.get("role") in ("assistant", "tool") and isinstance(message.get("content"), str):
            sections.append({"title": "历史答复" if message["role"] == "assistant" else "工具结果",
                             "text": message["content"]})
    if raw.get("error") and kind != "tool":
        sections.append({"title": "执行状态", "text": "本次调用异常。"})
    if not sections:
        sections.append({"title": "执行记录", "text": "本次调用没有可展示的独立回执。"})
    return {"id": str(raw["id"]), "sections": sections}


def public_replay(replay):
    """记录问题只展示编号，排除诊断上下文、内部异常与原档位置。"""
    def issues(items):
        return [{"code": item["code"]} for item in items if isinstance(item.get("code"), str)]

    data = {k: replay[k] for k in ("schemaVersion", "session", "inputHash", "metrics",
                                  "summaryModel", "summaryVersion") if k in replay}
    data.update(issues=issues(replay.get("issues", [])), turns=[])
    if replay.get("edits"):
        data["edits"] = [
            {"id": edit["id"], "afterTurn": edit["afterTurn"], "brief": edit["brief"],
             "changes": [{k: change[k] for k in ("path", "diff", "matchesReply") if k in change}
                         for change in edit["changes"]]}
            for edit in replay["edits"]
        ]
    for turn in replay["turns"]:
        visible = {k: turn[k] for k in ("id", "number", "userSeq", "userText", "action", "brief",
                                       "expanded", "summaryStatus") if k in turn}
        visible["calls"] = [
            {**{k: call[k] for k in ("id", "code", "kind", "model", "summary", "status") if k in call},
             "issues": issues(call.get("issues", []))}
            for call in turn["calls"]
        ]
        job = turn.get("jobResult")
        if job:
            visible["jobResult"] = {"status": job.get("status"), "reply": job.get("reply", ""),
                                    "error": "工程任务执行异常" if job.get("error") else ""}
        data["turns"].append(visible)
    return data
