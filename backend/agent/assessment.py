"""考生评价的结构化输入与证据归属。"""
from .replay import compact_call, digest


def assessment_input(replay, records, workspace_events=None):
    evidence, turns = [], []
    by_user = {}
    for row in records:
        by_user.setdefault(str(row.get("userId")), []).append(row)
    for turn in replay["turns"]:
        number = turn["number"]
        evidence.append({"id": f"u:{number}", "turn": number, "actor": "user", "text": turn["userText"]})
        calls = {item["id"]: item for item in turn["calls"]}
        ids = []
        for row in by_user.get(turn["id"], []):
            preview = row.get("preview") or compact_call(row)
            identity = "c:" + str(row["id"])
            ids.append(identity)
            evidence.append({"id": identity, "turn": number, "actor": row.get("kind"),
                "summary": calls.get(str(row["id"]), {}).get("summary", ""),
                **{key: preview.get(key) for key in ("text", "command", "output", "returncode", "httpStatus", "error", "tools", "receivedTools", "issues")}})
        turns.append({"number": number, "userText": turn["userText"], "action": turn["action"],
            "brief": turn["brief"], "expanded": turn["expanded"], "callEvidenceIds": ids})
    evidence.extend(workspace_events or [])
    value = {"schemaVersion": 1, "session": replay["session"], "turns": turns,
        "evidence": evidence, "metrics": replay.get("metrics", {}),
        "captureIssues": replay.get("issues", []),
        "captureNote": "摘要为导航；事实以用户原文、实际回执和变更证据为准。"}
    value["inputHash"] = digest(value)
    return value


def session_assessment_input(session):
    from .models import UserWorkspaceEdit
    from .replay import replay_for_session, session_records
    replay = replay_for_session(session)
    _, records, _ = session_records(session, include_payload=False)
    edits = []
    # 以考试、考生和题目为边界；时间戳保留供考官核对，不猜测没有聊天的编辑属于哪一轮。
    for edit in UserWorkspaceEdit.objects.filter(exam=session.exam, student=session.student, problem=session.problem).order_by("id"):
        edits.append({"id": f"w:{edit.pk}", "turn": None, "actor": "workspace_save",
            "path": edit.path, "createdAt": edit.created.isoformat(),
            "revisionBefore": edit.revision_before, "revisionAfter": edit.revision_after,
            "beforeHash": digest(edit.before_text), "afterHash": digest(edit.after_text),
            "beforeExcerpt": edit.before_text[:1500], "afterExcerpt": edit.after_text[:1500],
            "excerptTruncated": len(edit.before_text) > 1500 or len(edit.after_text) > 1500})
    return assessment_input(replay, records, edits)
