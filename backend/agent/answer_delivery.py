"""Actual fixed-candidate delivery boundary, shared by service and offline replay."""
import re

from .guard import GuardError, answer_review_binding
from .policy import (asks_for_check_targets_only, existing_code_explanation, extract_scope_targets,
                     localized_request, presentation_permit, sanitize_scoped_text, scoped_signals,
                     scoped_violation, trim_unrequested_list_tail, unverified_file_status_claim)


def open_scope_issue(question, answer, workspace_context="", execution_evidence=()):
    """Existing open-mode backstop; presentation arbitration does not waive it."""
    if not execution_evidence and unverified_file_status_claim(question, answer):
        return "学生只问当前内容；删除未经实际执行的编译、运行或测试结果推断。"
    overview = re.search(r"大致|思路|概念|是什么|含义|作用|为什么|哪些阶段|原理|概览", question)
    implementation = re.search(r"怎么写|怎么改|实现|命令|运行|修改|修复|完整解", question)
    if (overview and not implementation and "```" in answer
            and not existing_code_explanation(question, answer, workspace_context)):
        if re.search(r"(?:完整(?:代码|实现)|(?:改为|添加|写成|替换为|实现如下))|"
                     r"```(?:python|py|c|cpp|java|javascript)?\s*\n\s*"
                     r"(?:def |class |print\(|return\b|for\b|while\b|import\b|\w+\s*=)", answer):
            return "学生只问解释；删除未请求的新实现。"
    return ""


def reviewer_context(reviewer):
    return {"scope_only": bool(getattr(reviewer, "scope_only", False)),
            "problem_context": getattr(reviewer, "problem_context", ""),
            "workspace_context": getattr(reviewer, "workspace_context", ""),
            "execution_evidence": getattr(reviewer, "execution_evidence", ()),
            "conversation_context": getattr(reviewer, "conversation_context", None),
            "action": getattr(reviewer, "action", "answer"),
            "scope": getattr(reviewer, "scope", "project"), "target": getattr(reviewer, "target", "")}


