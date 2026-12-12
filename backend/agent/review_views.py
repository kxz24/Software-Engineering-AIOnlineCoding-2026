"""考官回放接口：只允许本考试创建者及管理员访问完整模型载荷。"""
from django.db.models import Q
from rest_framework.response import Response
from rest_framework.views import APIView

from utils.jwt import login_required
from .models import AgentAssessment, AgentInvocation, AgentReplaySummary, AgentSession
from .replay import replay_for_session, session_records
from .replay_summary import MODELS, PROMPT_VERSION, ReplaySummaryError, generate_replay_summary
from .assessment import PROMPT_VERSION as ASSESSMENT_VERSION, generate_assessment, session_assessment_input


def examiner_session(session_id, user):
    if user.role not in ("teacher", "admin"):
        return None
    queryset = AgentSession.objects.select_related("exam", "student", "problem").filter(pk=session_id)
    if user.role != "admin":
        queryset = queryset.filter(exam__created_by=user)
    return queryset.first()


class ReplayView(APIView):
    @login_required
    def get(self, request, session_id):
        session = examiner_session(session_id, request.user)
        if session is None:
            return Response({"message": "没有该会话的考官访问权限"}, status=403)
        return Response(replay_for_session(session))


class AssessmentView(APIView):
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

    @login_required
    def post(self, request, session_id):
        session = examiner_session(session_id, request.user)
        if session is None:
            return Response({"message": "没有该会话的考官访问权限"}, status=403)
        model = request.data.get("model", MODELS[0])
        if model not in MODELS:
            return Response({"message": "未配置的考官模型"}, status=400)
        source = session_assessment_input(session)
        try:
            content, attempts = generate_assessment(source, model)
        except ReplaySummaryError as exc:
            AgentAssessment.objects.create(session=session, input_hash=source["inputHash"],
                prompt_version=ASSESSMENT_VERSION, model=model, attempts=exc.attempts)
            return Response({"message": str(exc)}, status=502)
        AgentAssessment.objects.create(session=session, input_hash=source["inputHash"],
            prompt_version=ASSESSMENT_VERSION, model=model, content=content, attempts=attempts)
        if source["inputHash"] != session_assessment_input(session)["inputHash"]:
            return Response({"message": "会话已更新，请基于最新记录重新生成评价"}, status=409)
        return Response({"assessment": content, "inputHash": source["inputHash"], "models": MODELS})


class ReplayCallView(APIView):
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


class ReplaySummaryView(APIView):
    @login_required
    def post(self, request, session_id):
        session = examiner_session(session_id, request.user)
        if session is None:
            return Response({"message": "没有该会话的考官访问权限"}, status=403)
        model = request.data.get("model", MODELS[0])
        if model not in MODELS:
            return Response({"message": "未配置的考官模型"}, status=400)
        replay = replay_for_session(session)
        _, records, _ = session_records(session)
        try:
            content, attempts = generate_replay_summary(replay, records, model)
        except ReplaySummaryError as exc:
            AgentReplaySummary.objects.create(session=session, input_hash=replay["inputHash"],
                model=model, prompt_version=PROMPT_VERSION, content={}, attempts=exc.attempts)
            return Response({"message": str(exc)}, status=502)
        # 新增对话时不能把旧输入的生成结果当作最新概述。
        if replay_for_session(session)["inputHash"] != replay["inputHash"]:
            return Response({"message": "会话已更新，请重新生成概述"}, status=409)
        AgentReplaySummary.objects.create(session=session, input_hash=content["inputHash"],
            model=model, prompt_version=PROMPT_VERSION, content=content, attempts=attempts)
        return Response(replay_for_session(session))
