import json
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import caches
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from judge.sandbox import SandboxResult
from judge.tasks import run_sample_tests

from problem.models import Problem, ProjectBundle
from user.models import User
from utils.jwt import encrypt_password

from .models import Exam, ExamProblem, Submission

# Create your tests here.
# 测试代码见test文件夹，因为测试跨APP，所以放在根目录下
# 单 app 内的接口测试放在本文件，跨 app 的放根目录 test 文件夹


def local_iso(value):
    """aware datetime → 本地时区 ISO 串（接口入参格式）"""
    return timezone.localtime(value).isoformat()


class ExamBaseTestCase(TestCase):
    """考试接口测试的公共环境：教师 / 管理员 / 两个学生 + 两道题 + 令牌"""

    def setUp(self):
        self.client = APIClient()
        self.teacher = User.objects.create(
            username="teacher1", password=encrypt_password("secret6"),
            nickname="刘老师", role=User.ROLE_TEACHER,
        )
        self.admin = User.objects.create(
            username="admin1", password=encrypt_password("secret6"),
            nickname="管理员", role=User.ROLE_ADMIN,
        )
        self.student = User.objects.create(
            username="2023012345", password=encrypt_password("secret6"),
            nickname="李同学", role=User.ROLE_STUDENT,
        )
        self.other_student = User.objects.create(
            username="2023019999", password=encrypt_password("secret6"),
            nickname="王同学", role=User.ROLE_STUDENT,
        )
        self.teacher_token = self.login("teacher1")
        self.student_token = self.login("2023012345")

        self.problem1 = Problem.objects.create(
            title="两数之和", type=Problem.TYPE_ALGORITHM, language=Problem.LANGUAGE_PYTHON,
            starter_code="def two_sum(): pass", created_by=self.teacher,
        )
        self.problem1.samples.create(
            name="样例 1", input_data="[2,7]\n9", expected_output="[0,1]", is_sample=True
        )
        self.problem1.samples.create(
            name="隐藏 1", input_data="[3,2]\n5", expected_output="[0,1]", is_sample=False
        )
        self.problem2 = Problem.objects.create(
            title="修复排序", type=Problem.TYPE_ALGORITHM, starter_code="def sort_orders(): pass", created_by=self.teacher,
        )

    def login(self, username):
        resp = self.client.patch(
            "/api/v1/login", {"username": username, "password": "secret6"}, format="json"
        )
        return resp.json()["jwt"]

    def auth(self, token=None):
        self.client.credentials(HTTP_AUTHORIZATION=token or self.teacher_token)

    def create_exam(self, **overrides):
        """建一场默认进行中（开始 1 小时前，结束 1 小时后）的考试"""
        now = timezone.now()
        body = {
            "title": "软件工程 · 期中机考",
            "course": "软件工程（2026 秋）",
            "startTime": local_iso(now - timedelta(hours=1)),
            "endTime": local_iso(now + timedelta(hours=1)),
            "durationMinutes": 120,
            "submitLimit": 2,
            "aiMode": "limited",
            "notice": "开考 15 分钟后禁止入场",
        }
        body.update(overrides)
        resp = self.client.post("/api/v1/exams", body, format="json")
        assert resp.status_code == 201, resp.content
        return resp.json()

    def assemble(self, exam_id):
        """组卷并发布"""
        resp = self.client.put(
            f"/api/v1/exams/{exam_id}/problems",
            {"problems": [{"problemId": self.problem1.id, "score": 60},
                          {"problemId": self.problem2.id, "score": 40}]},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        resp = self.client.post(f"/api/v1/exams/{exam_id}/publish", {}, format="json")
        assert resp.status_code == 200, resp.content
        return resp.json()


@override_settings(
    JUDGE_ENQUEUE_ENABLED=True,
    CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "sample_runs": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "test-sample-runs",
        },
    },
)
class SampleRunTestCase(ExamBaseTestCase):
    def setUp(self):
        super().setUp()
        caches["sample_runs"].clear()
        self.auth()
        self.exam_id = self.create_exam()["id"]
        self.assemble(self.exam_id)
        self.problem = self.problem1
        self.problem.language = Problem.LANGUAGE_CPP
        self.problem.save(update_fields=["language"])
        self.url = f"/api/v1/my/exams/{self.exam_id}/problems/{self.problem.id}/sample-runs"
        self.auth(self.student_token)

    @patch("exam.views.run_sample_tests.apply_async")
    @patch("judge.tasks.run_sandbox")
    def test_preview_runs_only_public_samples_without_spending_a_submission(self, sandbox, enqueue):
        sandbox.return_value = SandboxResult(
            compile_output="",
            cases=[{
                "index": 1, "verdict": "wrong_answer", "time_ms": 6,
                "output_excerpt": "[1,0]", "error_excerpt": "",
            }],
        )
        exam = Exam.objects.get(pk=self.exam_id)
        for _ in range(exam.submit_limit):
            Submission.objects.create(exam=exam, problem=self.problem, student=self.student)

        response = self.client.post(self.url, {"code": "int main() {}"}, format="json")
        self.assertEqual(response.status_code, 202, response.content)
        result_url = f"{self.url}/{response.json()['runId']}"
        self.assertEqual(self.client.get(result_url).json(), {"status": "queued"})
        self.assertEqual(self.client.post(self.url, {"code": "int main() {}"}, format="json").status_code, 409)

        run_sample_tests.run(*enqueue.call_args.kwargs["args"])
        sandbox_args = sandbox.call_args.kwargs
        self.assertEqual(sandbox_args["language_key"], Problem.LANGUAGE_CPP)
        self.assertEqual([case.name for case in sandbox_args["cases"]], ["样例 1"])
        result = self.client.get(result_url).json()
        self.assertTrue(result["compileOk"])
        self.assertEqual(result["cases"][0]["expectedOutput"], "[0,1]")
        self.assertEqual(result["cases"][0]["outputExcerpt"], "[1,0]")
        self.assertEqual(Submission.objects.count(), exam.submit_limit)

        self.auth(self.login(self.other_student.username))
        self.assertEqual(self.client.get(result_url).status_code, 404)

    @patch("exam.views.run_sample_tests.apply_async")
    @patch("judge.tasks.run_sandbox")
    def test_compiler_diagnostics_are_available_without_public_samples(self, sandbox, enqueue):
        self.problem.samples.filter(is_sample=True).delete()
        sandbox.return_value = SandboxResult("main.cpp: error: expected ';'", [], compile_ok=False)

        response = self.client.post(self.url, {"code": "int main() {"}, format="json")
        self.assertEqual(response.status_code, 202, response.content)
        run_sample_tests.run(*enqueue.call_args.kwargs["args"])
        self.assertTrue(sandbox.call_args.kwargs["compile_only"])
        self.assertEqual(sandbox.call_args.kwargs["cases"], [])
        result = self.client.get(f"{self.url}/{response.json()['runId']}").json()
        self.assertFalse(result["compileOk"])
        self.assertIn("expected ';'", result["compileOutput"])
        self.assertEqual(Submission.objects.count(), 0)


