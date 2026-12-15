"""按用户轮次记录完整模型输入、流式输出及执行回执，不记录传输鉴权。"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from copy import deepcopy

from django.conf import settings
from django.utils import timezone

_turn = ContextVar("agent_recording_turn", default=None)
_active_call = ContextVar("agent_recording_call", default=None)


def capture_request(function):
    @wraps(function)
    def post(view, request, session_id, *args, **kwargs):
        from .models import AgentSession, AgentTurnRequest
        session = AgentSession.objects.filter(pk=session_id, student=request.user).first()
        if session is None or not isinstance(request.data, dict):
            return function(view, request, session_id, *args, **kwargs)
        event = AgentTurnRequest.objects.create(session=session, request=safe_payload(dict(request.data)))
        try:
            response = function(view, request, session_id, *args, **kwargs)
            event.status = response.status_code
            event.response = safe_payload(getattr(response, "data", None) or {"transport": "SSE"})
            event.user_message_id = getattr(request, "_agent_user_message_id", None)
            return response
        except BaseException as exc:
            event.status = 500
            event.response = {"error": safe_payload(type(exc).__name__ + ": " + str(exc))}
            raise
        finally:
            event.finished = timezone.now()
            event.save(update_fields=["status", "response", "user_message", "finished"])
    return post


def safe_payload(value):
    if isinstance(value, dict):
        return {key: ("[REDACTED]" if key.lower() in {
            "api_key", "authorization", "access_token", "refresh_token", "jwt_secret"}
            else safe_payload(item)) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [safe_payload(item) for item in value]
    if isinstance(value, str):
        for name in ("DEEPSEEK_API_KEY", "AGENT_GUARD_API_KEY", "JWT_SECRET", "SECRET_KEY"):
            secret = getattr(settings, name, "")
            if secret and len(secret) >= 12:
                value = value.replace(secret, "[REDACTED]")
    return value


@contextmanager
def recording_turn(session, user_message, job=None):
    token = _turn.set((session, user_message, job))
    try:
        yield
    finally:
        _turn.reset(token)


def capture_chat(function):
    @wraps(function)
    def generate(session, *args, **kwargs):
        user = kwargs.get("user_message") or session.messages.filter(role="user").last()
        if user is None:
            yield from function(session, *args, **kwargs)
            return
        with recording_turn(session, user):
            yield from function(session, *args, **kwargs)
    return generate


def capture_job(function):
    @wraps(function)
    def execute(job, *args, **kwargs):
        with recording_turn(job.session, job.user_message, job):
            return function(job, *args, **kwargs)
    return execute


@contextmanager
def invocation(kind, request, model=""):
    context = _turn.get()
    if context is None:
        yield None
        return
    from .models import AgentInvocation
    session, user, job = context
    record = AgentInvocation.objects.create(session=session, user_message=user, job=job,
        kind=kind, model=model, request=safe_payload(request))
    token = _active_call.set(record)
    try:
        yield record
    except BaseException as exc:
        record.error = ("" if type(exc).__name__ == "Submitted" else
                        safe_payload(type(exc).__name__ + ": " + str(exc)))
        record.response["exception"] = {"type": type(exc).__name__, "message": str(exc),
                                        "extra": getattr(exc, "extra", None)}
        raise
    finally:
        _active_call.reset(token)
        from .replay import compact_call, digest
        record.response = safe_payload(record.response)
        record.preview = compact_call({"id": record.pk, "kind": record.kind,
            "request": record.request, "response": record.response, "error": record.error})
        record.payload_hash = digest({"request": record.request, "response": record.response,
                                      "error": record.error, "issues": record.issues})
        record.finished = timezone.now()
        record.save(update_fields=["response", "error", "preview", "payload_hash", "issues", "finished"])


def record_chunk(chunk):
    record = _active_call.get()
    if record is not None:
        record.response.setdefault("rawChunks", []).append(chunk)
        if isinstance(chunk, dict) and chunk.get("recordingIssue"):
            record.issues.append({"code": chunk["recordingIssue"]})


def capture_workspace_tool(function):
    @wraps(function)
    def execute(name, arguments, context, session, call_id="", **kwargs):
        with invocation("tool", {"name": name, "arguments": arguments, "tool_call_id": call_id}) as record:
            ok, result = function(name, arguments, context, session, call_id=call_id, **kwargs)
            if record is not None:
                record.response = {"ok": ok, "output": result}
            return ok, result
    return execute


def capture_provider(function):
    @wraps(function)
    def stream(provider, messages, tools, *args, **kwargs):
        with invocation(getattr(provider, "recording_kind", "answer"),
                        {"messages": messages, "tools": tools, "options": {
                            "args": list(args), **kwargs},
                         "extraBody": getattr(provider, "extra_body", {}),
                         "stream": True, "streamOptions": {"include_usage": True}},
                        getattr(provider, "model", "")) as record:
            if record is not None:
                record.response = {"events": []}
            for event in function(provider, messages, tools, *args, **kwargs):
                if record is not None:
                    record.response["events"].append(deepcopy(event))
                yield event
    return stream


def capture_query(function):
    @wraps(function)
    def query(messages, **kwargs):
        config = getattr(getattr(function, "__self__", None), "config", None)
        model = getattr(config, "model_name", "")
        configuration = config.model_dump(mode="json") if hasattr(config, "model_dump") else {}
        with invocation("harness", {"messages": messages, "options": kwargs, "configuration": configuration}, model) as record:
            result = function(messages, **kwargs)
            if record is not None:
                record.response = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
                if not hasattr(result, "model_dump"):
                    record.issues.append({"code": "normalized_model_response"})
            return result
    return query


def capture_execution(function):
    @wraps(function)
    def execute(action, *args, **kwargs):
        with invocation("tool", {"action": action}) as record:
            result = function(action, *args, **kwargs)
            if record is not None:
                record.response = result
            return result
    return execute
