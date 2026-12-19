"""学生交互终端：只载入公开源码，通过专用队列连接隔离容器。"""
import base64
import io
import json
from pathlib import PurePosixPath
import re
import select
import shlex
import tarfile
import time
from uuid import uuid4

from celery import shared_task
from django.conf import settings
from redis import Redis
from redis.exceptions import RedisError
from rest_framework.response import Response
from rest_framework.views import APIView

from exam import controllers
from exam.models import Exam
from judge.languages import LANGUAGES, run_command
from judge.sandbox import _docker_client
from problem.models import Problem
from utils.jwt import login_required
from user.models import User

TTL = 1260
START_TIMEOUT = 30
CLOSED_TTL = 60
ACTIVE_SESSIONS = "terminal:active"

# ARGV[1] 为当前秒数，ARGV[2] 为配额。名额和考生锁一起分配。
RESERVE_SESSION = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
if redis.call('EXISTS', KEYS[2]) == 1 then return 1 end
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then return 2 end
local timeout = tonumber(ARGV[3])
redis.call('SET', KEYS[2], KEYS[3], 'EX', timeout)
redis.call('SET', KEYS[3], 'queued', 'EX', ARGV[4])
redis.call('SET', KEYS[4], '1', 'EX', 60)
redis.call('ZADD', KEYS[1], tonumber(ARGV[1]) + timeout, KEYS[3])
return 0
"""

CLAIM_SESSION = """
if redis.call('GET', KEYS[2]) ~= KEYS[3]
    or redis.call('GET', KEYS[3]) ~= 'queued'
    or redis.call('EXISTS', KEYS[4]) == 0 then return 0 end
