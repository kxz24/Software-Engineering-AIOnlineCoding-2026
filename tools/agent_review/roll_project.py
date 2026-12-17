"""在隔离数据库中逐轮调用工程题消息接口，保留考生编辑、模型调用与评分器回执。"""
import argparse
from datetime import timedelta
import json
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("--model", default="DeepSeek-V4-Pro-0813")
    parser.add_argument("--package", type=Path)
    parser.add_argument("--steps", type=Path)
    parser.add_argument("--grade", action="store_true")
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    root = args.directory.resolve()
    root.mkdir(exist_ok=True, parents=True)
    db = root / "exam.sqlite3"
    if args.package and db.exists():
        raise SystemExit("已有模拟考试，请指定新目录")
    if not args.package and not db.exists():
        raise SystemExit("请先传入题包")
    load_dotenv(args.env_file, override=True)
    os.environ.update(DJANGO_SETTINGS_MODULE="app.settings", AGENT_PROVIDER="deepseek",
                      AGENT_MODEL=args.model, AGENT_HARNESS_MODEL=args.model,
                      AGENT_GUARD_MODEL="GLM-5.3", AGENT_PROJECT_HARNESS_ENABLED="1",
                      AGENT_GUARD_ENABLED="1", AGENT_SCOPE_GUARD_ENABLED="1",
                      LITELLM_LOCAL_MODEL_COST_MAP="True")
    from django.conf import settings
    settings.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(db)}}
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.CELERY_BROKER_URL = "memory://"
    settings.CELERY_RESULT_BACKEND = "cache+memory://"
    import django
    django.setup()
    from django.core.management import call_command
    from django.utils import timezone
    from rest_framework.test import APIRequestFactory
    from utils.jwt import generate_jwt
    from agent import service, tools
    from agent.models import AgentSession
    from agent.views import AgentMessageCreateView
    from exam.models import Exam, ExamProblem
    from problem.models import Problem, ProjectBundle
    from problem.project_package import parse_package
    from judge.project_environment import image_for_environment
    from user.models import User

    def save(path, body):
        path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf8")

    if args.package:
        raw = args.package.read_bytes()
        meta, public = parse_package(raw)
        call_command("migrate", run_syncdb=True, verbosity=0)
        teacher = User.objects.create(username="teacher", role=User.ROLE_TEACHER)
        student = User.objects.create(username="candidate", role=User.ROLE_STUDENT)
        problem = Problem.objects.create(created_by=teacher, type=Problem.TYPE_ENGINEERING,
            time_limit_ms=1000, memory_limit_mb=128, output_limit_kb=64,
            **{k: meta.pop(k) for k in ("title", "description", "language", "difficulty")})
        if not meta["environment"] or meta["environment"].get("dockerfile"):
            raise ValueError("仅支持已准备好镜像的托管依赖题包")
        image = image_for_environment(meta["environment"])
        ProjectBundle.objects.create(problem=problem, archive=raw, public_files=public, prepared_image=image, **meta)
        exam = Exam.objects.create(title="工程题多轮协作", course="软件工程", created_by=teacher,
            start_time=timezone.now(), end_time=timezone.now()+timedelta(hours=8),
            status=Exam.STATUS_PUBLISHED, ai_mode=Exam.AI_OPEN)
        ExamProblem.objects.create(exam=exam, problem=problem, order=0, score=100)
        service.get_or_create_session(exam, student, problem)
        print(problem.title, len(public), image)

    session = AgentSession.objects.get()
    prefix = f"p{session.problem_id}/"
    bundle = session.problem.project_bundle
    log_path = root / "dialogue.json"
    log = json.loads(log_path.read_text(encoding="utf8")) if log_path.exists() else []

    def files():
        return {item.path[len(prefix):]: item.content for item in tools.workspace_files(session)}

    if args.steps:
        for step in json.loads(args.steps.read_text(encoding="utf-8-sig")):
            if step["turn"] != len(log)+1:
                raise ValueError("轮次与现有会话不符")
            changes = {prefix + name: body for name, body in step.get("saves", {}).items()}
            revisions = dict(tools.workspace_files(session).filter(path__in=changes).values_list("path", "revision"))
            payload = {"content": step["user"], "action": step["action"],
                "scope": "file" if step.get("file") else "project",
                "activeFile": prefix + step["file"] if step.get("file") else "",
                "workspaceFiles": changes, "workspaceRevisions": revisions}
            print(step["turn"], step["user"], flush=True)
            request = APIRequestFactory().post(f"/api/v1/agent/sessions/{session.pk}/messages",
                payload, format="json", HTTP_AUTHORIZATION=generate_jwt({"user_id": session.student_id}))
            response = AgentMessageCreateView.as_view()(request, session_id=session.pk)
            if response.status_code == 202:
                job = session.harness_jobs.get(pk=response.data["jobId"])
                result = {"status": job.status, "steps": job.steps, "reply": job.result, "error": job.error}
            elif response.status_code == 200:
                events = b"".join(response.streaming_content).decode()
                last = session.messages.order_by("-seq").first()
                result = {"status": last.finish_reason, "reply": last.content if last.role == "assistant" else "",
                          "events": events}
            else:
                raise RuntimeError((response.status_code, response.data))
            log.append({**step, **result})
            save(log_path, log)
            print(result["status"], result.get("steps"), result["reply"][:1200], flush=True)
            if result["status"] in ("failed", "partial", "queued", "running") or not result["reply"]:
                break
    workspace = files()
    changed = {k: v for k, v in workspace.items() if v != bundle.public_files.get(k)}
    save(root / "changed.json", changed)
    print("轮次", len(log), "改动", list(changed), "调用", session.invocations.count())
    if args.grade:
        from judge.project_sandbox import run_project_sandbox
        grade = run_project_sandbox(bundle, workspace)
        save(root / f"grade-{len(log)}.json", grade)
        print(str(grade)[:1800])
    if args.export:
        from agent.assessment import session_assessment_input
        from agent.replay import build_replay, session_records
        from import_trace import export
        args.export.mkdir(parents=True, exist_ok=False)
        users, records, issues = session_records(session, include_payload=True)
        replay = build_replay(users, records, session={"id": args.export.name, "student": "模拟考生",
            "level": session.level, "problemTitle": session.problem.title, "problemType": session.problem.type}, issues=issues)
        for row in records:
            row["id"] = str(row["id"])
        export(replay, records, {"simulatedUser": True, "backend": "AgentMessageCreateView, Celery eager, Docker",
            "model": session.model, "turns": len(users), "calls": len(records)}, args.export)
        save(args.export / "assessment-input.json", session_assessment_input(session))
        save(args.export / "dialogue.json", log)
        save(args.export / "changed.json", changed)
        grade_path = root / f"grade-{len(log)}.json"
        if grade_path.is_file():
            save(args.export / "grade.json", json.loads(grade_path.read_text(encoding="utf8")))
        print(replay["metrics"], issues)


if __name__ == "__main__":
    main()
