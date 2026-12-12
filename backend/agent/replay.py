"""三级回放的轻量索引及完整载荷读取；概述独立缓存，不改写原话。"""
import hashlib
import json
import re
from collections import defaultdict

SCHEMA_VERSION = 1
PREFIXES = {"harness": "H", "answer": "Q", "supervisor": "S", "tool": "T", "system": "E"}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def model_usage(raw):
    response = raw.get("response") or {}
    usage = response.get("usage")
    if not isinstance(usage, dict):
        events = [event for event in response.get("events", []) if event.get("type") == "usage"]
        usage = (events[-1].get("usage") or events[-1]) if events else {}
    values = {"input": usage.get("prompt_tokens", usage.get("inputTokens")),
              "output": usage.get("completion_tokens", usage.get("outputTokens"))}
    return values if all(type(value) is int and value >= 0 for value in values.values()) else None


def session_metrics(users, records):
    coding = [row for row in records if row.get("kind") in ("answer", "harness")]
    unknown = any(row.get("kind") in ("legacy_message", "model", "unknown") for row in records)
    usages = [(row.get("preview") or {}).get("usage") if "preview" in row else model_usage(row)
              for row in coding]
    complete = not unknown and all(usage is not None for usage in usages)
    return {"codingTokens": sum(usage["input"] + usage["output"] for usage in usages if usage)
                if complete else None,
            "recordedCodingTokens": sum(usage["input"] + usage["output"] for usage in usages if usage),
            "codingUsageComplete": complete, "missingUsageCalls": sum(usage is None for usage in usages),
            "dialogueRounds": len(users), "modelActionRounds": len(coding) if not unknown else None,
            "recordedModelActionRounds": len(coding),
            "userPromptCharacters": sum(len(user["content"]) for user in users),
            "promptLengthUnit": "Unicode 码点，含空白",
            "modelActionDefinition": "解答模型实际请求次数，排除工具、监督、概述和评价模型"}


def call_text(raw):
    if "preview" in raw:
        return raw["preview"].get("text", "")
    response = raw.get("response") or {}
    if not isinstance(response, dict):
        return ""
    choices = response.get("choices") or []
    if choices:
        return str((choices[0].get("message") or {}).get("content") or "")
    return "".join(event.get("text", "") for event in response.get("events", [])
                   if event.get("type") == "delta")


def command_text(raw):
    if "preview" in raw:
        return raw["preview"].get("command", "")
    request = raw.get("request") or {}
    action = request.get("action") or {}
    if not isinstance(action, dict):
        action = {}
    if action.get("command"):
        return str(action["command"])
    response = raw.get("response") or {}
    choices = response.get("choices") or []
    calls = (choices[0].get("message") or {}).get("tool_calls", []) if choices else []
    calls += [event for event in response.get("events", []) if event.get("type") == "tool_call"]
    commands = []
    for call in calls:
        arguments = (call.get("function") or call).get("arguments", {})
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                continue
        if isinstance(arguments, dict) and arguments.get("command"):
            commands.append(str(arguments["command"]))
    return "\n".join(commands)


def compact_call(raw):
    """只压缩生成概述的输入；完整载荷始终保存在原记录中。"""
    response = raw.get("response") or {}
    request = raw.get("request") or {}
    choices = response.get("choices") or []
    tool_calls = (((choices[0].get("message") or {}).get("tool_calls") or []) if choices else [])
    tool_calls += [event for event in response.get("events", []) if event.get("type") == "tool_call"]
    reply = call_text(raw)
    if len(reply) > 3000:
        reply = reply[:1400] + "\n[中间内容省略]\n" + reply[-1500:]
    return {"id": str(raw["id"]), "kind": raw.get("kind", "unknown"),
            "text": reply, "command": command_text(raw)[:1600],
            "output": str(response.get("output", response.get("body", "")))[-1800:],
            "httpStatus": response.get("httpStatus"),
            "returncode": response.get("returncode"), "error": raw.get("error", "")[:500],
            "issues": raw.get("issues", []),
            "usage": model_usage(raw),
            "toolCallIds": [call["id"] for call in tool_calls if call.get("id")],
            "tools": [{"name": (call.get("function") or call).get("name"),
                       "arguments": (call.get("function") or call).get("arguments")}
                      for call in tool_calls],
            "receivedTools": [{"tool_call_id": item.get("tool_call_id"),
                               "content": str(item.get("content", ""))[-1800:]}
                              for item in raw.get("toolResults", [])],
            "toolCallId": request.get("tool_call_id") or (request.get("action", {}).get("tool_call_id")
                if isinstance(request.get("action"), dict) else None)}


