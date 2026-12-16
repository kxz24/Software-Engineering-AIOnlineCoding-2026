"""考试业务的底层操作：创建 / 组卷 / 名单 / 发布 / 提交。"""

import logging

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Exists, Max, OuterRef, Q
from django.utils import timezone

from problem.models import Problem
from user.controllers import record_audit
from user.models import ClassMember, CourseClass, User

from .models import Exam, ExamCandidate, ExamProblem, ProjectSubmission, Submission

logger = logging.getLogger(__name__)


def _enqueue_judge(submission_id):
    """把提交交给 Celery；Redis 不可用时保持 pending，由 judge_requeue 兜底。"""
    if not getattr(settings, "JUDGE_ENQUEUE_ENABLED", True):
        return
    try:
        from judge.tasks import judge_submission

        judge_submission.delay(submission_id)
    except Exception:  # noqa: BLE001 - 入队失败不能影响提交本身
        logger.exception("判题任务入队失败 submission=%s", submission_id)


def _to_bool(value):
    return str(value).lower() in ("1", "true", "yes")


def _iso(value):
    """datetime → ISO 字符串（None 保持为 None）"""
    return value.isoformat() if value else None


def _student_status(exam, now=None):
    """按当前时间推导学生侧状态：upcoming / ongoing / finished"""
    now = now or timezone.now()
    if not exam.start_time or not exam.end_time:
        return "upcoming"
    if now < exam.start_time:
        return "upcoming"
    if now <= exam.end_time:
        return "ongoing"
    return "finished"


def class_member_count(course_class):
    return course_class.memberships.count() if course_class else 0


def open_to_all(exam):
    """未绑定课程且名单为空时，表示全体学生可参加（兼容旧考试）。"""
    return exam.course_class_id is None and not exam.exam_candidates.exists()


def is_candidate(exam, user):
    """绑定课程时以课程成员为准；旧考试继续使用考生名单。"""
    if user.role != User.ROLE_STUDENT:
        return False
    if exam.course_class_id is not None:
        if exam.course_class.status != exam.course_class.STATUS_APPROVED:
            return False
        return exam.course_class.members.filter(id=user.id).exists()
    if open_to_all(exam):
        return True
    return exam.exam_candidates.filter(student=user).exists()


# ---------------------------------------------------------------------------
# 教师侧：增删改查与状态流转
# ---------------------------------------------------------------------------

def list_exams(status=None):
    exams = Exam.objects.all()
    if status:
        exams = exams.filter(status=status)
    return exams


def get_exam(exam_id):
    exam = Exam.objects.filter(id=exam_id).first()
    return (exam, True) if exam else ("考试不存在", False)


def create_exam(user, fields):
    exam = Exam.objects.create(title=fields["title"], created_by=user, **{
        key: value for key, value in fields.items() if key != "title"
    })
    record_audit(user, "exam.create", f"{exam.id} {exam.title}")
    return exam, True


def update_exam(user, exam, fields):
    for key, value in fields.items():
        setattr(exam, key, value)
    exam.save()
    record_audit(user, "exam.update", f"{exam.id} {exam.title}")
    return exam, True


def set_exam_problems(user, exam, items):
    """整体替换组卷列表；items 形如 [{problemId, score}]，顺序即题序。"""
    problem_ids = [item["problemId"] for item in items]
    if len(problem_ids) != len(set(problem_ids)):
        return "题目重复", False
    problems = {
        p.id: p for p in Problem.objects.filter(id__in=problem_ids)
    }
    missing = [pid for pid in problem_ids if pid not in problems]
    if missing:
        return f"题目不存在：{missing}", False

    exam.exam_problems.all().delete()
    ExamProblem.objects.bulk_create([
        ExamProblem(exam=exam, problem=problems[item["problemId"]], order=index,
                    score=item.get("score", 100))
        for index, item in enumerate(items)
    ])
    record_audit(user, "exam.problems", f"{exam.id} 共 {len(items)} 题")
    return True, True


