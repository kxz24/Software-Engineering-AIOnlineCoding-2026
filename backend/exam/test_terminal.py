import base64
import io
import socket
import tarfile
import threading
import time
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import override_settings
from django.utils import timezone

from exam.models import Exam, Submission
from exam.tests import ExamBaseTestCase
from exam.terminal import CLAIM_SESSION, FINISH_SESSION, RESERVE_SESSION, serve_terminal
from problem.models import ProjectBundle


class MemoryStore:
    def __init__(self):
        self.data = {}

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.data:
            return False
        self.data[key] = value.encode() if isinstance(value, str) else value
        return True

    def get(self, key):
        return self.data.get(key)

    def delete(self, *keys):
        for key in keys:
            self.data.pop(key, None)

    def expire(self, key, seconds):
        return key in self.data

    def rpush(self, key, value):
        self.data.setdefault(key, []).append(value.encode() if isinstance(value, str) else value)

    def lpop(self, key, count):
        values = self.data.get(key, [])
        result = values[:count]
        del values[:count]
        return result

    def xadd(self, key, fields):
        entries = self.data.setdefault(key, [])
        entries.append((f"{len(entries) + 1}-0".encode(), {
            name.encode(): value.encode() if isinstance(value, str) else value for name, value in fields.items()
        }))

    def xread(self, streams, count, block):
        key, cursor = next(iter(streams.items()))
        entries = self.data.get(key, [])[int(cursor.split("-")[0]):][:count]
        return [(key.encode(), entries)] if entries else []

    def pipeline(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def execute(self):
        pass

    def exists(self, key):
        return key in self.data

    def eval(self, script, count, *arguments):
        if script == RESERVE_SESSION:
            active, lock, key, alive, _, limit, *_ = arguments
            sessions = self.data.setdefault(active, set())
            if self.exists(lock):
                return 1
            if len(sessions) >= limit:
                return 2
            sessions.add(key)
            self.set(lock, key)
            self.set(key, "queued")
            self.set(alive, "1")
            return 0
        if script == CLAIM_SESSION:
            _, lock, key, alive, output, *_ = arguments
            if self.get(lock) != key.encode() or self.get(key) != b"queued" or not self.exists(alive):
                return 0
            self.set(key, "starting")
            self.xadd(output, {"state": "starting"})
            return 1
        if script == FINISH_SESSION:
            active, lock, key, alive, output, pending, _, state, expected = arguments
            if expected and self.get(key) != expected.encode():
                return 0
            self.set(key, state)
            self.delete(alive, pending)
            if self.get(lock) == key.encode():
                self.delete(lock)
            if self.exists(active):
                self.data[active].discard(key)
                if not self.data[active]:
                    self.delete(active)
            self.xadd(output, {"state": state})
            return 1
        key, event, _ = arguments
        self.rpush(key, event)
        return 1


class TerminalTests(ExamBaseTestCase):
    def setUp(self):
        super().setUp()
        self.auth()
        self.exam_id = self.create_exam()["id"]
        self.assemble(self.exam_id)
        self.auth(self.student_token)
        self.url = f"/api/v1/my/exams/{self.exam_id}/problems/{self.problem1.id}/terminal"
        self.store = MemoryStore()
        self.connection = patch("exam.terminal.connection", return_value=self.store).start()
        self.enqueue = patch("exam.terminal.serve_terminal.apply_async").start()
        self.addCleanup(patch.stopall)

    def start(self):
        response = self.client.post(self.url, {"code": "print(input())"}, format="json")
        self.assertEqual(response.status_code, 202, response.content)
        return self.url + "/" + response.json()["sessionId"]

    def test_code_snapshot_no_grader_or_submission(self):
        url = self.start()
        args = self.enqueue.call_args.kwargs["args"]
        self.assertEqual(args[3], {"main.py": b"print(input())"})
        self.assertFalse(Submission.objects.exists())
        self.assertEqual(self.client.post(self.url, {"code": "print(2)"}, format="json").status_code, 409)
        self.auth(self.login(self.other_student.username))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_project_bundle_uses_all_public_files_and_rejects_private_paths(self):
        self.problem2.type = self.problem2.TYPE_ENGINEERING
        self.problem2.save(update_fields=["type"])
        ProjectBundle.objects.create(problem=self.problem2, archive=b"private package",
            public_files={"src/main.c": "", "Makefile": "all:\n\ttrue\n"}, runtime="build-tools")
        url = f"/api/v1/my/exams/{self.exam_id}/problems/{self.problem2.id}/terminal"
        result = self.client.post(url, {"files": {"src/main.c": "int main() {}"}}, format="json")
        self.assertEqual(result.status_code, 202, result.content)
        self.assertEqual(self.enqueue.call_args.kwargs["args"][3], {
            "src/main.c": b"int main() {}", "Makefile": b"all:\n\ttrue\n"})
        result = self.client.post(url, {"files": {"private/grader.py": ""}}, format="json")
        self.assertEqual(result.status_code, 400)

    def test_input_resize_output_and_offset(self):
        url = self.start()
        key = self.enqueue.call_args.kwargs["args"][0]
        self.store.set(key, "running")
        self.store.xadd(key + ":output", {"data": "你好\r\n".encode()})
        response = self.client.get(url).json()
        self.assertEqual(base64.b64decode(response["output"]).decode(), "你好\r\n")
        self.assertEqual(self.client.get(url + "?cursor=" + response["cursor"]).json()["output"], "")
        self.assertEqual(self.client.post(url, {"data": "\x03"}, format="json").status_code, 204)
        self.assertEqual(self.client.post(url, {"cols": 100, "rows": 30}, format="json").status_code, 204)
        self.assertEqual(len(self.store.data[key + ":input"]), 2)
        self.assertEqual(self.client.post(url, {"data": "a" * 16385}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {"cols": 0, "rows": 30}, format="json").status_code, 400)
        self.assertEqual(self.client.get(url + "?cursor=no").status_code, 400)
        self.store.set(key, "closed")
        self.assertEqual(self.client.post(url, {"data": "ls\r"}, format="json").status_code, 409)
        self.assertEqual(self.client.delete(url).status_code, 204)

    @override_settings(TERMINAL_MAX_SESSIONS=1)
    def test_full_capacity_returns_429_and_close_releases_slot(self):
        url = self.start()
        self.auth(self.login(self.other_student.username))
        self.assertEqual(self.client.post(self.url, {"code": "print(2)"}, format="json").status_code, 429)
        self.auth(self.student_token)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.auth(self.login(self.other_student.username))
        self.start()

    def test_exam_permissions_and_deadline(self):
        self.auth(self.teacher_token)
        self.assertEqual(self.client.post(self.url, {"code": "print(1)"}, format="json").status_code, 403)
        self.auth(self.student_token)
        Exam.objects.filter(pk=self.exam_id).update(end_time=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.post(self.url, {"code": "print(1)"}, format="json").status_code, 403)
        self.enqueue.assert_not_called()

    def test_finish_blocks_existing_terminal_and_new_connections(self):
        url = self.start()
        self.assertEqual(self.client.post(f"/api/v1/my/exams/{self.exam_id}/finish").status_code, 200)
        self.assertEqual(self.client.post(url, {"data": "pwd"}, format="json").status_code, 403)
        self.assertEqual(self.client.post(self.url, {"code": "print(2)"}, format="json").status_code, 403)
        self.enqueue.assert_called_once()

    def test_queue_failure_releases_session(self):
        self.enqueue.side_effect = RuntimeError("broker unavailable")
        self.assertEqual(self.client.post(self.url, {"code": "print(1)"}, format="json").status_code, 503)
        self.assertEqual(self.store.data, {})

    def test_worker_transports_input_output_and_removes_container(self):
        local, peer = socket.socketpair()
        self.addCleanup(local.close)
        self.addCleanup(peer.close)
        peer.settimeout(3)
        key, lock = f"terminal:{self.student.pk}:{self.exam_id}:{self.problem1.pk}:test", "test-lock"
        self.store.set(key, "queued")
        self.store.set(key + ":alive", "1")
        self.store.set(lock, key)
        self.store.rpush(key + ":input", '{"data":"hello\\r"}')
        received = []

        def shell():
            received.append(peer.recv(1024))
            peer.sendall("你好\r\n".encode())
            peer.shutdown(socket.SHUT_WR)

        thread = threading.Thread(target=shell)
        thread.start()
        client = MagicMock()
        client.containers.create.return_value.exec_run.return_value.exit_code = 0
        client.api.exec_start.return_value._sock = local
        with patch("exam.terminal._docker_client", return_value=client):
            serve_terminal.run(key, lock, "test-image", {"main.py": b"print(1)"}, time.time() + 5)
        thread.join(timeout=3)
        self.assertEqual(received, [b"hello\r"])
        self.assertEqual(b"".join(fields.get(b"data", b"") for _, fields in self.store.data[key + ":output"]),
                         "你好\r\n".encode())
        self.assertEqual(self.store.get(key), b"closed")
        self.assertFalse(self.store.exists(lock))
        client.containers.create.return_value.remove.assert_called_once_with(force=True)
        client.volumes.create.return_value.remove.assert_called_once_with(force=True)
        packed = client.containers.create.return_value.put_archive.call_args.args[1]
        with tarfile.open(fileobj=io.BytesIO(packed)) as archive:
            self.assertEqual(archive.getnames(), ["main.py"])
