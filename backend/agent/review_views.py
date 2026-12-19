"""考官回放接口：仅允许创建考试的教师查看结算和执行证据。"""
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
from .review_evidence import call_evidence, public_replay, tool_ids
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
        data = public_replay(replay_for_session(session))
        # 普通问答只展示实际发送给考生的回复，不从模型调用中还原候选答案。
        turns = {turn["id"]: turn for turn in data["turns"]}
        current = None
        messages = session.messages.filter(role__in=("user", "assistant")).order_by("seq")
        for message in messages.only("id", "role", "content", "tool_calls"):
            if message.role == "user":
                current = turns.get(str(message.pk))
            elif current and "jobResult" not in current and not message.tool_calls and message.content:
                current["deliveredReply"] = message.content
        return Response(data)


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
        from exam.controllers import _answer_progress
        exam = session.exam
        pid = session.problem_id
        cap = exam.exam_problems.filter(problem_id=pid).values_list("score", flat=True).first()
        progress = _answer_progress(exam.submissions.filter(student=session.student, problem_id=pid),
                                    [exam], {exam.pk: [(pid, cap or 0)]})
        return Response({"assessment": item.content if item else None,
            "countedScore": progress[exam.pk, pid]["score"],
            "codeScore": source.get("codeScore", {"status": "unsubmitted"}),
            "inputHash": source["inputHash"], "models": MODELS})


class ReplayCallView(ReviewView):
    @login_required
    def get(self, request, session_id, call_id):
        session = examiner_session(session_id, request.user)
        if session is None:
            return Response({"message": "没有该会话的考官访问权限"}, status=403)
        if call_id.startswith("request-") and call_id[8:].isdigit():
            event = session.turn_requests.filter(pk=int(call_id[8:]), user_message__isnull=True).only("status").first()
            if event is not None:
                return Response(call_evidence({"id": call_id, "kind": "system",
                                               "response": {"httpStatus": event.status}}))
        if call_id.startswith("message-") and call_id[8:].isdigit():
            message = session.messages.filter(pk=int(call_id[8:]), role__in=("assistant", "tool")).first()
            if message is not None:
                return Response(call_evidence({"id": call_id, "kind": "legacy_message",
                                               "response": {"content": message.content, "role": message.role}}))
        item = session.invocations.defer("request").filter(pk=int(call_id)).first() if call_id.isdigit() else None
        if item is None:
            return Response({"message": "调用记录不存在"}, status=404)
        raw = {"id": item.pk, "kind": item.kind, "response": item.response, "error": item.error}
        if item.kind == "tool":
            raw["request"] = item.request
        elif item.kind in ("answer", "harness"):
            ids = tool_ids(item.response)
            if ids:
                raw["toolResults"] = session.invocations.filter(
                    user_message_id=item.user_message_id, kind="tool"
                ).filter(Q(request__tool_call_id__in=ids) | Q(request__action__tool_call_id__in=ids)
                         ).values("kind", "request", "response", "error")
        return Response(call_evidence(raw))


class ReplaySummaryView(GenerationView):
    kind = "summary"