def set_candidates(user, exam, usernames):
    """整体替换考生名单；绑定课程的考试不能单独修改名单。"""
    if exam.course_class_id is not None:
        return "该考试按课程获取考生，不能单独修改名单", False
    students = User.objects.filter(username__in=usernames, role=User.ROLE_STUDENT)
    found = {s.username for s in students}
    missing = [name for name in usernames if name not in found]
    if missing:
        return f"以下账号不存在或不是学生：{missing}", False

    exam.exam_candidates.all().delete()
    ExamCandidate.objects.bulk_create([
        ExamCandidate(exam=exam, student=student) for student in students
    ])
    record_audit(user, "exam.candidates", f"{exam.id} 名单 {len(usernames)} 人")
    return True, True


def publish_exam(user, exam):
    """发布前校验时间、题目与名单完整性（SRS 3.3.2-4）。"""
    if exam.status == Exam.STATUS_PUBLISHED:
        return "考试已发布", False
    if exam.status == Exam.STATUS_ARCHIVED:
        return "已归档的考试不能发布", False
    if not exam.start_time or not exam.end_time:
        return "请先设置开始与结束时间", False
    if exam.end_time <= exam.start_time:
        return "结束时间必须晚于开始时间", False
    if not exam.exam_problems.exists():
        return "请先从题库选题组卷", False
    for item in exam.exam_problems.select_related("problem"):
        bundle = getattr(item.problem, "project_bundle", None)
        if bundle is not None and bundle.preparation_status != "ready":
            return f"工程题「{item.problem.title}」的环境尚未自检通过", False
    if exam.course_class_id is not None:
        if exam.course_class.status != exam.course_class.STATUS_APPROVED:
            return "课程尚未通过管理员审批，不能发布", False
        if not exam.course_class.memberships.exists():
            return "课程暂无学生，不能发布", False
    elif not open_to_all(exam) and not exam.exam_candidates.exists():
        return "考生名单为空", False

    exam.status = Exam.STATUS_PUBLISHED
    exam.save()
    record_audit(user, "exam.publish", f"{exam.id} {exam.title}")
    return True, True


def withdraw_exam(user, exam):
    """撤回发布：仅开始前允许，撤回后回到草稿可继续编辑。"""
    if exam.status != Exam.STATUS_PUBLISHED:
        return "只有已发布的考试可以撤回", False
    if exam.start_time and timezone.now() >= exam.start_time:
        return "考试已开始，配置已冻结", False

    exam.status = Exam.STATUS_DRAFT
    exam.save()
    record_audit(user, "exam.withdraw", f"{exam.id} {exam.title}")
    return True, True


def archive_exam(user, exam):
    """归档：考试结束后才能归档。"""
    if exam.status != Exam.STATUS_PUBLISHED:
        return "只有已发布的考试可以归档", False
    if not exam.end_time or timezone.now() < exam.end_time:
        return "考试尚未结束，不能归档", False

    exam.status = Exam.STATUS_ARCHIVED
    exam.save()
    record_audit(user, "exam.archive", f"{exam.id} {exam.title}")
    return True, True


def delete_exam(user, exam):
    if exam.status != Exam.STATUS_DRAFT:
        return "只有草稿可以删除，已发布的考试请先撤回", False
    title = exam.title
    exam.delete()
    record_audit(user, "exam.delete", f"{exam.title}")
    return True, True


# ---------------------------------------------------------------------------
# 序列化
# ---------------------------------------------------------------------------

def _exam_counts(query):
    # 分别聚合，避免同时连接考生、题目和提交记录造成行数相乘。
    return dict(query.order_by().values("exam_id").annotate(total=Count("pk"))
                .values_list("exam_id", "total"))


