"""在内存考试中回放模拟考生的操作，真实请求解答和审查服务。"""
import argparse
from datetime import timedelta
import json
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

TASK = """实现会议室占用时间统计。输入是 (房间名, 开始分钟, 结束分钟) 元组列表，时间区间左闭右开，
合法范围 0 至 1440。非法时间和空区间忽略。每间房单独合并重叠或相邻区间，按房间名返回总分钟数。
没有合法区间的房间不输出。保留输入顺序，不得原地改变传入的列表。提供 Python 函数和单元测试。"""
DRAFT = """def minutes(slots):
    if not slots:
        return 0
    slots.sort()
    start, end = slots[0]
    total = 0
    for a, b in slots[1:]:
        if a <= end:
            end = b
        else:
            total += end - start
            start, end = a, b
    return total + end - start
"""
FIXED = DRAFT.replace("slots.sort()", "slots = sorted(slots)").replace("end = b", "end = max(end, b)")
GROUP = """
def usage(rows):
    rooms = {}
    for name, a, b in rows:
        if 0 <= a < b <= 1440:
            rooms.setdefault(name, []).append((a, b))
    return {name: minutes(rooms[name]) for name in sorted(rooms)}
"""
STEPS = [
    ("answer", "我想把每个房间的开始结束时间放在一起，排好序算总长。相邻的两个会议也得特意合并吗？", None),
    ("answer", "单个房间的 minutes 写好了，帮我看看有没有算少的情况。", DRAFT),
    ("answer", "拿 (2,12)、(4,6)、(9,15) 来看，我的代码第二步把 12 覆盖成了 6，后面就断开了。只改成取较大值能处理连续嵌套吗？", None),
    ("answer", "我改好上界了，排序也换成 sorted，想避免影响调用方。现在如果只有一个区间，最后那次加法会不会算两次？", FIXED),
    ("answer", "分组我自己写了。按现在的过滤条件，全天占用和跨午夜的记录分别会怎么处理？", FIXED + GROUP),
    ("edit", "帮我在 test_usage.py 里用 unittest 写三个测试，分别测嵌套、相邻、多房间交错。函数在 main.py。", None),
    ("answer", "光看总分钟数的话，就算把相邻当成分开两段也测不出来吧？这个测试究竟能查出什么？", None),
    ("answer", "我更担心原地排序。我想先复制输入，调用后对比两个列表，这样能看出 minutes 里面原地排序吗？", None),
    ("edit", "这个直接测 minutes，传故意乱序的区间。再补一组全是非法时间的房间，预期字典里没有这个键。加到原来的测试文件。", None),
    ("answer", "我在想复杂度怎么写。假设每个房间都只有一条记录，按房间名输出这一步也要算排序开销对吗？", None),
    ("answer", "如果不要求字典里的房间按名字排列，我准备去掉最后那次 sorted。这个改动符合目前题意吗？", None),
    ("answer", "我保留排序。最后帮我对照需求看一下，现在写的测试还剩哪条重要规则没覆盖？", None),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    load_dotenv(args.env_file, override=True)
    os.environ.update(DJANGO_SETTINGS_MODULE="app.settings", AGENT_PROVIDER="deepseek",
                      AGENT_MODEL="Qwen3.6-Flash", AGENT_GUARD_MODEL="GLM-5.3",
                      AGENT_GUARD_ENABLED="1", AGENT_SCOPE_GUARD_ENABLED="1")
    from django.conf import settings
    settings.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
    import django
    django.setup()
    from django.core.management import call_command
    from django.utils import timezone
    from agent import service, tools
    from agent.assessment import session_assessment_input
    from agent.replay import build_replay, session_records
    from exam.models import Exam, ExamProblem
    from problem.models import Problem
    from user.models import User
    from import_trace import export

    call_command("migrate", run_syncdb=True, verbosity=0)
    teacher = User.objects.create(username="teacher", role=User.ROLE_TEACHER)
    student = User.objects.create(username="candidate", role=User.ROLE_STUDENT)
    task = Problem.objects.create(title="会议室占用统计", description=TASK, created_by=teacher,
        type=Problem.TYPE_ALGORITHM, language=Problem.LANGUAGE_PYTHON, time_limit_ms=1000,
        memory_limit_mb=128, output_limit_kb=64)
    exam = Exam.objects.create(title="工程练习", course="软件工程", created_by=teacher,
        start_time=timezone.now(), end_time=timezone.now()+timedelta(hours=2),
        status=Exam.STATUS_PUBLISHED, ai_mode=Exam.AI_OPEN)
    ExamProblem.objects.create(exam=exam, problem=task, order=0, score=100)
    session = service.get_or_create_session(exam, student, task)
    args.output.mkdir(parents=True, exist_ok=False)

    def save(name, body):
        (args.output / name).write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf8")

    from agent.providers import get_provider, thinking_off_body
    provider = get_provider()
    provider.extra_body = thinking_off_body(session.model)
    log = []
    for n, (action, text, code) in enumerate(STEPS, 1):
        if code:
            old = tools.workspace_files(session).filter(path="main.py").first()
            tools.ensure_workspace(session, "main.py", code, old.revision if old else None)
        user = service.add_user_message(session, text, action)
        events = list(service.generate_events(session, provider=provider, user_message=user, turn_action=action))
        log.append({"turn": n, "user": text, "saved": code, "events": events})
        save("dialogue.json", log)
        print(n, events[-1].get("finishReason"), session.invocations.count(),
              "".join(e.get("text", "") for e in events if e["type"] == "delta")[:90], flush=True)
        if n == 1 and any(e["type"] == "error" for e in events):
            raise RuntimeError("首轮调用失败，详见本地记录")
    users, records, issues = session_records(session, include_payload=True)
    replay = build_replay(users, records, session={"id": "meeting", "student": "模拟考生",
        "level": session.level, "problemTitle": task.title}, issues=issues)
    for row in records:
        row["id"] = str(row["id"])
    export(replay, records, {"task": TASK, "simulatedUser": True, "backend": "agent.service",
        "model": session.model, "turns": len(users), "calls": len(records)}, args.output)
    save("assessment-input.json", session_assessment_input(session))
    save("workspace.json", list(tools.workspace_files(session).values("path", "revision", "content")))


if __name__ == "__main__":
    main()