redis.call('SET', KEYS[3], 'starting', 'EX', ARGV[1])
redis.call('EXPIRE', KEYS[2], ARGV[1])
redis.call('ZADD', KEYS[1], tonumber(ARGV[1]) + tonumber(ARGV[2]), KEYS[3])
redis.call('XADD', KEYS[5], '*', 'state', 'starting')
redis.call('EXPIRE', KEYS[5], ARGV[1])
return 1
"""

FINISH_SESSION = """
if ARGV[3] ~= '' and redis.call('GET', KEYS[3]) ~= ARGV[3] then return 0 end
redis.call('SET', KEYS[3], ARGV[2], 'EX', ARGV[1])
redis.call('DEL', KEYS[4], KEYS[6])
redis.call('ZREM', KEYS[1], KEYS[3])
if redis.call('GET', KEYS[2]) == KEYS[3] then redis.call('DEL', KEYS[2]) end
redis.call('XADD', KEYS[5], '*', 'state', ARGV[2])
redis.call('EXPIRE', KEYS[5], ARGV[1])
return 1
"""


def connection():
    return Redis.from_url(settings.TERMINAL_REDIS_URL, socket_connect_timeout=2, socket_timeout=12)


def session_key(request, exam_id, problem_id, session_id):
    return f"terminal:{request.user.id}:{exam_id}:{problem_id}:{session_id}"


def finish_session(store, key, lock, state="closed", expected=""):
    return store.eval(FINISH_SESSION, 6, ACTIVE_SESSIONS, lock, key, key + ":alive",
                      key + ":output", key + ":input", CLOSED_TTL, state, expected)


def publish(store, key, *, state=None, data=None):
    output = key + ":output"
    with store.pipeline() as pipe:
        if state is None:
            pipe.xadd(output, {"data": data})
        else:
            pipe.set(key, state, ex=TTL)
            pipe.xadd(output, {"state": state})
        pipe.expire(output, TTL)
        pipe.execute()


def archive_files(files):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        directories = {parent.as_posix() for name in files for parent in PurePosixPath(name).parents
                       if parent.as_posix() != "."}
        for name in sorted(directories, key=lambda value: (value.count("/"), value)):
            info = tarfile.TarInfo(name)
            info.type, info.mode = tarfile.DIRTYPE, 0o555 if name.split("/")[0] == "fixtures" else 0o777
            archive.addfile(info)
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o444 if name.startswith("fixtures/") else 0o666
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@shared_task(queue="terminal", ignore_result=True, acks_late=False)
def serve_terminal(key, lock, image, files, deadline):
    store = connection()
    if not store.eval(CLAIM_SESSION, 5, ACTIVE_SESSIONS, lock, key, key + ":alive",
                      key + ":output", TTL, time.time()):
        return
    client = container = stream = volume = None
    total = 0

    def submitted():
        from exam.models import ExamCompletion
        _, student_id, exam_id, *_ = key.split(":")
        return ExamCompletion.objects.filter(exam_id=exam_id, student_id=student_id).exists()

    try:
        if submitted() or time.time() >= deadline or not store.exists(key + ":alive"):
            return
        client = _docker_client(timeout=5)
        container_options = {}
        if settings.TERMINAL_CGROUP_PARENT:
            container_options["cgroup_parent"] = settings.TERMINAL_CGROUP_PARENT
        volume = client.volumes.create(driver="local", driver_opts={
            "type": "tmpfs", "device": "tmpfs", "o": "size=128m,mode=1777"})
        container = client.containers.create(
            image, entrypoint=["/bin/sleep"], command=["1200"],
            network_mode="none", user="65534:65534", working_dir="/workspace",
            mem_limit="768m", memswap_limit="768m", nano_cpus=1000000000, pids_limit=64,
            read_only=True, cap_drop=["ALL"], security_opt=["no-new-privileges"],
            volumes={volume.name: {"bind": "/workspace", "mode": "rw"}},
            tmpfs={"/tmp": "rw,exec,size=256m,mode=1777"},
            init=True,
            **container_options,
        )
        container.start()
        check = container.exec_run(["/bin/sh", "-c", "test -x /bin/bash && command -v tar && command -v sleep"])
        if check.exit_code != 0:
            publish(store, key, data="终端环境缺少 bash、tar 或 sleep，请联系教师检查镜像。".encode())
            return
        container.put_archive("/workspace", archive_files(files))
        execution = client.api.exec_create(container.id, ["/bin/bash", "--noprofile", "--norc", "-i"],
            stdin=True, tty=True, workdir="/workspace", environment={
                "TERM": "xterm-256color", "HOME": "/workspace", "PS1": r"student@workspace:\w$ "})
        stream = client.api.exec_start(execution["Id"], tty=True, socket=True)
        sock = stream._sock
        sock.settimeout(1)
        publish(store, key, state="running")
        next_alive_check = 0
        while time.time() < deadline:
            now = time.monotonic()
            if now >= next_alive_check:
                if submitted() or not store.exists(key + ":alive"):
                    break
                next_alive_check = now + 1
            events = store.lpop(key + ":input", 32) or []
            if events and submitted():
                break
            for raw in events:
                event = json.loads(raw)
                if "data" in event:
                    sock.sendall(event["data"].encode("utf-8"))
                if "cols" in event:
                    client.api.exec_resize(execution["Id"], height=event["rows"], width=event["cols"])
            if select.select([sock], [], [], 0.1)[0]:
                chunk = sock.recv(16384)
                if not chunk:
                    break
                total += len(chunk)
                if total > 2 * 1024 * 1024:
                    publish(store, key, data="\r\n输出已达 2 MB，会话已结束。\r\n".encode())
                    break
                publish(store, key, data=chunk)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("终端会话失败 %s", key)
        publish(store, key, data="\r\n终端连接失败，请重新启动或联系教师。\r\n".encode())
    finally:
        try:
            if stream is not None:
                stream.close()
            if container is not None:
                container.remove(force=True)
        finally:
            try:
                if volume is not None:
                    volume.remove(force=True)
            finally:
                try:
                    if client is not None:
                        client.close()
                finally:
                    finish_session(store, key, lock)


class TerminalView(APIView):
    @login_required
    def post(self, request, exam_id, problem_id, session_id=None):
        return self.handle_terminal(request, exam_id, problem_id, session_id)

    @login_required
    def get(self, request, exam_id, problem_id, session_id):
        return self.handle_terminal(request, exam_id, problem_id, session_id)

    @login_required
    def delete(self, request, exam_id, problem_id, session_id):
        try:
            store = connection()
            key = session_key(request, exam_id, problem_id, session_id)
            lock = f"terminal:active:{request.user.id}"
            store.delete(key + ":alive")
            finish_session(store, key, lock, expected="queued")
            for _ in range(50):
                if store.get(key) in (None, b"closed", b"expired"):
                    break
                time.sleep(0.1)
        except RedisError:
            return Response({"message": "终端服务暂时不可用"}, status=503)
        return Response(status=204)

    def handle_terminal(self, request, exam_id, problem_id, session_id):
        exam = Exam.objects.filter(pk=exam_id).first()
        if exam is None:
            return Response({"message": "考试不存在"}, status=404)
        if request.user.role != User.ROLE_STUDENT or not controllers.is_candidate(exam, request.user):
            return Response({"message": "仅本场考生可使用终端"}, status=403)
        if exam.status != Exam.STATUS_PUBLISHED or controllers._student_status(exam) != "ongoing" \
                or controllers.is_finished(exam, request.user):
            return Response({"message": "仅考试进行期间可使用终端"}, status=403)
        problem = Problem.objects.filter(pk=problem_id, problem_exams__exam=exam).first()
        if problem is None:
            return Response({"message": "本场考试没有这道题"}, status=404)
        try:
            store = connection()
            if session_id is None:
                return self.start(request, exam, problem, store)
            key = session_key(request, exam_id, problem_id, session_id)
            state = store.get(key)
            if state is None:
                return Response({"message": "终端已过期，请重新启动"}, status=404)
            if request.method == "GET":
                return self.read_output(request, store, key, state)
            if state in (b"closed", b"expired"):
                return Response({"message": "终端已关闭"}, status=409)
            event = request.data
            if not isinstance(event, dict):
                return Response({"message": "无效的终端输入"}, status=400)
            if "data" in event:
                if not isinstance(event["data"], str) or len(event["data"]) > 16384:
                    return Response({"message": "输入不能超过 16384 字符"}, status=400)
                event = {"data": event["data"]}
            elif all(type(event.get(n)) is int and 2 <= event[n] <= 500 for n in ("cols", "rows")):
                event = {"cols": event["cols"], "rows": event["rows"]}
            else:
                return Response({"message": "无效的终端尺寸"}, status=400)
            accepted = store.eval("""
                if redis.call('LLEN', KEYS[1]) >= 128 then return 0 end
                redis.call('RPUSH', KEYS[1], ARGV[1])
                redis.call('EXPIRE', KEYS[1], ARGV[2])
                return 1
                """, 1, key + ":input", json.dumps(event), TTL)
            if not accepted:
                return Response({"message": "终端输入过快，请稍后重试"}, status=429)
            return Response(status=204)
        except RedisError:
            return Response({"message": "终端服务暂时不可用"}, status=503)

    def read_output(self, request, store, key, state):
        cursor = request.query_params.get("cursor", "0-0")
        if not re.fullmatch(r"[0-9]{1,19}-[0-9]{1,19}", cursor):
            return Response({"message": "无效的输出位置"}, status=400)
        lock = f"terminal:active:{request.user.id}"
        if state == b"queued" and store.get(lock) != key.encode():
            finish_session(store, key, lock, state="expired", expected="queued")
            state = store.get(key)
        waiting = state not in (b"closed", b"expired")
        if waiting:
            store.expire(key + ":alive", 60)
        block = 8000 if waiting and request.query_params.get("wait") == "1" else None
        streams = store.xread({key + ":output": cursor}, count=128, block=block)
        entries = streams[0][1] if streams else []
        chunks = [fields[b"data"] for _, fields in entries if b"data" in fields]
        states = [fields[b"state"] for _, fields in entries if b"state" in fields]
        if entries:
            cursor = entries[-1][0].decode()
        if states:
            state = states[-1]
        elif len(entries) == 128 and state == b"closed":
            state = b"running"
        return Response({"status": state.decode(), "output": base64.b64encode(b"".join(chunks)).decode(),
                         "cursor": cursor})

    def start(self, request, exam, problem, store):
        from exam.project_workspace import WorkspaceConflict
        hint = ""
        bundle = getattr(problem, "project_bundle", None)
        if problem.type == Problem.TYPE_ENGINEERING and bundle is not None:
            from exam.project_workspace import bundle_files
            from problem.project_package import fixture_files
            try:
                edits = bundle_files(exam, problem, request.user, request.data)
            except WorkspaceConflict as exc:
                return Response({"message": str(exc)}, status=409)
            except ValueError as exc:
                return Response({"message": str(exc)}, status=400)
            if bundle.preparation_status != "ready":
                return Response({"message": "题目执行环境尚未准备好"}, status=409)
            if bundle.environment and bundle.environment.get("dockerfile"):
                return Response({"message": "本题暂未配置公开终端环境"}, status=409)
            files = {name: text.encode() for name, text in {**bundle.public_files, **edits}.items()}
            files.update(fixture_files(bundle))
            image = bundle.prepared_image or settings.PROJECT_JUDGE_RUNTIMES.get(bundle.runtime)
        else:
            config = LANGUAGES.get(problem.language)
            code = request.data.get("code")
            if problem.type != Problem.TYPE_ALGORITHM or config is None:
                return Response({"message": "本题不支持终端"}, status=400)
            if not isinstance(code, str) or not code.strip() or len(code) > 200000:
                return Response({"message": "请提供代码（上限 200000 字符）"}, status=400)
            files = {config.source: code.encode("utf-8")}
            hint = ((shlex.join(config.compile) + " && ") if config.compile else "") + shlex.join(run_command(config, 256))
            image = settings.JUDGE_IMAGE
        if not image:
            return Response({"message": "题目执行环境尚未准备好"}, status=409)
        session_id = uuid4()
        key = session_key(request, exam.id, problem.id, session_id)
        lock = f"terminal:active:{request.user.id}"
        now = time.time()
        admitted = store.eval(RESERVE_SESSION, 4, ACTIVE_SESSIONS, lock, key, key + ":alive",
                              now, settings.TERMINAL_MAX_SESSIONS, START_TIMEOUT, TTL)
        if admitted == 1:
            return Response({"message": "已有终端正在使用，请先关闭其他终端"}, status=409)
        if admitted == 2:
            return Response({"message": "终端名额已满，请稍后重试。保存和交卷仍可使用。"}, status=429)
        try:
            deadline = min(now + 1200, exam.end_time.timestamp())
            serve_terminal.apply_async(args=(key, lock, image, files, deadline), expires=START_TIMEOUT, retry=False)
        except Exception:
            store.delete(key + ":alive")
            if finish_session(store, key, lock, expected="queued"):
                store.delete(key, key + ":output")
            import logging
            logging.getLogger(__name__).exception("终端任务入队失败")
            return Response({"message": "终端服务暂时不可用"}, status=503)
        return Response({"sessionId": str(session_id), "command": hint}, status=202)