def exam_summaries(query, student=None, reviewer=None):
    exams = list(query.select_related("course_class"))
    if not exams:
        return []
    ids = [exam.pk for exam in exams]
    class_ids = {exam.course_class_id for exam in exams if exam.course_class_id}
    sizes = dict(ClassMember.objects.filter(course_class_id__in=class_ids).order_by()
                 .values("course_class_id").annotate(total=Count("pk"))
                 .values_list("course_class_id", "total"))
    candidates = _exam_counts(ExamCandidate.objects.filter(exam_id__in=ids))
    submissions = Submission.objects.filter(exam_id__in=ids)
    totals = _exam_counts(submissions)
    problems = ExamProblem.objects.filter(exam_id__in=ids)
    if student is None:
        problem_counts = _exam_counts(problems)
    else:
        mine = submissions.filter(student=student)
        attempts = _exam_counts(mine)
        best = {(exam_id, problem_id): score for exam_id, problem_id, score in
                mine.filter(status=Submission.STATUS_JUDGED).order_by()
                .values("exam_id", "problem_id").annotate(best=Max("score"))
                .values_list("exam_id", "problem_id", "best")}
        items = {pk: [] for pk in ids}
        for pk, problem_id, score in problems.values_list("exam_id", "problem_id", "score"):
            items[pk].append((problem_id, score))

    now = timezone.now()
    all_students = None
    result = []
    for exam in exams:
        pk = exam.pk
        is_open = exam.course_class_id is None and pk not in candidates
        if is_open:
            if all_students is None:
                all_students = User.objects.filter(role=User.ROLE_STUDENT).count()
            count = all_students
        elif exam.course_class_id:
            count = sizes.get(exam.course_class_id, 0)
        else:
            count = candidates[pk]
        problem_count = problem_counts.get(pk, 0) if student is None else len(items[pk])
        row = _summary_fields(exam, now, count, is_open, problem_count, totals.get(pk, 0))
        if reviewer is not None:
            row["canReview"] = reviewer.role == User.ROLE_TEACHER and exam.created_by_id == reviewer.pk
        if student is not None:
            row["mySubmissions"] = attempts.get(pk, 0)
            row["myBestScore"] = sum(best.get((pk, pid), 0) for pid, _ in items[pk])
            row["maxScore"] = sum(score for _, score in items[pk])
        result.append(row)
    return result


def exam_summary(exam, now=None):
    is_open = open_to_all(exam)
    if exam.course_class_id:
        count = class_member_count(exam.course_class)
    elif is_open:
        count = User.objects.filter(role=User.ROLE_STUDENT).count()
    else:
        count = exam.exam_candidates.count()
    return _summary_fields(exam, now, count, is_open, exam.exam_problems.count(), exam.submissions.count())


def _summary_fields(exam, now, candidate_count, is_open, problem_count, submission_count):
    student_status = _student_status(exam, now)
    return {
        "id": exam.id,
        "title": exam.title,
        "course": exam.course,
        "status": exam.status,
        "studentStatus": student_status,
        "startTime": _iso(exam.start_time),
        "endTime": _iso(exam.end_time),
        "durationMinutes": exam.duration_minutes,
        "submitLimit": exam.submit_limit,
        "aiMode": exam.ai_mode,
        "problemCount": problem_count,
        "candidateCount": candidate_count,
        "openToAll": is_open,
        "classId": exam.course_class_id,
        "className": exam.course_class.name if exam.course_class_id else "",
        "submissionCount": submission_count,
        "updated": _iso(exam.updated),
    }


def exam_detail(exam):
    """管理端详情：含组卷与名单"""
    detail = exam_summary(exam)
    detail.update({
        "description": exam.description,
        "notice": exam.notice,
        "createdBy": exam.created_by.username if exam.created_by else "",
        "problems": [
            {
                "problemId": item.problem_id,
                "order": item.order,
                "score": item.score,
                "title": item.problem.title,
                "type": item.problem.type,
                "language": item.problem.language,
                "difficulty": item.problem.difficulty,
                "sampleCount": item.sample_count,
                "hiddenCount": item.hidden_count,
            }
            for item in exam.exam_problems.select_related("problem").only(
                "order", "score", "problem__title", "problem__type",
                "problem__language", "problem__difficulty",
            ).annotate(
                sample_count=Count("problem__samples", filter=Q(problem__samples__is_sample=True)),
                hidden_count=Count("problem__samples", filter=Q(problem__samples__is_sample=False)),
            ).order_by("order", "id")
        ],
        "candidates": (
            list(exam.course_class.members.values_list("username", flat=True))
            if exam.course_class_id
            else list(exam.exam_candidates.values_list("student__username", flat=True))
        ),
    })
    return detail