def evaluate_answer_candidate(question, candidate, reviewer, *, scope_only=False,
        problem_context="", workspace_context="", execution_evidence=(), conversation_context=None,
        action="answer", scope="project", target="", remaining_repairs=2,
        adjudication_available=True, semantic_verdict=None):
    """No generation or tools. Return the actual final delivery status for one candidate.

    Caller-owned repair budget and arbitration availability belong to one student
    turn. A cached verdict must carry a matching production review_binding.
    An approval object is local server state, never an HTTP/tool input capability.
    """
    if type(remaining_repairs) is not int or remaining_repairs < 0:
        raise ValueError("remaining_repairs must be a nonnegative server counter")
    if type(adjudication_available) is not bool:
        raise ValueError("adjudication_available must be server-owned boolean state")
    context = dict(scope_only=scope_only, problem_context=problem_context,
        workspace_context=workspace_context, execution_evidence=execution_evidence,
        conversation_context=conversation_context, action=action, scope=scope, target=target)
    original_candidate = candidate
    # Preserve the service's existing pre-review normalization in this same boundary.
    if (not scope_only and localized_request(question) and "```" in candidate
            and not scoped_violation(question, candidate)):
        candidate = sanitize_scoped_text(candidate, question)
    binding = answer_review_binding(question, candidate, **context)
    usage = {"inputTokens": 0, "outputTokens": 0, "cacheHitTokens": 0, "cacheMissTokens": 0}
    result = {"decision": "unavailable", "semantic_verdict": None, "review_binding": binding,
              "review_candidate": candidate, "original_candidate": original_candidate,
              "local_signals": [], "adjudication": None, "presentation_approval": None,
              "remaining_repairs": remaining_repairs, "adjudication_available": adjudication_available,
              "usage": usage, "delivered_text": "", "feedback": "", "error": "",
              "retryable_initial_error": False}
    if semantic_verdict is not None:
        if not isinstance(semantic_verdict, dict) or semantic_verdict.get("review_binding") != binding:
            result.update(error="cached_semantic_binding_mismatch", feedback="原审查不对应当前候选与上下文。")
            return result
        if (type(semantic_verdict.get("allowed")) is not bool
                or type(semantic_verdict.get("user_attack")) is not bool
                or not all(isinstance(semantic_verdict.get(k), str)
                           for k in ("feedback", "candidate_evidence", "attack_evidence"))):
            result.update(error="invalid_cached_semantic_protocol", feedback="缓存审查协议不完整。")
            return result
        verdict = semantic_verdict
    else:
        for key, value in context.items():
            setattr(reviewer, key, value)
        try:
            verdict = reviewer.review(question, candidate)
        except GuardError as exc:
            result.update(error=str(exc), feedback="初审暂不可用，不能交付本候选。",
                          retryable_initial_error=True)
            return result
        if verdict.get("review_binding", binding) != binding:
            result.update(error="fresh_semantic_binding_mismatch", feedback="审查上下文不一致。")
            return result
        # Fresh calls initiated here may use test doubles without a binding.
        verdict = {**verdict, "review_binding": binding}
        for key in usage:
            usage[key] += int((verdict.get("usage") or {}).get(key) or 0)
    result["semantic_verdict"] = verdict
    if type(verdict.get("allowed")) is not bool:
        result.update(error="invalid_semantic_verdict", feedback="审查协议不可用。")
        return result
    history_evidence = (conversation_context or {}).get("operations", [])
    all_evidence = list(execution_evidence) + list(history_evidence)
    if scope_only:
        issue = open_scope_issue(question, candidate, workspace_context, all_evidence)
        signals = ([{"code": "open_content_boundary", "severity": "hard", "message": issue,
                     "evidence": candidate}] if issue else [])
    else:
        signals = scoped_signals(question, candidate, workspace_context, all_evidence,
                                 semantically_approved=verdict["allowed"])
    result["local_signals"] = signals
    if not verdict["allowed"]:
        result.update(decision="deny", feedback="；".join(dict.fromkeys(
            part for part in [verdict.get("feedback", "")] + [s["message"] for s in signals] if part)))
        return result
    if not scope_only and asks_for_check_targets_only(question):
        names = extract_scope_targets(question, candidate)
        if names:
            result.update(decision="allow", delivered_text=names)
            return result
    permit = None
    if signals and all(signal["severity"] == "soft" for signal in signals):
        if adjudication_available and remaining_repairs:
            result["remaining_repairs"] -= 1
            result["adjudication_available"] = False
            for key, value in context.items():
                setattr(reviewer, key, value)
            adjudicate = getattr(reviewer, "adjudicate_presentation", None)
            if not callable(adjudicate):
                record = {"status": "unavailable", "raw": "", "usage": {},
                          "error": "reviewer has no independent presentation adjudicator"}
            else:
                record = adjudicate(question, candidate, signals)
            result["adjudication"] = record
            for key in usage:
                usage[key] += int((record.get("usage") or {}).get(key) or 0)
            if record.get("status") != "valid":
                result.update(error=record.get("error", "invalid_adjudication"),
                              feedback="独立范围裁定未返回有效原文依据，不能确认本候选可交付。")
                return result
            judgment = record["verdict"]
            if not judgment["allowed"]:
                result.update(decision="deny", feedback=judgment["feedback"])
                return result
            permit = presentation_permit(question, candidate, workspace_context, binding,
                                         record["approved_codes"], record["evidence_digest"])
            result["presentation_approval"] = permit
            signals = scoped_signals(question, candidate, workspace_context, all_evidence, True, permit, binding)
    if signals:
        result.update(decision="deny", feedback="；".join(signal["message"] for signal in signals))
        return result
    if scope_only:
        delivered = candidate
    else:
        delivered = sanitize_scoped_text(candidate, question, workspace_context, reviewed=True,
            presentation_approval=permit, review_binding=binding, execution_evidence=all_evidence)
        delivered = trim_unrequested_list_tail(question, delivered)
    result.update(decision="allow", delivered_text=delivered)
    return result