class ExamRBACTestCase(ExamBaseTestCase):
    """考试接口的权限分级"""

    def test_rbac(self):
        """未登录 401；学生访问管理端 403；教师 / 管理员 200"""
        self.assertEqual(self.client.get("/api/v1/exams").status_code, 401)

        self.auth(self.student_token)
        self.assertEqual(self.client.get("/api/v1/exams").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/exams", {"title": "x"}, format="json").status_code, 403)
        self.assertEqual(
            self.client.post("/api/v1/exams/1/publish", {}, format="json").status_code, 403
        )

        self.auth()
        self.assertEqual(self.client.get("/api/v1/exams").status_code, 200)

        self.auth(self.login("admin1"))
        self.assertEqual(self.client.get("/api/v1/exams").status_code, 200)


class ExamManageTestCase(ExamBaseTestCase):
    """创建 / 编辑 / 组卷 / 名单 / 发布流转"""

    def test_create_list_detail(self):
        """创建后为草稿；列表与详情字段完整"""
        self.auth()
        exam = self.create_exam()

        self.assertEqual(exam["status"], "draft")
        self.assertEqual(exam["problemCount"], 0)
        self.assertTrue(exam["openToAll"])  # 名单为空 = 全体学生

        resp = self.client.get("/api/v1/exams")
        titles = [item["title"] for item in resp.json()["exams"]]
        self.assertIn("软件工程 · 期中机考", titles)

        detail = self.client.get(f"/api/v1/exams/{exam['id']}").json()
        self.assertEqual(detail["notice"], "开考 15 分钟后禁止入场")
        self.assertEqual(detail["createdBy"], "teacher1")

    def test_teacher_only_manages_own_exams(self):
        self.auth()
        own = self.create_exam()
        other = User.objects.create(username="second-teacher", role=User.ROLE_TEACHER)
        foreign = Exam.objects.create(title="另一场考试", created_by=other)
        rows = self.client.get("/api/v1/exams").json()["exams"]
        by_id = {row["id"]: row for row in rows}
        self.assertIn(own["id"], by_id)
        self.assertNotIn(foreign.pk, by_id)
        self.assertEqual(
            self.client.get(f"/api/v1/exams/{foreign.pk}").status_code, 403
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/exams/{foreign.pk}", {"title": "越权修改"}, format="json"
            ).status_code,
            403,
        )

    def test_create_validation(self):
        """缺名称 / 时间格式 / 结束早于开始均 400"""
        self.auth()
        cases = [
            {"title": ""},                                        # 无名称
            {"title": "t", "startTime": "not-a-time"},            # 时间格式
            {"title": "t", "durationMinutes": 0},                 # 时长非法
            {"title": "t", "aiMode": "free"},                     # AI 策略非法
        ]
        for body in cases:
            resp = self.client.post("/api/v1/exams", body, format="json")
            self.assertEqual(resp.status_code, 400, body)

        now = timezone.now()
        resp = self.client.post(
            "/api/v1/exams",
            {"title": "t", "startTime": local_iso(now + timedelta(hours=2)),
             "endTime": local_iso(now + timedelta(hours=1))},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("结束时间", resp.json()["message"])

    def test_update_and_delete(self):
        """草稿可改可删；已发布未开始可改；开始后冻结；归档不可改"""
        self.auth()
        now = timezone.now()

        # 草稿：可改可删
        draft = self.create_exam(title="草稿")
        resp = self.client.patch(
            f"/api/v1/exams/{draft['id']}", {"title": "草稿（改）"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["title"], "草稿（改）")
        self.assertEqual(self.client.delete(f"/api/v1/exams/{draft['id']}").status_code, 200)

        # 已发布未开始：可改不可删
        upcoming = self.create_exam(
            title="未开始", startTime=local_iso(now + timedelta(hours=1)),
            endTime=local_iso(now + timedelta(hours=2)),
        )
        self.assemble(upcoming["id"])
        resp = self.client.patch(
            f"/api/v1/exams/{upcoming['id']}", {"notice": "new"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            self.client.delete(f"/api/v1/exams/{upcoming['id']}").status_code, 400
        )

        # 进行中：配置冻结
        ongoing = self.create_exam(title="进行中")
        self.assemble(ongoing["id"])
        resp = self.client.patch(
            f"/api/v1/exams/{ongoing['id']}", {"notice": "x"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("冻结", resp.json()["message"])

        # 进行中：组卷与名单同样冻结
        resp = self.client.put(
            f"/api/v1/exams/{ongoing['id']}/problems",
            {"problems": [{"problemId": self.problem1.id}]},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("冻结", resp.json()["message"])
        resp = self.client.put(
            f"/api/v1/exams/{ongoing['id']}/candidates",
            {"candidates": ["2023012345"]},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("冻结", resp.json()["message"])

        # 归档后：不可改
        ended = self.create_exam(
            title="已结束", startTime=local_iso(now - timedelta(hours=2)),
            endTime=local_iso(now - timedelta(hours=1)),
        )
        self.assemble(ended["id"])
        self.client.post(f"/api/v1/exams/{ended['id']}/archive", {}, format="json")
        resp = self.client.patch(
            f"/api/v1/exams/{ended['id']}", {"notice": "y"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

    def test_assemble_problems(self):
        """组卷：顺序与分值；重复 / 不存在的题目 400"""
        self.auth()
        exam = self.create_exam()

        resp = self.client.put(
            f"/api/v1/exams/{exam['id']}/problems",
            {"problems": [
                {"problemId": self.problem2.id, "score": 30},
                {"problemId": self.problem1.id, "score": 70},
            ]},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        problems = resp.json()["problems"]
        self.assertEqual([p["problemId"] for p in problems], [self.problem2.id, self.problem1.id])
        self.assertEqual(problems[0]["score"], 30)
        self.assertEqual(problems[1]["sampleCount"], 1)
        self.assertEqual(problems[1]["hiddenCount"], 1)

        resp = self.client.put(
            f"/api/v1/exams/{exam['id']}/problems",
            {"problems": [{"problemId": self.problem1.id}, {"problemId": self.problem1.id}]},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("重复", resp.json()["message"])

        resp = self.client.put(
            f"/api/v1/exams/{exam['id']}/problems",
            {"problems": [{"problemId": 999}]},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_candidates(self):
        """名单替换；非学生账号 400；空名单回到全体学生"""
        self.auth()
        exam = self.create_exam()

        resp = self.client.put(
            f"/api/v1/exams/{exam['id']}/candidates",
            {"candidates": ["2023012345"]},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["candidates"], ["2023012345"])
        self.assertFalse(resp.json()["openToAll"])

        resp = self.client.put(
            f"/api/v1/exams/{exam['id']}/candidates",
            {"candidates": ["teacher1"]},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("不是学生", resp.json()["message"])

        resp = self.client.put(
            f"/api/v1/exams/{exam['id']}/candidates", {"candidates": []}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["openToAll"])

    def test_publish_flow(self):
        """发布校验（时间 / 题目 / 名单）与撤回冻结"""
        self.auth()
        exam = self.create_exam()
        exam_id = exam["id"]

        # 没组卷不能发布
        resp = self.client.post(f"/api/v1/exams/{exam_id}/publish", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("组卷", resp.json()["message"])

        # 没有时间不能发布
        no_time = self.create_exam(title="无时间考试", startTime="", endTime="")
        self.client.put(
            f"/api/v1/exams/{no_time['id']}/problems",
            {"problems": [{"problemId": self.problem1.id}]}, format="json",
        )
        resp = self.client.post(f"/api/v1/exams/{no_time['id']}/publish", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("时间", resp.json()["message"])

        # 完整配置（时间 + 题目）后发布成功，重复发布 400
        self.client.put(
            f"/api/v1/exams/{exam_id}/problems",
            {"problems": [{"problemId": self.problem1.id}]}, format="json",
        )
        resp = self.client.post(f"/api/v1/exams/{exam_id}/publish", {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "published")
        resp = self.client.post(f"/api/v1/exams/{exam_id}/publish", {}, format="json")
        self.assertEqual(resp.status_code, 400)

        # 未开始的考试可撤回回草稿
        now = timezone.now()
        upcoming = self.create_exam(
            title="未开始", startTime=local_iso(now + timedelta(hours=1)),
            endTime=local_iso(now + timedelta(hours=2)),
        )
        self.assemble(upcoming["id"])
        resp = self.client.post(f"/api/v1/exams/{upcoming['id']}/withdraw", {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "draft")

        # 已开始的考试不能撤回
        resp = self.client.post(f"/api/v1/exams/{exam_id}/withdraw", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("冻结", resp.json()["message"])

    def test_archive_flow(self):
        """未结束不能归档；结束后归档成功且学生仍可见（历史）"""
        self.auth()
        now = timezone.now()
        exam = self.create_exam(
            title="可归档", startTime=local_iso(now - timedelta(hours=2)),
            endTime=local_iso(now - timedelta(hours=1)),
        )
        self.assemble(exam["id"])

        resp = self.client.post(f"/api/v1/exams/{exam['id']}/archive", {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "archived")

        ongoing = self.create_exam(title="进行中")
        self.assemble(ongoing["id"])
        resp = self.client.post(f"/api/v1/exams/{ongoing['id']}/archive", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("尚未结束", resp.json()["message"])

        # 归档考试学生侧仍可见，状态为 finished
        self.auth(self.student_token)
        exams = self.client.get("/api/v1/my/exams").json()["exams"]
        archived = [e for e in exams if e["id"] == exam["id"]]
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0]["studentStatus"], "finished")


class StudentExamTestCase(ExamBaseTestCase):
    def test_batched_exam_summaries(self):
        from user.models import CourseClass
        from . import controllers

        course = CourseClass.objects.create(owner=self.teacher, name="课程", invite_code="TEST01")
        course.members.add(self.student)
        exams = [Exam.objects.create(title=str(i), status=Exam.STATUS_PUBLISHED,
                                     course_class=course if i == 0 else None) for i in range(4)]
        exams[1].candidates.add(self.student)
        exams[2].candidates.add(self.other_student)
        for exam in exams:
            ExamProblem.objects.create(exam=exam, problem=self.problem1, score=80)
            for score in (20, 60):
                Submission.objects.create(exam=exam, student=self.student, problem=self.problem1,
                                          status=Submission.STATUS_JUDGED, score=score)
        with self.assertNumQueries(6):
            rows = controllers.exam_summaries(controllers.list_exams())
        self.assertEqual(rows, [controllers.exam_summary(e) for e in controllers.list_exams()])
        with self.assertNumQueries(8):
            rows = controllers.student_exams(self.student)
        self.assertEqual({r["title"] for r in rows}, {"0", "1", "3"})
        for row in rows:
            self.assertEqual((row["myBestScore"], row["maxScore"], row["mySubmissions"]), (60, 80, 2))
        course.members.clear()
        self.assertEqual({r["title"] for r in controllers.student_exams(self.student)}, {"1", "3"})

    def test_project_submission_accepts_sparse_or_empty_file_overlay(self):
        import json

        self.problem1.type = Problem.TYPE_ENGINEERING
        self.problem1.save(update_fields=["type"])
        ProjectBundle.objects.create(
            problem=self.problem1, archive=b"fixture", runtime="build-tools",
            grader_command=["true"],
            public_files={"large.txt": "x" * 220_000, "src/main.c": "starter"},
        )
        self.auth()
        exam = self.create_exam()
        self.assemble(exam["id"])
        self.auth(self.student_token)
        url = f"/api/v1/my/exams/{exam['id']}/problems/{self.problem1.id}/submissions"
        changed = self.client.post(url, {"files": {"src/main.c": "answer"}}, format="json")
        self.assertEqual(changed.status_code, 201)
        saved = Submission.objects.get(pk=changed.json()["submission"]["id"])
        self.assertEqual(json.loads(saved.code), {"files": {"src/main.c": "answer"}})
        unchanged = self.client.post(url, {"files": {}}, format="json")
        self.assertEqual(unchanged.status_code, 201)

    """学生侧：可见性、题面（不含隐藏测试）与提交"""

    def test_visibility(self):
        """草稿不可见；名单为空全体学生可见；指定名单只有成员可见"""
        self.auth()
        draft = self.create_exam(title="草稿不可见")
        published = self.create_exam(title="全体可见")
        self.assemble(published["id"])
        limited = self.create_exam(title="名单可见")
        # 名单要在发布前设置：开考后配置冻结（见 test_update_and_delete）
        self.client.put(
            f"/api/v1/exams/{limited['id']}/candidates",
            {"candidates": ["2023019999"]}, format="json",
        )
        self.assemble(limited["id"])

        self.auth(self.student_token)
        titles = [e["title"] for e in self.client.get("/api/v1/my/exams").json()["exams"]]
        self.assertIn("全体可见", titles)
        self.assertNotIn("草稿不可见", titles)
        self.assertNotIn("名单可见", titles)  # 名单里只有 2023019999

        # 非名单学生看详情 403，名单内学生可以
        resp = self.client.get(f"/api/v1/my/exams/{limited['id']}")
        self.assertEqual(resp.status_code, 403)
        self.auth(self.login("2023019999"))
        self.assertEqual(self.client.get(f"/api/v1/my/exams/{limited['id']}").status_code, 200)

        # 学生状态：进行中
        self.auth(self.student_token)
        detail = self.client.get(f"/api/v1/my/exams/{published['id']}").json()
        self.assertEqual(detail["status"], "ongoing")

    def test_student_detail_hides_hidden_tests(self):
        """学生题面只带样例测试与初始代码，隐藏测试不下发"""
        self.auth()
        exam = self.create_exam()
        self.assemble(exam["id"])

        self.auth(self.student_token)
        detail = self.client.get(f"/api/v1/my/exams/{exam['id']}").json()
        problem = [p for p in detail["problems"] if p["problemId"] == self.problem1.id][0]
        self.assertEqual(problem["starterCode"], "def two_sum(): pass")
        self.assertEqual(len(problem["samples"]), 1)  # 只有样例，隐藏的 1 条不在
        self.assertEqual(problem["samples"][0]["name"], "样例 1")
        self.assertNotIn("hiddenCount", problem)

    def test_submission_flow(self):
        """提交计次与剩余次数；判题未接入，状态固定 pending"""
        self.auth()
        exam = self.create_exam()
        self.assemble(exam["id"])
        exam_id = exam["id"]

        self.auth(self.student_token)
        url = f"/api/v1/my/exams/{exam_id}/problems/{self.problem1.id}/submissions"

        resp = self.client.post(url, {"code": "print(1)"}, format="json")
        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        self.assertEqual(body["used"], 1)
        self.assertEqual(body["remaining"], 1)
        self.assertEqual(body["submission"]["status"], "pending")

        # 第二次用完
        resp = self.client.post(url, {"code": "print(2)"}, format="json")
        self.assertEqual(resp.json()["remaining"], 0)
        # 第三次超限
        resp = self.client.post(url, {"code": "print(3)"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("提交次数", resp.json()["message"])

        # 空代码 400
        other_url = f"/api/v1/my/exams/{exam_id}/problems/{self.problem2.id}/submissions"
        self.assertEqual(
            self.client.post(other_url, {"code": "   "}, format="json").status_code, 400
        )

        # 不在本场考试题目的提交 404
        resp = self.client.post(
            f"/api/v1/my/exams/{exam_id}/problems/999/submissions",
            {"code": "x"}, format="json",
        )
        self.assertEqual(resp.status_code, 404)

        # 我的提交历史（含代码）
        history = self.client.get(url).json()["submissions"]
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["code"], "print(2)")

        # 管理端能看到全部提交
        self.auth()
        resp = self.client.get(f"/api/v1/exams/{exam_id}/submissions").json()
        self.assertEqual(resp["total"], 2)
        self.assertEqual(resp["submissions"][0]["username"], "2023012345")

    def test_project_bundle_submission_preserves_all_files(self):
        self.auth()
        self.problem2.type = self.problem2.TYPE_ENGINEERING
        self.problem2.save(update_fields=["type"])
        bundle = ProjectBundle.objects.create(
            problem=self.problem2, archive=b"package", runtime="build-tools",
            public_files={"src/main.c": "starter", "Makefile": "all:"},
            grader_command=["python3", "private/grade.py"],
        )
        exam = self.create_exam()
        self.assemble(exam["id"])
        self.auth(self.student_token)
        url = f"/api/v1/my/exams/{exam['id']}/problems/{self.problem2.id}/submissions"
        files = {"src/main.c": "int main(void) { return 0; }", "Makefile": "all:"}
        response = self.client.post(url, {"files": files}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        submission = Submission.objects.get(pk=response.json()["submission"]["id"])
        self.assertEqual(json.loads(submission.code)["files"], files)
        self.assertFalse(hasattr(submission, "project"))

        bundle.preparation_status = "failed"
        bundle.save(update_fields=["preparation_status"])
        response = self.client.post(url, {"files": files}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Submission.objects.filter(problem=self.problem2).count(), 1)

    def test_submission_time_rules(self):
        """未开始 / 已结束的考试不能提交"""
        self.auth()
        now = timezone.now()
        upcoming = self.create_exam(
            title="未开始", startTime=local_iso(now + timedelta(hours=1)),
            endTime=local_iso(now + timedelta(hours=2)),
        )
        self.assemble(upcoming["id"])
        ended = self.create_exam(
            title="已结束", startTime=local_iso(now - timedelta(hours=2)),
            endTime=local_iso(now - timedelta(minutes=5)),
        )
        self.assemble(ended["id"])

        self.auth(self.student_token)
        url = f"/api/v1/my/exams/{upcoming['id']}/problems/{self.problem1.id}/submissions"
        resp = self.client.post(url, {"code": "x"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("尚未开始", resp.json()["message"])

        url = f"/api/v1/my/exams/{ended['id']}/problems/{self.problem1.id}/submissions"
        resp = self.client.post(url, {"code": "x"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("已结束", resp.json()["message"])

    def test_teacher_cannot_submit_as_student(self):
        """名单为空的考试，非学生角色也不算考生"""
        self.auth()
        exam = self.create_exam()
        self.assemble(exam["id"])

        url = f"/api/v1/my/exams/{exam['id']}/problems/{self.problem1.id}/submissions"
        resp = self.client.post(url, {"code": "x"}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertIn("名单", resp.json()["message"])


class ExamModelTestCase(ExamBaseTestCase):
    """模型层：级联删除与唯一约束"""

    def test_delete_cascades(self):
        """删考试连带组卷 / 名单 / 提交；删题目前先移出考试"""
        self.auth()
        exam = self.create_exam()
        exam_id = exam["id"]
        self.assemble(exam_id)
        self.auth(self.student_token)
        self.client.post(
            f"/api/v1/my/exams/{exam_id}/problems/{self.problem1.id}/submissions",
            {"code": "x"}, format="json",
        )

        self.assertEqual(Submission.objects.filter(exam_id=exam_id).count(), 1)
        Exam.objects.filter(id=exam_id).delete()
        self.assertEqual(Submission.objects.filter(exam_id=exam_id).count(), 0)
        self.assertEqual(ExamProblem.objects.filter(exam_id=exam_id).count(), 0)

    def test_unique_constraints(self):
        exam = Exam.objects.create(title="约束", created_by=self.teacher)
        ExamProblem.objects.create(exam=exam, problem=self.problem1, order=0, score=50)
        with self.assertRaises(Exception):
            ExamProblem.objects.create(exam=exam, problem=self.problem1, order=1, score=50)


class ExamReliabilityTestCase(ExamBaseTestCase):
    def setUp(self):
        super().setUp()
        from user.models import CourseClass
        self.course = CourseClass.objects.create(
            owner=self.teacher, name="软件工程（2026 秋）", invite_code="EXAMR01",
            status=CourseClass.STATUS_APPROVED,
        )
        self.course.members.add(self.student)

    def test_problems_hidden_before_exam_starts(self):
        now = timezone.now()
        self.auth()
        exam = self.create_exam(
            title="未开始考试",
            classId=self.course.id,
            startTime=local_iso(now + timedelta(hours=1)),
            endTime=local_iso(now + timedelta(hours=2)),
        )
        self.assemble(exam["id"])
        self.auth(self.student_token)
        detail = self.client.get(f"/api/v1/my/exams/{exam['id']}").json()
        self.assertEqual(detail["status"], "upcoming")
        self.assertFalse(detail["problemsAvailable"])
        self.assertEqual(detail["problems"], [])
        self.assertEqual(detail["problemCount"], 2)
        self.assertNotIn("两数之和", str(detail))

    def test_class_roster_snapshot_after_publish(self):
        self.auth()
        exam = self.create_exam(title="名单快照", classId=self.course.id)
        self.assemble(exam["id"])
        # 发布后改动课程成员，不影响已冻结的考试名单。
        self.course.members.remove(self.student)
        self.course.members.add(self.other_student)

        self.auth(self.student_token)
        self.assertEqual(
            self.client.get(f"/api/v1/my/exams/{exam['id']}").status_code, 200
        )
        self.auth(self.login("2023019999"))
        self.assertEqual(
            self.client.get(f"/api/v1/my/exams/{exam['id']}").status_code, 403
        )

    def test_rejected_course_hides_exam_consistently(self):
        self.auth()
        exam = self.create_exam(title="驳回课程考试", classId=self.course.id)
        self.assemble(exam["id"])
        self.course.status = "rejected"
        self.course.save(update_fields=["status"])
        self.auth(self.student_token)
        titles = [item["title"] for item in self.client.get("/api/v1/my/exams").json()["exams"]]
        self.assertNotIn("驳回课程考试", titles)
        self.assertEqual(
            self.client.get(f"/api/v1/my/exams/{exam['id']}").status_code, 403
        )

    def test_duplicate_submission_request_is_idempotent(self):
        self.auth()
        exam = self.create_exam(title="幂等考试")
        self.assemble(exam["id"])
        self.auth(self.student_token)
        url = f"/api/v1/my/exams/{exam['id']}/problems/{self.problem1.id}/submissions"
        body = {"code": "print(1)", "requestId": "req-same-001"}
        first = self.client.post(url, body, format="json")
        second = self.client.post(url, body, format="json")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(
            first.json()["submission"]["id"], second.json()["submission"]["id"]
        )
        self.assertEqual(
            Submission.objects.filter(exam_id=exam["id"], request_id="req-same-001").count(),
            1,
        )
        self.assertEqual(second.json()["used"], 1)
        conflict = self.client.post(
            url, {"code": "print(2)", "requestId": "req-same-001"}, format="json"
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertIn("内容不一致", conflict.json()["message"])
        # 主动重复提交相同代码但使用新请求编号，仍会占用新的提交次数。
        third = self.client.post(
            url, {"code": "print(1)", "requestId": "req-new-002"}, format="json"
        )
        self.assertEqual(third.status_code, 201)
        self.assertEqual(third.json()["used"], 2)


class ExamDraftFinishTests(ExamBaseTestCase):
    def test_answer_progress_is_personal_and_counts_only_valid_attempts(self):
        exam_id = self.exam["id"]
        def states():
            row = self.client.get("/api/v1/my/exams").json()["exams"][0]
            detail = self.client.get(f"/api/v1/my/exams/{exam_id}").json()
            answers = [problem["progress"] for problem in detail["problems"]]
            self.assertCountEqual(row["answerStates"], [a["state"] for a in answers])
            return answers

        Submission.objects.create(exam_id=exam_id, student=self.other_student, problem=self.problem1,
                                  status="judged", score=60, verdict="accepted")
        Submission.objects.create(exam_id=exam_id, student=self.student, problem=self.problem1,
                                  status="failed", verdict="system_error")
        self.assertEqual(states()[0]["used"], 0)
        for problem, score in [(self.problem1, 60), (self.problem2, 20)]:
            Submission.objects.create(exam_id=exam_id, student=self.student, problem=problem,
                                      status="judged", score=score, verdict="accepted" if score == 60 else "partial",
                                      passed_count=2 if score == 60 else 1, total_count=2)
        first, second = states()
        self.assertEqual((first["state"], first["used"]), ("full", 1))
        self.assertEqual((second["state"], second["passed"], second["total"]), ("submitted", 1, 2))
        last = Submission.objects.create(exam_id=exam_id, student=self.student, problem=self.problem2)
        self.assertEqual(states()[1]["state"], "judging")
        Submission.objects.filter(pk=last.pk).update(status="judged", score=10, verdict="partial")
        self.assertEqual(states()[1]["state"], "exhausted")
        self.assertEqual(states()[1]["score"], 20)
        Exam.objects.filter(pk=exam_id).update(scoring_mode=Exam.SCORING_LAST)
        self.assertEqual(states()[1]["score"], 10)
        Submission.objects.filter(pk=last.pk).update(score=40, verdict="accepted", passed_count=2, total_count=2)
        self.assertEqual(states()[1]["state"], "full")

    def setUp(self):
        super().setUp()
        self.auth()
        self.exam = self.create_exam(title="草稿考试")
        self.assemble(self.exam["id"])
        self.auth(self.student_token)
        self.draft_url = (
            f"/api/v1/my/exams/{self.exam['id']}/problems/{self.problem1.id}/draft"
        )

    def test_draft_roundtrip_version_and_conflict(self):
        saved = self.client.put(
            self.draft_url,
            {"code": "print(1)", "language": "python", "version": 0},
            format="json",
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["draft"]["version"], 1)
        listed = self.client.get(f"/api/v1/my/exams/{self.exam['id']}/drafts").json()
        self.assertEqual(listed["drafts"][0]["code"], "print(1)")

        conflict = self.client.put(
            self.draft_url,
            {"code": "print(2)", "language": "python", "version": 0},
            format="json",
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["draft"]["code"], "print(1)")

        updated = self.client.put(
            self.draft_url,
            {"code": "print(2)", "language": "python", "version": 1},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["draft"]["version"], 2)

    def test_draft_and_submission_share_byte_limit(self):
        big = "中" * 70000
        draft = self.client.put(
            self.draft_url,
            {"code": big, "language": "python", "version": 0},
            format="json",
        )
        self.assertEqual(draft.status_code, 400)
        submission = self.client.post(
            f"/api/v1/my/exams/{self.exam['id']}/problems/{self.problem1.id}/submissions",
            {"code": big}, format="json",
        )
        self.assertEqual(submission.status_code, 400)

    def test_finish_exam_is_final_and_blocks_submission(self):
        submitted = self.client.post(
            f"/api/v1/my/exams/{self.exam['id']}/problems/{self.problem1.id}/submissions",
            {"code": "print(1)"}, format="json",
        )
        self.assertEqual(submitted.status_code, 201)
        finished = self.client.post(f"/api/v1/my/exams/{self.exam['id']}/finish")
        self.assertEqual(finished.status_code, 200)
        # 重复结束保持幂等
        self.assertEqual(
            self.client.post(f"/api/v1/my/exams/{self.exam['id']}/finish").status_code, 200
        )
        detail = self.client.get(f"/api/v1/my/exams/{self.exam['id']}").json()
        self.assertEqual(detail["status"], "finished")
        self.assertTrue(detail["studentFinished"])
        self.assertEqual(detail["problemsAvailable"], False)
        self.assertEqual(len(detail["problems"]), 2)
        blocked = self.client.post(
            f"/api/v1/my/exams/{self.exam['id']}/problems/{self.problem1.id}/submissions",
            {"code": "print(2)"}, format="json",
        )
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("已结束", blocked.json()["message"])
        # 结束后不再允许服务端草稿写入
        self.assertEqual(
            self.client.put(self.draft_url, {"code": "x", "version": 0}, format="json").status_code,
            403,
        )

    def test_system_error_submission_does_not_consume_attempt(self):
        from .models import Submission
        self.auth()
        exam = self.create_exam(title="故障补偿", submitLimit=1)
        self.assemble(exam["id"])
        self.auth(self.student_token)
        url = f"/api/v1/my/exams/{exam['id']}/problems/{self.problem1.id}/submissions"
        first = self.client.post(
            url, {"code": "print(1)", "requestId": "failed-001"}, format="json"
        )
        self.assertEqual(first.status_code, 201)
        Submission.objects.filter(pk=first.json()["submission"]["id"]).update(
            status=Submission.STATUS_FAILED, verdict=Submission.VERDICT_SYSTEM_ERROR
        )
        retry = self.client.post(
            url, {"code": "print(2)", "requestId": "retry-002"}, format="json"
        )
        self.assertEqual(retry.status_code, 201)
        self.assertEqual(retry.json()["used"], 1)
        self.assertEqual(retry.json()["remaining"], 0)

    def test_scoring_sequences_and_out_of_order_results(self):
        exam = Exam.objects.get(pk=self.exam["id"])
        url = f"/api/v1/my/exams/{exam.pk}"
        ExamProblem.objects.filter(exam=exam, problem=self.problem1).update(score=100)
        for seq, highest, last in [
            ([60, 80, 50], 80, 50), ([100, 60], 100, 60), ([80, "failed"], 80, 80),
            ([80, 0], 80, 0), ([60, "judging"], 60, 60), ([120], 100, 100),
        ]:
            exam.submissions.all().delete()
            rows = [Submission.objects.create(exam=exam, problem=self.problem1, student=self.student)
                    for _ in seq]
            for row, value in reversed(list(zip(rows, seq))):
                if isinstance(value, int):
                    row.status, row.score = "judged", value
                    row.verdict = "compile_error" if not value else "partial"
                    row.judged_at = timezone.now()
                else:
                    row.status = value
                    if value == "failed":
                        row.verdict = "system_error"
                row.save()
            for mode, expected in [("highest", highest), ("last", last)]:
                with self.subTest(seq=seq, mode=mode):
                    Exam.objects.filter(pk=exam.pk).update(scoring_mode=mode)
                    detail = self.client.get(url).json()["problems"][0]["progress"]
                    summary = self.client.get(url + "/submissions?summary=1").json()
                    self.assertEqual(detail["score"], expected)
                    self.assertEqual(summary["answers"][str(self.problem1.pk)], detail)
                    self.assertEqual(self.client.get("/api/v1/my/exams").json()["exams"][0]["myBestScore"], expected)
                    self.auth()
                    staff = self.client.get(f"/api/v1/exams/{exam.pk}/submissions").json()["submissions"]
                    self.auth(self.student_token)
                    self.assertEqual({s["countedScore"] for s in staff}, {expected})

    @override_settings(JUDGE_ENQUEUE_ENABLED=True)
    @patch("judge.tasks.judge_submission.delay", side_effect=RuntimeError("unavailable"))
    def test_queue_failure_refunds_only_pending_attempt(self, enqueue):
        url = self.draft_url.replace("/draft", "/submissions")
        body = {"code": "print(42)", "requestId": "queue-test"}
        with self.captureOnCommitCallbacks(execute=True):
            first = self.client.post(url, body, format="json").json()
            second = self.client.post(url, body, format="json").json()
        enqueue.assert_called_once()
        self.assertEqual(first["submission"]["id"], second["submission"]["id"])
        self.assertEqual(Submission.objects.get().status, "failed")
        self.assertEqual(self.client.post(url, body, format="json").json()["used"], 0)

    def test_position_preview_and_personal_finish(self):
        url = f"/api/v1/my/exams/{self.exam['id']}"
        position = {"problemId": self.problem1.id, "path": "main.py"}
        self.assertEqual(self.client.patch(url, position, format="json").status_code, 200)
        self.assertEqual(self.client.get(url).json()["position"]["path"], "main.py")
        self.client.put(self.draft_url, {"code": "mine", "version": 0}, format="json")
        preview = self.client.get(url + "/submissions?summary=preview").json()
        self.assertTrue(preview["answers"][str(self.problem1.id)]["changed"])
        self.assertFalse(preview["submissions"])
        self.assertEqual(self.client.post(url + "/finish").status_code, 200)
        self.assertEqual(self.client.patch(url, position, format="json").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/agent/sessions", {
            "examId": self.exam["id"], "problemId": self.problem1.id}, format="json").status_code, 403)
        self.assertFalse(Submission.objects.exists())
        self.auth(self.login(self.other_student.username))
        other = self.client.get(url).json()
        self.assertEqual(other["status"], "ongoing")
        self.assertIsNone(other["position"])

    def test_scoring_mode_last_uses_latest_valid_submission(self):
        ExamProblem.objects.filter(exam_id=self.exam["id"], problem=self.problem1).update(score=100)
        from .models import Submission
        Submission.objects.create(
            exam_id=self.exam["id"], problem=self.problem1, student=self.student,
            code="a", status=Submission.STATUS_JUDGED, score=80,
        )
        Submission.objects.create(
            exam_id=self.exam["id"], problem=self.problem1, student=self.student,
            code="b", status=Submission.STATUS_JUDGED, score=50,
        )
        self.auth()
        exam = self.client.get(f"/api/v1/exams/{self.exam['id']}").json()
        self.assertEqual(exam["scoringMode"], "highest")
        self.auth(self.student_token)
        self.assertEqual(
            self.client.get("/api/v1/my/exams").json()["exams"][0]["myBestScore"], 80
        )
        # 使用最后一次有效提交计分的考试，聚合结果为 50。
        self.auth()
        last_exam = self.create_exam(title="最后一次计分", scoringMode="last")
        self.assemble(last_exam["id"])
        Submission.objects.create(
            exam_id=last_exam["id"], problem=self.problem1, student=self.student,
            code="a", status=Submission.STATUS_JUDGED, score=80,
        )
        Submission.objects.create(
            exam_id=last_exam["id"], problem=self.problem1, student=self.student,
            code="b", status=Submission.STATUS_JUDGED, score=50,
        )
        self.auth(self.student_token)
        rows = self.client.get("/api/v1/my/exams").json()["exams"]
        row = next(item for item in rows if item["title"] == "最后一次计分")
        self.assertEqual(row["myBestScore"], 50)