def fallback_call_summary(raw):
    """模型概述生成前，使用可以从原记录确认的具体动作。"""
    if raw.get("error"):
        return "记录调用异常并保留原始错误"
    command = command_text(raw)
    if raw.get("kind") == "supervisor":
        text = call_text(raw)
        try:
            verdict = json.loads(text)
            if verdict.get("allowed") is False:
                return "拒绝候选操作并返回整改依据"
            if verdict.get("allowed") is True:
                return "核对请求范围并放行当前候选"
        except (ValueError, TypeError):
            pass
        return "审查当前请求与候选回答范围"
    if "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT" in command:
        return "提交实现结果与本轮检查总结"
    if re.search(r"correctness|benchmark|check-len", command):
        return "执行正确性与性能检查并读取结果"
    if re.search(r"\b(make|gcc|pytest|yis|yas)\b", command):
        return "运行构建或测试并检查实际输出"
    if re.search(r"cat\s*>|write_text|sed\s+-i", command):
        return "编辑目标源码并保存当前实现"
    if command:
        return "读取工程文件或执行当前工具命令"
    if raw.get("kind") == "tool":
        return "执行授权工具并记录实际返回结果"
    if raw.get("kind") == "system":
        return "核对系统权限并记录请求处理结果"
    if raw.get("kind") == "legacy_message":
        return "交付本轮回答并记录可见原文"
    return "生成当前回答并记录模型输出"


def engineering_case(data):
    kind = data.get("session", {}).get("problemType")
    if kind:
        return kind == "engineering"
    # 早期导出的项目没有记录题型，只有工程题能产生 harness 调用。
    return (any(call.get("kind") == "harness" for t in data.get("turns", []) for call in t.get("calls", []))
            or any(e.get("actor") == "harness" for e in data.get("evidence", [])))


def build_replay(users, invocations, *, session=None, summary=None, issues=None):
    """users 和 invocations 均为按实际时间排序的数据，不包含猜测的调用。"""
    grouped = defaultdict(list)
    all_issues = list(issues or [])
    valid_users = {user["id"] for user in users}
    for raw in invocations:
        if raw.get("userId") not in valid_users:
            all_issues.append({"code": "unmapped_call", "callId": str(raw.get("id")),
                               "userId": raw.get("userId")})
        else:
            grouped[raw["userId"]].append(raw)
    fingerprints = {"users": users, "calls": [{"id": raw["id"], "userId": raw.get("userId"),
        "kind": raw.get("kind"), "model": raw.get("model"), "source": raw.get("source"),
        "hash": raw.get("payloadHash") or digest(raw)} for raw in invocations]}
    input_hash = digest(fingerprints)
    generated = summary if summary and summary.get("inputHash") == input_hash else {}
    if summary and not generated:
        all_issues.append({"code": "stale_summary"})
    generated_turns = {str(turn["id"]): turn for turn in generated.get("turns", [])}
    turns = []
    for number, user in enumerate(users, 1):
        generated_turn = generated_turns.get(str(user["id"]), {})
        generated_calls = {str(call["id"]): call for call in generated_turn.get("calls", [])}
        counters = defaultdict(int)
        calls = []
        for raw in grouped[user["id"]]:
            kind = raw.get("kind", "unknown")
            prefix = PREFIXES.get(kind, "L")
            counters[prefix] += 1
            calls.append({"id": str(raw["id"]), "code": f"{prefix}{counters[prefix]:03}",
                "kind": kind, "model": raw.get("model", ""),
                "summary": generated_calls.get(str(raw["id"]), {}).get("summary") or fallback_call_summary(raw),
                "status": "failed" if raw.get("error") else "recorded",
                "issues": raw.get("issues", []), "source": raw.get("source", "live")})
        turns.append({"id": str(user["id"]), "number": number, "userSeq": user.get("seq", number),
            "userText": user["content"], "action": user.get("action", "answer"),
            **({"jobResult": user["jobResult"]} if "jobResult" in user else {}),
            "brief": generated_turn.get("brief", ""), "expanded": generated_turn.get("expanded", ""),
            "summaryStatus": "ready" if generated_turn else "pending", "calls": calls})
    return {"schemaVersion": SCHEMA_VERSION, "session": session or {}, "inputHash": input_hash,
            "turns": turns, "issues": all_issues,
            "metrics": session_metrics(users, invocations),
            "summaryModel": generated.get("model", ""), "summaryVersion": generated.get("promptVersion", "")}


