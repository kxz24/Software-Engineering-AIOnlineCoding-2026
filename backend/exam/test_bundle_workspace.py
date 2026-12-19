"""工程题包从题库导入到考生交卷，覆盖同一工作区的各个消费者。"""
import io
import json
import tarfile
import zipfile
from unittest.mock import patch

from django.core.cache import caches
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from agent.harness import _public_snapshot
from agent.models import UserWorkspaceEdit
from agent.service import get_or_create_session
from exam.models import Exam, Submission
from exam.tests import ExamBaseTestCase
from judge.project_cases import run_bundle_cases
from problem.models import Problem
from problem.project_package import parse_package, validate_delta


def package(allow=True):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("project.json", json.dumps({
            "title": "Count", "description": "old", "runCommand": ["python3", "main.py"],
            "language": "python", "allowNewFiles": allow, "runtime": "build-tools",
        }))
        archive.writestr("statement.md", "new statement")
        archive.writestr("public/main.py", "print(0)")
        archive.writestr("public/large.txt", "x" * 220000)
        archive.writestr("fixtures/constant", "23")
        archive.writestr("materials/guide.md", "material")
        archive.writestr("private/tests.json", '[{"input":"secret-input","expected":"secret-answer"}]')
        archive.writestr("public-tests.json", '[{"input":"123","expected":"123"}]')
    return out.getvalue()


def token(data):
    return {"workspaceVersion": data["version"],
            "workspaceRevisions": {f["path"]: f["revision"] for f in data["files"]}}


@override_settings(AGENT_PROVIDER="mock", DEEPSEEK_API_KEY="test", AGENT_PROJECT_HARNESS_ENABLED=True, JUDGE_ENQUEUE_ENABLED=True,
                   CACHES={k: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": k}
                           for k in ("default", "sample_runs")})