def _best_scores(exam, student):
    """某学生在每道题上的最高已判分（problem_id -> score）"""
    rows = (
        exam.submissions.filter(student=student, status=Submission.STATUS_JUDGED)
        .values("problem_id")
        .annotate(best=Max("score"))
    )
    return {row["problem_id"]: row["best"] or 0 for row in rows}


def _problem_for_student(item, best_score=0):
    """学生视角的题目：题面、初始代码、样例测试；隐藏测试不下发。"""
    problem = item.problem
    return {
        "problemId": problem.id,
        "order": item.order,
        "score": item.score,
        "bestScore": best_score,
        "title": problem.title,
        "type": problem.type,
        "language": problem.language,
        "difficulty": problem.difficulty,
        "description": problem.description,
        "starterCode": problem.starter_code,
        "judgeProfile": problem.judge_profile,
        "hasStarterArchive": getattr(item, "has_starter", False),
        "publicFiles": problem.project_bundle.public_files if hasattr(problem, "project_bundle") else None,
        "samples": [
            {"name": s.name, "input": s.input_data, "expected": s.expected_output}
            for s in problem.samples.filter(is_sample=True)
        ],
    }


# ---------------------------------------------------------------------------
# 学生侧：考试列表 / 详情 / 提交
# ---------------------------------------------------------------------------

def student_exams(student):
    """课程考试以成员为准，未绑定课程的考试按名单或全员开放。"""
    if student.role != User.ROLE_STUDENT:
        return []
    candidates = ExamCandidate.objects.filter(exam_id=OuterRef("pk"))
    enrolled = ClassMember.objects.filter(course_class_id=OuterRef("course_class_id"), student=student)
    exams = Exam.objects.exclude(status=Exam.STATUS_DRAFT).filter(
        Exists(enrolled) | (Q(course_class__isnull=True) &
                            (~Exists(candidates) | Exists(candidates.filter(student=student))))
    )
    return exam_summaries(exams, student=student)


def student_exam_detail(student, exam):
    """学生视角的考试详情；不可见时返回 (reason, False)。"""
    if exam.status == Exam.STATUS_DRAFT:
        return "考试不存在", False
    if not is_candidate(exam, student):
        return "不在本场考试的名单中", False

    best = _best_scores(exam, student)
    items = list(exam.exam_problems.select_related("problem")
                 .defer("problem__project_starter", "problem__project_template", "problem__project_public", "problem__project_hidden")
                 .annotate(has_starter=Exists(Problem.objects.filter(
                     pk=OuterRef("problem_id"), project_starter__isnull=False
                 ))))
    detail = {
        "id": exam.id,
        "title": exam.title,
        "course": exam.course,
        "description": exam.description,
        "notice": exam.notice,
        "status": _student_status(exam),
        "startTime": _iso(exam.start_time),
        "endTime": _iso(exam.end_time),
        "durationMinutes": exam.duration_minutes,
        "submitLimit": exam.submit_limit,
        "aiMode": exam.ai_mode,
        "problems": [
            _problem_for_student(item, best.get(item.problem_id, 0)) for item in items
        ],
    }
    return detail, True


def submission_count(exam, problem_id, student):
    """某学生某题已用的提交次数"""
    return Submission.objects.filter(
        exam=exam, problem_id=problem_id, student=student
    ).count()


