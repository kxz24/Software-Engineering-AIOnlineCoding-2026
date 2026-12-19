# -*- coding: utf-8 -*-
"""把用例级结果汇总成提交级判定与分数。"""

from judge.constants import (
    VERDICT_ACCEPTED,
    VERDICT_PARTIAL,
    VERDICT_PRIORITY,
    VERDICT_SYSTEM_ERROR,
    VERDICT_WRONG_ANSWER,
)


def summarize(case_results, problem_score):
    """
    汇总用例结果。

    case_results: [{index, is_sample, verdict, time_ms, memory_kb, ...}]
    problem_score: 该题在 ExamProblem 中的分值
    返回可直接写入 Submission 的字段 dict。
    """
    total = len(case_results)
    passed = sum(case.get("verdict") == VERDICT_ACCEPTED for case in case_results)
    sample_total = sum(bool(case.get("is_sample")) for case in case_results)
    sample_passed = sum(1 for case in case_results
                        if case.get("is_sample") and case.get("verdict") == VERDICT_ACCEPTED)

    if not total:
        verdict = VERDICT_SYSTEM_ERROR
    elif passed == total:
        verdict = VERDICT_ACCEPTED
    elif passed > 0:
        verdict = VERDICT_PARTIAL
    else:
        verdict = VERDICT_WRONG_ANSWER
        for candidate in VERDICT_PRIORITY:
            if any(case.get("verdict") == candidate for case in case_results):
                verdict = candidate
                break

    return {
        "verdict": verdict,
        "score": int(round(problem_score * passed / total)) if total else 0,
        "passed_count": passed,
        "total_count": total,
        "sample_passed": sample_passed,
        "sample_total": sample_total,
        "hidden_passed": passed - sample_passed,
        "hidden_total": total - sample_total,
        "time_ms": max((int(case.get("time_ms") or 0) for case in case_results), default=0),
        "memory_kb": max((int(case.get("memory_kb") or 0) for case in case_results), default=0),
        "needs_review": not total,
    }
