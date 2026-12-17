"""只读盘点题包迁移范围，不读取考生代码、附件内容或密钥。"""
import json

from django.core.management.base import BaseCommand
from django.db.models import Count

from exam.controllers import _student_status
from exam.models import Exam, ExamProblem, ProjectWorkspace, Submission
from problem.models import Problem


class Command(BaseCommand):
    help = "按工程题统计试卷状态、工作区和已判提交，不修改数据"

    def handle(self, *args, **options):
        problems = Problem.objects.filter(type=Problem.TYPE_ENGINEERING).values(
            "id", "judge_profile", "project_bundle__id", "project_bundle__preparation_status")
        for problem in problems.order_by("id").iterator():
            pk = problem["id"]
            scopes = {Exam.STATUS_DRAFT: 0, Exam.STATUS_ARCHIVED: 0, "ongoing": 0, "finished": 0, "upcoming": 0}
            for row in ExamProblem.objects.filter(problem_id=pk).select_related("exam"):
                exam = row.exam
                scopes[_student_status(exam) if exam.status == Exam.STATUS_PUBLISHED else exam.status] += 1
            submissions = Submission.objects.filter(problem_id=pk).values("status").annotate(total=Count("pk"))
            self.stdout.write(json.dumps({
                "problem": pk, "kind": "bundle" if problem["project_bundle__id"] else problem["judge_profile"] or "legacy",
                "preparation": problem["project_bundle__preparation_status"], "exams": scopes,
                "workspaces": ProjectWorkspace.objects.filter(problem_id=pk).count(),
                "submissions": {row["status"]: row["total"] for row in submissions},
            }, ensure_ascii=False))