def create_submission(student, exam, problem_id, code, language, archive=None):
    """
    学生提交代码：校验后落库，并交给 Celery 异步判题。

    返回 (submission, True) 或 (reason, http_status, False)。
    """
    now = timezone.now()
    with transaction.atomic():
        # 锁住考试行，避免并发提交同时通过「次数上限」检查
        locked_exam = Exam.objects.select_for_update().get(pk=exam.pk)
        if locked_exam.status != Exam.STATUS_PUBLISHED:
            return "考试未发布或已归档", 403, False
        if locked_exam.start_time and now < locked_exam.start_time:
            return "考试尚未开始", 400, False
        if locked_exam.end_time and now > locked_exam.end_time:
            return "考试已结束，不能再提交", 400, False
        if not is_candidate(locked_exam, student):
            return "不在本场考试的名单中", 403, False

        item = locked_exam.exam_problems.filter(
            problem_id=problem_id
        ).select_related("problem").first()
        if not item:
            return "本场考试没有这道题", 404, False

        used = submission_count(locked_exam, problem_id, student)
        if used >= locked_exam.submit_limit:
            return (
                f"该题提交次数已用完（每题 {locked_exam.submit_limit} 次）",
                400,
                False,
            )

        profile = item.problem.judge_profile if item.problem.type == Problem.TYPE_ENGINEERING else ""
        bundle = getattr(item.problem, "project_bundle", None)
        if bundle is not None and bundle.preparation_status != "ready":
            return "此工程题运行环境尚未准备完成", 400, False
        if item.problem.type == Problem.TYPE_ENGINEERING and bundle is None and (
            profile != Problem.JUDGE_SCRIPT or not item.problem.project_public or not item.problem.project_hidden
        ):
            return "此工程题尚未配置公开和隐藏评分脚本", 400, False
        if (bundle is None and profile == Problem.JUDGE_SCRIPT) != (archive is not None):
            detail = "此题需要上传 ZIP 工程包" if profile else "此题只接受代码文本"
            return detail, 400, False

        submission = Submission.objects.create(
            exam=locked_exam, problem=item.problem, student=student,
            code=code, language=language or item.problem.language,
        )
        if archive is not None:
            ProjectSubmission.objects.create(
                submission=submission, profile=profile, archive=archive,
                public_script=item.problem.project_public, hidden_script=item.problem.project_hidden,
            )
        # 事务提交后再入队，避免 worker 读到尚未可见的记录
        transaction.on_commit(
            lambda sid=submission.id: _enqueue_judge(sid)
        )

    record_audit(student, "submission.create",
                 f"{exam.id}#{problem_id} 第 {used + 1} 次")
    return submission, 200, True


def _submission_brief(submission, with_code=False):
    brief = {
        "id": submission.id,
        "examId": submission.exam_id,
        "problemId": submission.problem_id,
        "problemTitle": submission.problem.title,
        "hasProject": getattr(submission, "project", None) is not None,
        "username": submission.student.username,
        "nickname": submission.student.nickname,
        "language": submission.language,
        "status": submission.status,
        "verdict": submission.verdict,
        "score": submission.score,
        "passedCount": submission.passed_count,
        "totalCount": submission.total_count,
        "needsReview": submission.needs_review,
        "timeMs": submission.time_ms,
        "memoryKb": submission.memory_kb,
        "created": _iso(submission.created),
    }
    if with_code:
        brief["code"] = submission.code
    return brief


def exam_submissions(exam, problem_id=None):
    """管理端：本场考试的提交记录（默认不含代码正文，前端点开再看）"""
    queryset = exam.submissions.select_related("student", "problem", "project").defer("project__archive")
    if problem_id:
        queryset = queryset.filter(problem_id=problem_id)
    return [_submission_brief(s) for s in queryset]


def my_submissions(student, exam):
    """学生侧：我在本场考试的提交记录（含代码正文）"""
    return [
        _submission_brief(s, with_code=True)
        for s in exam.submissions.filter(student=student).select_related("student", "problem", "project").defer("project__archive")
    ]
