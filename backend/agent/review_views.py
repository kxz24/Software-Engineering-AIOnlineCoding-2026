"""考官回放接口：仅允许创建考试的教师查看结算和完整模型载荷。"""
from django.db.models import Count, Q
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.response import Response
from rest_framework.views import APIView

from exam.models import Exam
from user.models import User
from utils.jwt import login_required
from .assessment import PROMPT_VERSION as ASSESSMENT_VERSION, session_assessment_input
from .models import AgentSession, AgentTurnRequest
from .replay import replay_for_session
from .replay_summary import MODELS
from .review_jobs import enqueue, expire_jobs


def teacher_exams(user):
    if user.role != User.ROLE_TEACHER:
        return Exam.objects.none()
    return Exam.objects.filter(created_by=user)


def examiner_session(session_id, user):
    return (AgentSession.objects.select_related("exam", "student", "problem")
            .filter(pk=session_id, exam__in=teacher_exams(user)).first())


@method_decorator(never_cache, name="dispatch")
class ReviewView(APIView):
    """切换账号后浏览器与代理不能复用结算数据。"""


class ReviewIndexView(ReviewView):
    @login_required
    def get(self, request, exam_id):
        exam = teacher_exams(request.user).filter(pk=exam_id).first()
        if exam is None:
            return Response({"message": "没有该考试的结算权限"}, status=403)
        # 系统直接拒绝的请求没有聊天消息。单独聚合，避免与消息表联查放大计数。
        denied = dict(AgentTurnRequest.objects.filter(
            session__exam=exam, user_message__isnull=True, request__content__isnull=False
        ).exclude(status=0).values_list("session_id").annotate(total=Count("pk")))
        sessions = (exam.agent_sessions.select_related("student", "problem")
                    .annotate(rounds=Count("messages", filter=Q(messages__role="user")))
                    .order_by("student__username", "problem_id"))
        rows = []
        for session in sessions:
            rounds = session.rounds + denied.get(session.pk, 0)
            if rounds:
                rows.append({"sessionId": session.pk, "student": session.student.username,
                             "nickname": session.student.nickname, "problem": session.problem.title,
                             "level": session.get_level_display(), "rounds": rounds})
        return Response({"title": exam.title, "sessions": rows})


class ReplayView(ReviewView):
    @login_required
    def get(self, request, session_id):
        session = examiner_session(session_id, request.user)
        if session is None:
            return Response({"message": "没有该会话的考官访问权限"}, status=403)
        return Response(replay_for_session(session))


class GenerationView(ReviewView):
    @login_required
    def post(self, request, session_id):
        session = examiner_session(session_id, request.user)
        if session is None:
            return Response({"message": "没有该会话的考官访问权限"}, status=403)
        model = request.data.get("model", MODELS[0])
        if model not in MODELS:
            return Response({"message": "未配置的考官模型"}, status=400)
        job = enqueue(session, self.kind, model)
        if job.status == "failed":
            return Response({"message": job.error}, status=503)
        if job.kind != self.kind or job.model != model:
            return Response({"message": "该会话有其他生成任务，请稍后重试。"}, status=409)
        return Response({"jobId": job.pk}, status=202)


class ReviewJobView(ReviewView):
    @login_required
    def get(self, request, session_id, job_id):
        session = examiner_session(session_id, request.user)
        if session is None:
            return Response({"message": "没有该会话的考官访问权限"}, status=403)
        expire_jobs(session)
        job = session.review_jobs.filter(pk=job_id, teacher=request.user).first()
        if job is None:
            return Response({"message": "任务不存在"}, status=404)
        return Response({"status": job.status, "error": job.error})


class AssessmentView(GenerationView):
    kind = "assessment"

    @login_required
    def get(self, request, session_id):
        session = examiner_session(session_id, request.user)
        if session is None:
            return Response({"message": "没有该会话的考官访问权限"}, status=403)
        model = request.query_params.get("model", MODELS[0])
        if model not in MODELS:
            return Response({"message": "未配置的考官模型"}, status=400)
        source = session_assessment_input(session)
        item = session.assessments.filter(model=model, input_hash=source["inputHash"],
            prompt_version=ASSESSMENT_VERSION).exclude(content={}).order_by("-id").first()
        return Response({"assessment": item.content if item else None,
            "inputHash": source["inputHash"], "models": MODELS})


class ReplayCallView(ReviewView):
    @login_required
    def get(self, request, session_id, call_id):
        session = examiner_session(session_id, request.user)
        if session is None:
            return Response({"message": "没有该会话的考官访问权限"}, status=403)
        if call_id.startswith("request-") and call_id[8:].isdigit():
            event = session.turn_requests.filter(pk=int(call_id[8:]), user_message__isnull=True).first()
            if event is not None:
                return Response({"id": call_id, "kind": "system", "request": event.request,
                    "response": {"httpStatus": event.status, "body": event.response}, "issues": []})
        if call_id.startswith("message-") and call_id[8:].isdigit():
            message = session.messages.filter(pk=int(call_id[8:])).first()
            if message is not None and message.role != "user":
                return Response({"id": call_id, "kind": "legacy_message", "request": {},
                    "response": {"content": message.content, "toolCalls": message.tool_calls,
                                 "role": message.role},
                    "issues": [{"code": "original_model_request_unavailable"}]})
        item = session.invocations.filter(pk=int(call_id)).first() if call_id.isdigit() else None
        if item is None:
            return Response({"message": "调用记录不存在"}, status=404)
        response = item.response
        choices = response.get("choices") or []
        calls = ((choices[0].get("message") or {}).get("tool_calls") or []) if choices else []
        calls += [event for event in response.get("events", []) if event.get("type") == "tool_call"]
        ids = [call["id"] for call in calls if call.get("id")]
        receipts = session.invocations.filter(user_message_id=item.user_message_id, kind="tool").filter(
            Q(request__tool_call_id__in=ids) | Q(request__action__tool_call_id__in=ids)) if ids else []
        return Response({"id": str(item.pk), "kind": item.kind, "model": item.model,
            "request": item.request, "response": item.response, "error": item.error,
            "issues": item.issues, "source": item.source, "payloadHash": item.payload_hash,
            "created": item.created.isoformat(), "finished": item.finished.isoformat() if item.finished else None,
            "toolResults": [{"id": str(row.pk), "request": row.request,
                             "response": row.response, "error": row.error} for row in receipts]})


class ReplaySummaryView(GenerationView):
    kind = "summary"
