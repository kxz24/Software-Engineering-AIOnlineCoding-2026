import io
import json
from unittest.mock import patch
from zipfile import ZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from exam.models import Exam, ExamProblem, ProjectSubmission, Submission
from exam.tests import ExamBaseTestCase
from judge.sandbox import SandboxResult
from judge.project_scoring import judge_project


def project_zip(entries):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


@override_settings(JUDGE_ENQUEUE_ENABLED=False, CACHES={
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "sample_runs": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "project-tests"},
})
class CourseProjectTests(ExamBaseTestCase):
    public = b'def grade(project):\n    return [{"name":"public", "points":10, "max_points":20}]\n'
    hidden = b'def grade(project):\n    return [{"name":"secret", "points":30, "max_points":30, "feedback":"private detail"}]\n'

    def setUp(self):
        super().setUp()
        self.archive = project_zip({"src/main.py": "print(1)"})
        self.auth()
        response = self.client.patch(f"/api/v1/problems/{self.problem2.pk}", {
            "payload": json.dumps({"type": "engineering", "judgeProfile": "script"}),
            "starterArchive": SimpleUploadedFile("starter.zip", self.archive),
            "publicScript": SimpleUploadedFile("public.py", self.public),
            "hiddenScript": SimpleUploadedFile("hidden.py", self.hidden),
        }, format="multipart")
        self.assertEqual(response.status_code, 400, response.content)
        # 模拟升级前已经发布的历史试卷。
        self.exam_id = self.create_exam()["id"]
        self.assemble(self.exam_id)
        self.problem2.type = "engineering"
        self.problem2.judge_profile = "script"
        self.problem2.project_starter = self.archive
        self.problem2.project_public = self.public.decode()
        self.problem2.project_hidden = self.hidden.decode()
        self.problem2.save()
        self.assertNotIn(b"private detail", response.content)
        ExamProblem.objects.filter(exam_id=self.exam_id, problem=self.problem2).update(score=100)
        self.url = f"/api/v1/my/exams/{self.exam_id}/problems/{self.problem2.id}"
        self.auth(self.student_token)

    def upload(self, endpoint, data):
        return self.client.post(self.url + "/" + endpoint, {
            "archive": SimpleUploadedFile("project.zip", data),
        }, format="multipart")

    def test_invalid_upload_does_not_consume_attempt(self):
        response = self.upload("submissions", project_zip({"../outside": "invalid"}))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Submission.objects.filter(exam_id=self.exam_id).exists())

    def test_retired_format_cannot_be_selected_published_or_used_by_agent(self):
        caps = self.client.get("/api/v1/agent/capabilities", {
            "examId": self.exam_id, "problemId": self.problem2.pk,
        })
        self.assertEqual(caps.status_code, 403)
        self.assertIn("ZIP", caps.json()["message"])
        self.auth()
        draft = self.create_exam()["id"]
        base = f"/api/v1/exams/{draft}"
        response = self.client.put(base + "/problems", {
            "problems": [{"problemId": self.problem2.pk, "score": 100}],
        }, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("ZIP", response.json()["message"])
        ExamProblem.objects.create(exam_id=draft, problem=self.problem2)
        response = self.client.post(base + "/publish", {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("ZIP", response.json()["message"])

    def test_historical_workspace_snapshot_can_be_read_offline(self):
        from exam.project_workspace import open_workspace, workspace_archive, workspace_payload

        self.problem2.project_template = project_zip({"src/main.py": "print(0)", "data.bin": b"\x00\xff"})
        self.problem2.save(update_fields=["project_template"])
        exam = Exam.objects.get(pk=self.exam_id)
        workspace = open_workspace(exam, self.problem2, self.student)
        data = workspace_payload(workspace)
        self.assertEqual(data["fixedFiles"], ["data.bin"])
        revisions = {item["path"]: item["revision"] for item in data["files"]}
        raw = workspace_archive(exam, self.problem2.pk, self.student, revisions, data["version"])
        with ZipFile(io.BytesIO(raw)) as snapshot:
            self.assertEqual(snapshot.read("src/main.py"), b"print(0)")
            self.assertEqual(snapshot.read("data.bin"), b"\x00\xff")

    @patch("exam.views.run_sample_tests.apply_async")
    def test_retired_project_endpoints_do_not_run_or_consume_attempts(self, enqueue):
        for asset in ["starter.zip", "public.py", "hidden.py"]:
            self.assertEqual(self.client.get(self.url + "/project-files/" + asset).status_code, 404)
        self.assertEqual(self.client.get(self.url + "/project-workspace").status_code, 404)
        for endpoint in ["sample-runs", "terminal", "submissions"]:
            with self.subTest(endpoint=endpoint):
                self.assertEqual(self.upload(endpoint, self.archive).status_code, 400)
        self.assertEqual(self.client.post(self.url + "/submissions", {"code": "pass"}, format="json").status_code, 400)
        self.assertFalse(Submission.objects.filter(exam_id=self.exam_id).exists())
        enqueue.assert_not_called()

    @patch("judge.project_scoring.run_script_sandbox")
    def test_historical_score_uses_snapshot_and_hides_private_details(self, sandbox):
        submission = Submission.objects.create(exam_id=self.exam_id, student=self.student,
                                               problem=self.problem2, code="", language="python",
                                               status=Submission.STATUS_JUDGING, judge_started_at=timezone.now())
        project = ProjectSubmission.objects.create(submission=submission, archive=self.archive,
            profile="script", public_script=self.public.decode(), hidden_script=self.hidden.decode())
        self.assertEqual(bytes(submission.project.archive), self.archive)
        self.problem2.project_hidden = "replaced later"
        self.problem2.save(update_fields=["project_hidden"])
        sandbox.side_effect = [
            SandboxResult("", [{"name": "public", "points": 10, "max_points": 20}]),
            SandboxResult("", [{"name": "secret", "points": 30, "max_points": 30, "feedback": "private detail"}]),
        ]
        judge_project(submission, project)
        self.assertEqual(sandbox.call_args.args[1], self.hidden.decode())
        detail_url = f"/api/v1/submissions/{submission.id}"
        student = self.client.get(detail_url).json()
        self.assertEqual(student["score"], 80)
        self.assertFalse(student["needsReview"])
        self.assertEqual(student["cases"][1]["name"], "隐藏用例 #2")
        self.assertNotIn("errorExcerpt", student["cases"][1])
        self.auth()
        teacher = self.client.get(detail_url).json()
        self.assertEqual(teacher["cases"][1]["errorExcerpt"], "private detail")
        self.assertEqual(self.client.patch(detail_url + "/project-review", {}, format="json").status_code, 404)