def session_records(session, include_payload=False):
    users = [{"id": message.pk, "seq": message.seq, "content": message.content,
              "action": message.requested_action} for message in session.messages.filter(role="user")]
    queryset = session.invocations.order_by("id")
    if not include_payload:
        queryset = queryset.defer("request", "response")
    rows = []
    for item in queryset:
        row = {"id": item.pk, "userId": item.user_message_id, "kind": item.kind,
               "model": item.model, "error": item.error, "issues": item.issues,
               "source": item.source, "preview": item.preview, "payloadHash": item.payload_hash}
        if include_payload:
            row.update(request=item.request, response=item.response)
        rows.append(row)
    # harness 内部的收尾命令与审查后真正展示的答复可能不同。
    jobs = {job.user_message_id: job for job in session.harness_jobs.only("user_message_id", "status", "result", "error")}
    for user in users:
        job = jobs.get(user["id"])
        if job:
            user["jobResult"] = {"status": job.status, "reply": job.result, "error": job.error}
    requests = session.turn_requests.exclude(status=0).order_by("created")
    indexed_users = {user["id"]: user for user in users}
    for event in requests:
        if event.user_message_id in indexed_users:
            indexed_users[event.user_message_id]["createdAt"] = event.created.isoformat()
            if isinstance(event.request.get("content"), str):
                indexed_users[event.user_message_id]["content"] = event.request["content"]
        elif event.user_message_id is None and isinstance(event.request.get("content"), str):
            identity = f"request-{event.pk}"
            users.append({"id": identity, "seq": None, "content": event.request["content"],
                          "action": event.request.get("action", "answer"), "createdAt": event.created.isoformat()})
            row = {"id": identity, "userId": identity, "kind": "system", "source": "request_audit",
                   "request": event.request, "response": {"httpStatus": event.status, "body": event.response}}
            row["preview"] = compact_call(row)
            row["payloadHash"] = digest(row)
            rows.append(row)
    if requests.exists():
        times = {message.pk: message.created.isoformat() for message in session.messages.filter(role="user")}
        users.sort(key=lambda user: user.get("createdAt") or times.get(user["id"], ""))
    issues = []
    # 对旧数据只展示实际留存的消息，不虚构模型原始 prompt 或缺失的调用轮次。
    recorded = {row["userId"] for row in rows}
    if {user["id"] for user in users} <= recorded:
        return users, rows, issues
    current = None
    for message in session.messages.order_by("seq"):
        if message.role == "user":
            current = message.pk
        elif message.role in ("assistant", "tool") and current is not None and current not in recorded:
            rows.append({"id": f"message-{message.pk}", "userId": current, "kind": "legacy_message",
                "request": {}, "response": {"content": message.content,
                    "toolCalls": message.tool_calls, "role": message.role}, "source": "legacy_message",
                "issues": [{"code": "original_model_request_unavailable"}]})
    if any(row["kind"] == "legacy_message" for row in rows):
        issues.append({"code": "legacy_capture", "message": "旧会话仅保留已存消息，缺少模型请求载荷"})
    return users, rows, issues


def replay_for_session(session):
    from .replay_summary import PROMPT_VERSION
    users, rows, issues = session_records(session)
    stored = (session.replay_summaries.filter(prompt_version=PROMPT_VERSION)
              .exclude(content={}).defer("attempts").order_by("-id").first())
    from .edit_replay import attach_edits
    replay = build_replay(users, rows, session={"id": session.pk, "student": session.student.username,
        "problemTitle": session.problem.title, "problemType": session.problem.type, "level": session.level},
        summary=stored.content if stored else None, issues=issues)
    attach_edits(session, users, replay)
    return replay