class BundleWorkspaceTests(ExamBaseTestCase):
    def setUp(self):
        super().setUp()
        self.auth()
        response = self.client.post("/api/v1/problems/import-project", {
            "file": SimpleUploadedFile("test.zip", package())}, format="multipart")
        self.assertEqual(response.status_code, 201, response.content[:200])
        self.problem2 = Problem.objects.get(pk=response.json()["id"])
        self.bundle = self.problem2.project_bundle
        self.exam_id = self.create_exam(aiMode="open")["id"]
        self.assemble(self.exam_id)
        self.exam = Exam.objects.get(pk=self.exam_id)
        self.auth(self.student_token)
        self.base = f"/api/v1/my/exams/{self.exam_id}/problems/{self.problem2.pk}"
        self.url = self.base + "/project-workspace"
        self.start = self.client.get(self.url).json()

    def save(self, files, version=None):
        return self.client.put(self.url, {"files": files, **token(version or self.start)}, format="json")

    def test_versions_user_edits_and_submission(self):
        files = {**self.bundle.public_files, "main.py": "", "src/lib.py": "x=42"}
        updated = self.client.put(self.url, {
            **token(self.start), "bundleChanges": {"main.py": "", "src/lib.py": "x=42"},
        }, format="json")
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(self.save(files).status_code, 409)
        self.assertEqual(UserWorkspaceEdit.objects.count(), 2)
        self.assertEqual(self.client.post(self.base + "/submissions",
                         {"bundleSnapshot": token(self.start)}, format="json").status_code, 409)
        response = self.client.post(self.base + "/submissions",
                                    {"bundleSnapshot": token(updated.json())}, format="json")
        self.assertEqual(response.status_code, 201, response.content[:200])
        self.assertEqual(self.save(self.bundle.public_files, updated.json()).status_code, 200)
        self.assertEqual(json.loads(Submission.objects.get().code), {"files": {"main.py": "", "src/lib.py": "x=42"}})
        self.assertEqual(UserWorkspaceEdit.objects.count(), 4)

    def test_finished_exam_blocks_workspace_materials_and_sample_runs(self):
        self.exam.completions.create(student=self.student)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.save(self.bundle.public_files).status_code, 403)
        self.assertEqual(self.client.get(self.base + "/project-files/materials-5").status_code, 403)
        self.assertEqual(self.client.post(self.base + "/sample-runs", {}, format="json").status_code, 400)

    def test_bundle_submission_retry_counts_once(self):
        url = self.base + "/submissions"
        body = {"bundleSnapshot": token(self.start), "requestId": "retry"}
        first = self.client.post(url, body, format="json")
        self.assertEqual(first.status_code, 201)
        changed = self.save({**self.bundle.public_files, "main.py": "print(2)"})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self.client.post(url, {**body, "bundleSnapshot": token(changed.json())},
                                          format="json").status_code, 409)
        retry = self.client.post(url, body, format="json")
        self.assertEqual(retry.json()["submission"]["id"], first.json()["submission"]["id"])
        self.assertEqual(retry.json()["used"], 1)
        changed = {"files": {"main.py": "print(2)"}, "requestId": "retry"}
        self.assertEqual(self.client.post(url, changed, format="json").status_code, 409)

    def test_file_and_resource_boundaries(self):
        self.assertEqual(self.save({}).status_code, 400)
        self.assertEqual(self.save({**self.bundle.public_files, "extra.py": None}).status_code, 400)
        for path in ["../test", "fixtures/constant", "materials/x", "private/key", "MAIN.py", "main.py/foo"]:
            self.assertEqual(self.save({**self.bundle.public_files, path: "x"}).status_code, 400)
        self.assertEqual(self.save({**self.bundle.public_files, "main.py": "哈"*70000}).status_code, 400)
        with self.assertRaises(ValueError):
            validate_delta(self.bundle.public_files, {"extra.py": ""}, False)
        self.assertEqual(self.client.get(self.base + "/project-files/materials-5").content, b"material")
        self.assertEqual(self.client.get(self.base + "/project-files/materials-6").status_code, 404)
        self.assertEqual(self.client.get(self.base + "/project-files/fixtures-4").content, b"23")
        detail = self.client.get(f"/api/v1/my/exams/{self.exam_id}").content
        self.assertNotIn(b"secret-answer", detail)
        self.assertNotIn(b"secret-input", detail)
        self.assertIn(b"new statement", detail)
        self.auth()
        self.assertEqual(self.client.get(self.base + "/project-files/materials-5").status_code, 403)
        self.assertEqual(self.client.patch(f"/api/v1/problems/{self.problem2.pk}",
                         {"title": "change"}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/v1/problems", {"title": "old", "type": "engineering"},
                         format="json").status_code, 400)

    @patch("exam.terminal.serve_terminal.apply_async")
    @patch("exam.terminal.connection")
    @patch("exam.views.run_sample_tests.apply_async")
    def test_public_test_and_terminal_receive_same_version(self, enqueue, connect, start):
        connect.return_value.eval.return_value = 0
        data = self.save({**self.bundle.public_files, "helper.py": "42"}).json()
        body = {"bundleSnapshot": token(data)}
        for action in ("sample-runs", "terminal"):
            self.assertEqual(self.client.post(self.base + "/" + action, body, format="json").status_code, 202)
        queued = caches["sample_runs"].get(enqueue.call_args.kwargs["args"][0])
        self.assertEqual(queued["bundleFiles"], {"helper.py": "42"})
        files = start.call_args.kwargs["args"][3]
        self.assertEqual(files["helper.py"], b"42")
        self.assertEqual(files["fixtures/constant"], b"23")
        self.assertFalse(any(p.startswith(("materials/", "private/")) for p in files))
        self.assertFalse(Submission.objects.exists())

    def test_agent_uses_saved_paths_and_authorized_actions(self):
        data = self.save({**self.bundle.public_files, "lib.py": "42"}).json()
        session = get_or_create_session(self.exam, self.student, self.problem2)
        self.assertEqual(_public_snapshot(session)["lib.py"][0], "42")
        self.assertNotIn("fixtures/constant", _public_snapshot(session))
        url = f"/api/v1/agent/capabilities?examId={self.exam_id}&problemId={self.problem2.pk}"
        self.assertEqual(self.client.get(url).json()["actions"], ["answer", "run", "edit", "solve"])
        messages = f"/api/v1/agent/sessions/{session.pk}/messages"
        body = {"content": "修改", "action": "edit", "activeFile": f"p{self.problem2.pk}/lib.py",
                "bundleSnapshot": token(data)}
        with self.settings(DEEPSEEK_API_KEY=""):
            self.assertEqual(self.client.get(url).json()["actions"], ["answer"])
        with self.settings(AGENT_PROJECT_HARNESS_ENABLED=False):
            self.assertEqual(self.client.get(url).json()["actions"], ["answer"])
            self.assertEqual(self.client.post(messages, body, format="json").status_code, 403)
        self.assertEqual(self.client.post(messages, {**body, "bundleSnapshot": token(self.start)},
                                          format="json").status_code, 409)
        self.assertEqual(self.client.post(messages, body, format="json").status_code, 202)

    @patch("judge.project_cases._execute")
    def test_private_answer_stays_outside_execution_container(self, execute):
        self.assertEqual(parse_package(package())[0]["max_score"], 100)
        execute.return_value = ("", "secret-answer", "", 5)
        self.assertEqual(run_bundle_cases(self.bundle, {})["score"], 100)
        source = execute.call_args.args[2]
        with tarfile.open(fileobj=io.BytesIO(source)) as tar:
            self.assertEqual(tar.extractfile("stdin").read(), b"secret-input")
            self.assertNotIn(b"secret-answer", source)
            self.assertNotIn(b"material", source)
        execute.return_value = ("", "123", "", 3)
        self.assertEqual(run_bundle_cases(self.bundle, {}, preview=True)["cases"][0]["verdict"], "accepted")
        self.assertNotIn(b"secret-input", execute.call_args.args[2])
