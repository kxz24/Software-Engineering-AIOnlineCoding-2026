"""考试业务的底层操作：创建 / 组卷 / 名单 / 发布 / 提交。"""

import hashlib
import json
import logging
from uuid import uuid4

from django.conf import settings
from django.db import connection, transaction
from django.db.models import F
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

from problem.project_package import bundle_options
from judge.languages import normalize_language
from problem.models import Problem
from user.controllers import record_audit
from user.models import ClassMember, CourseClass, User

from .models import (
    Exam, ExamCandidate, ExamCompletion, ExamDraft, ExamPosition, ExamProblem,
    Submission,
)

logger = logging.getLogger(__name__)


def _enqueue_judge(submission_id):
    """入队失败时只退还尚未被判题进程领取的提交。"""
    if not getattr(settings, "JUDGE_ENQUEUE_ENABLED", True):
        return
    try:
        from judge.tasks import judge_submission

        judge_submission.delay(submission_id)
    except Exception:
        logger.exception("判题任务入队失败 submission=%s", submission_id)
        Submission.objects.filter(pk=submission_id, status=Submission.STATUS_PENDING).update(
            status=Submission.STATUS_FAILED, verdict=Submission.VERDICT_SYSTEM_ERROR,
            judge_error="判题服务暂时不可用", judged_at=timezone.now(), needs_review=True)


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
    """考试名单以发布时快照为准；未冻结的旧数据兼容课程成员 / 原名单。"""
    if user.role != User.ROLE_STUDENT:
        return False
    if exam.course_class_id is not None \
            and exam.course_class.status != exam.course_class.STATUS_APPROVED:
        return False
    if exam.roster_frozen_at is not None:
        return exam.exam_candidates.filter(student=user).exists()
    if exam.course_class_id is not None:
        return exam.course_class.members.filter(id=user.id).exists()
    if open_to_all(exam):
        return True
    return exam.exam_candidates.filter(student=user).exists()


def is_finished(exam, student):
    """学生是否已经主动结束考试。"""
    return ExamCompletion.objects.filter(exam=exam, student=student).exists()


def lock_exam(pk):
    # SQLite 忽略行锁，先取得写锁再读次数，避免读事务并发升级。
    if connection.vendor == "sqlite":
        Exam.objects.filter(pk=pk).update(status=F("status"))
    return Exam.objects.select_for_update().get(pk=pk)


@transaction.atomic
def finish_exam(student, exam):
    exam = lock_exam(exam.pk)
    previous = ExamCompletion.objects.filter(exam=exam, student=student).first()
    if previous:
        return previous, 200, True
    if exam.status != Exam.STATUS_PUBLISHED:
        return "考试未发布或已归档", 403, False
    if not is_candidate(exam, student):
        return "不在本场考试的名单中", 403, False
    phase = _student_status(exam)
    if phase == "upcoming":
        return "考试尚未开始", 400, False
    if phase == "finished":
        return "考试已结束", 400, False
    completion, created = ExamCompletion.objects.get_or_create(exam=exam, student=student)
    if created:
        from agent.models import AgentHarnessJob
        AgentHarnessJob.objects.filter(
            session__exam=exam,
            session__student=student,
            status__in=(AgentHarnessJob.STATUS_QUEUED, AgentHarnessJob.STATUS_RUNNING),
        ).update(
            status=AgentHarnessJob.STATUS_CANCELLED,
            result="考试已结束，任务已停止。",
        )
        record_audit(student, "exam.finish", f"{exam.id} {exam.title}")
    return completion, 200, True


# ---------------------------------------------------------------------------
# 教师侧：增删改查与状态流转
# ---------------------------------------------------------------------------

def can_manage_exam(user, exam):
    """教师只能管理自己创建或自己课程下的考试；管理员不受限。"""
    if user is None:
        return False
    if user.role == User.ROLE_ADMIN:
        return True
    if user.role != User.ROLE_TEACHER:
        return False
    if exam.created_by_id == user.id:
        return True
    return bool(exam.course_class_id and exam.course_class.owner_id == user.id)


def list_exams(status=None, user=None):
    exams = Exam.objects.all()
    if user is not None and user.role == User.ROLE_TEACHER:
        exams = exams.filter(
            Q(created_by=user) | Q(course_class__owner=user)
        ).distinct()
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
    problem_query = Problem.objects.filter(id__in=problem_ids)
    if user.role != User.ROLE_ADMIN:
        problem_query = problem_query.filter(created_by=user)
    problems = {p.id: p for p in problem_query}
    missing = [pid for pid in problem_ids if pid not in problems]
    if missing:
        return f"题目不存在：{missing}", False

    if any(p.type == Problem.TYPE_ENGINEERING and not hasattr(p, "project_bundle")
           for p in problems.values()):
        return "工程题须先导入工程题 ZIP", False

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
    for item in exam.exam_problems.select_related("problem", "problem__project_bundle"):
        bundle = getattr(item.problem, "project_bundle", None)
        if item.problem.type == Problem.TYPE_ENGINEERING and bundle is None:
            return f"工程题「{item.problem.title}」请重新导入工程题 ZIP", False
        if bundle is not None and bundle.preparation_status != "ready":
            return f"工程题「{item.problem.title}」的环境尚未自检通过", False
    if exam.course_class_id is not None:
        if exam.course_class.status != exam.course_class.STATUS_APPROVED:
            return "课程尚未通过管理员审批，不能发布", False
        if not exam.course_class.memberships.exists():
            return "课程暂无学生，不能发布", False
    elif not open_to_all(exam) and not exam.exam_candidates.exists():
        return "考生名单为空", False

    with transaction.atomic():
        if exam.course_class_id is not None:
            students = list(exam.course_class.members.all())
            exam.exam_candidates.all().delete()
            ExamCandidate.objects.bulk_create([
                ExamCandidate(exam=exam, student=student) for student in students
            ])
            exam.roster_frozen_at = timezone.now()
        elif not open_to_all(exam):
            exam.roster_frozen_at = exam.roster_frozen_at or timezone.now()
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
    exam.roster_frozen_at = None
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


def _effective_submissions(query):
    return query.exclude(status=Submission.STATUS_FAILED).exclude(verdict=Submission.VERDICT_SYSTEM_ERROR)


def _apply_submission(entry, mode, maximum, row):
    if row.status == Submission.STATUS_FAILED or row.verdict == Submission.VERDICT_SYSTEM_ERROR:
        entry["state"] = "failed"
        return
    entry["used"] += 1
    entry["state"] = "submitted"
    if row.status != Submission.STATUS_JUDGED:
        entry["pending"] = True
        return
    score = min(row.score, maximum)
    if mode == Exam.SCORING_LAST or entry["score"] is None or score >= entry["score"]:
        entry.update(score=score, passed=row.passed_count, total=row.total_count,
                     verdict=row.verdict, needsReview=row.needs_review)


def _answer_progress(mine, exams, items):
    progress = {
        (exam.pk, pid): {"used": 0, "score": None, "state": "unsubmitted"}
        for exam in exams for pid, _ in items[exam.pk]
    }
    modes = {exam.pk: exam.scoring_mode for exam in exams}
    limits = {(eid, pid): cap for eid, pairs in items.items() for pid, cap in pairs}
    rows = mine.order_by("created", "id").only(
        "exam_id", "problem_id", "status", "score", "verdict", "passed_count", "total_count", "needs_review"
    )
    for row in rows:
        key = (row.exam_id, row.problem_id)
        if key in progress:
            _apply_submission(progress[key], modes[row.exam_id], limits[key], row)

    for exam in exams:
        for pid, maximum in items[exam.pk]:
            key = (exam.pk, pid)
            entry = progress[key]
            if entry.pop("pending", False):
                entry["state"] = "judging"
            elif entry["state"] == "failed":
                continue
            elif entry.get("needsReview"):
                entry["state"] = "review"
            elif (entry["score"] == maximum and entry.get("verdict") in ("", Submission.VERDICT_ACCEPTED)
                  and entry["passed"] == entry["total"]):
                entry["state"] = "full"
            elif entry["used"]:
                entry["state"] = "exhausted" if entry["used"] >= exam.submit_limit else "submitted"
    return progress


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
        attempts = _exam_counts(_effective_submissions(mine))
        items = {pk: [] for pk in ids}
        for pk, problem_id, score in problems.values_list("exam_id", "problem_id", "score"):
            items[pk].append((problem_id, score))
        progress = _answer_progress(mine, exams, items)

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
        elif exam.roster_frozen_at is not None:
            count = candidates.get(pk, 0)
        elif exam.course_class_id:
            count = sizes.get(exam.course_class_id, 0)
        else:
            count = candidates[pk]
        problem_count = problem_counts.get(pk, 0) if student is None else len(items[pk])
        row = _summary_fields(exam, now, count, is_open, problem_count, totals.get(pk, 0))
        if reviewer is not None:
            row["canReview"] = (
                reviewer.role == User.ROLE_TEACHER and exam.created_by_id == reviewer.pk
            )
        if student is not None:
            row["mySubmissions"] = attempts.get(pk, 0)
            answers = [progress[pk, pid] for pid, _ in items[pk]]
            row["myBestScore"] = sum(answer["score"] or 0 for answer in answers)
            row["maxScore"] = sum(score for _, score in items[pk])
            row["studentFinished"] = bool(getattr(exam, "student_finished", False))
            if row["studentFinished"]:
                row["studentStatus"] = "finished"
            if row["studentStatus"] != "upcoming":
                row["answerStates"] = [answer["state"] for answer in answers]
        result.append(row)
    return result


def exam_summary(exam, now=None):
    is_open = open_to_all(exam)
    if exam.roster_frozen_at is not None:
        count = exam.exam_candidates.count()
    elif exam.course_class_id:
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
        "scoringMode": exam.scoring_mode,
        "problemCount": problem_count,
        "candidateCount": candidate_count,
        "openToAll": is_open,
        "classId": exam.course_class_id,
        "className": exam.course_class.name if exam.course_class_id else "",
        "submissionCount": submission_count,
        "updated": _iso(exam.updated),
    }


def exam_detail(exam, reviewer=None):
    """管理端详情：含组卷与名单"""
    detail = exam_summary(exam)
    if reviewer is not None:
        detail["canReview"] = (
            reviewer.role == User.ROLE_TEACHER and exam.created_by_id == reviewer.pk
        )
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
            list(exam.exam_candidates.values_list("student__username", flat=True))
            if exam.roster_frozen_at is not None or not exam.course_class_id
            else list(exam.course_class.members.values_list("username", flat=True))
        ),
    })
    return detail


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
        "bundleOptions": bundle_options(problem.project_bundle) if hasattr(problem, "project_bundle") else None,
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
    frozen_mine = ExamCandidate.objects.filter(exam_id=OuterRef("pk"), student=student)
    enrolled = ClassMember.objects.filter(
        course_class_id=OuterRef("course_class_id"),
        student=student,
        course_class__status=CourseClass.STATUS_APPROVED,
    )
    exams = (
        Exam.objects.exclude(status=Exam.STATUS_DRAFT)
        .annotate(student_finished=Exists(
            ExamCompletion.objects.filter(exam_id=OuterRef("pk"), student=student)
        ))
        .filter(Q(course_class__isnull=True) | Q(course_class__status=CourseClass.STATUS_APPROVED))
        .filter(
            (Q(roster_frozen_at__isnull=False) & Exists(frozen_mine))
            | (Q(roster_frozen_at__isnull=True, course_class__isnull=False) & Exists(enrolled))
            | (Q(roster_frozen_at__isnull=True, course_class__isnull=True) &
               (~Exists(candidates) | Exists(frozen_mine)))
        )
    )
    return exam_summaries(exams, student=student)


def student_exam_detail(student, exam):
    """学生视角的考试详情；不可见时返回 (reason, False)。"""
    if exam.status == Exam.STATUS_DRAFT:
        return "考试不存在", False
    if not is_candidate(exam, student):
        return "不在本场考试的名单中", False

    completion = ExamCompletion.objects.filter(exam=exam, student=student).first()
    items = list(exam.exam_problems.select_related("problem")
                 .defer("problem__project_starter", "problem__project_template", "problem__project_public", "problem__project_hidden")
                 .annotate(has_starter=Exists(Problem.objects.filter(
                     pk=OuterRef("problem_id"), project_starter__isnull=False
                 ))))
    phase = "finished" if completion is not None else _student_status(exam)
    progress = _answer_progress(
        exam.submissions.filter(student=student), [exam],
        {exam.pk: [(item.problem_id, item.score) for item in items]},
    )
    if phase == "ongoing":
        problems = []
        for item in items:
            answer = progress[exam.pk, item.problem_id]
            problems.append({**_problem_for_student(item, answer["score"] or 0), "progress": answer})
    elif phase == "finished":
        # 考试结束后只返回题目元数据，满足成绩页展示，不再下发题面与代码模板。
        problems = [
            {
                "problemId": item.problem_id,
                "order": item.order,
                "score": item.score,
                "progress": progress[exam.pk, item.problem_id],
                "bestScore": progress[exam.pk, item.problem_id]["score"] or 0,
                "title": item.problem.title,
                "type": item.problem.type,
                "language": item.problem.language,
                "difficulty": item.problem.difficulty,
            }
            for item in items
        ]
    else:
        problems = []
    detail = {
        "id": exam.id,
        "title": exam.title,
        "course": exam.course,
        "description": exam.description,
        "notice": exam.notice,
        "status": phase,
        "startTime": _iso(exam.start_time),
        "endTime": _iso(exam.end_time),
        "durationMinutes": exam.duration_minutes,
        "submitLimit": exam.submit_limit,
        "aiMode": exam.ai_mode,
        "scoringMode": exam.scoring_mode,
        "studentFinished": completion is not None,
        "finishedAt": _iso(completion.finished_at) if completion else None,
        "problemCount": len(items),
        "problemsAvailable": phase == "ongoing",
        "problems": problems,
    }
    detail["serverTime"] = _iso(timezone.now())
    if phase == "ongoing":
        detail["position"] = ExamPosition.objects.filter(exam=exam, student=student).values(
            "problem_id", "path").first()
    if detail["status"] == "upcoming":
        detail["problems"] = []
    return detail, True


def _draft_problem(exam, problem_id):
    problem = Problem.objects.filter(pk=problem_id, problem_exams__exam=exam).first()
    if problem is None:
        return None, "本场考试没有这道题"
    if problem.type != Problem.TYPE_ALGORITHM:
        return None, "工程题请使用工作区保存"
    return problem, None


def exam_draft_payload(draft):
    if draft is None:
        return None
    return {
        "problemId": draft.problem_id,
        "code": draft.code,
        "language": draft.language,
        "version": draft.version,
        "updated": _iso(draft.updated),
    }


def list_exam_drafts(exam, student):
    return [
        exam_draft_payload(item)
        for item in ExamDraft.objects.filter(exam=exam, student=student)
        .order_by("problem_id")
    ]


def get_exam_draft(exam, student, problem_id):
    return ExamDraft.objects.filter(
        exam=exam, student=student, problem_id=problem_id
    ).first()


def save_exam_draft(student, exam, problem_id, code, language, version):
    """保存服务端草稿；version 不匹配时返回冲突和服务器当前版本。"""
    problem, error = _draft_problem(exam, problem_id)
    if error:
        return error, 400, False
    code = str(code or "")
    if len(code.encode("utf-8")) > 200_000:
        return "代码过长（上限 200 KB）", 400, False
    try:
        version = int(version)
    except (TypeError, ValueError):
        return "version 必须是整数", 400, False
    normalized = normalize_language(str(language or ""), problem.language) or problem.language
    with transaction.atomic():
        exam = lock_exam(exam.pk)
        if is_finished(exam, student) or _student_status(exam) != "ongoing" or exam.status != Exam.STATUS_PUBLISHED:
            return "考试已结束", 403, False
        draft = ExamDraft.objects.select_for_update().filter(
            exam=exam, student=student, problem_id=problem_id
        ).first()
        current_version = draft.version if draft else 0
        if version != current_version:
            return {
                "message": "草稿已在其他设备更新",
                "draft": exam_draft_payload(draft),
            }, 409, False
        if draft is None:
            draft = ExamDraft.objects.create(
                exam=exam, student=student, problem=problem,
                code=code, language=normalized, version=1,
            )
        else:
            draft.code = code
            draft.language = normalized
            draft.version = current_version + 1
            draft.save(update_fields=["code", "language", "version", "updated"])
    return exam_draft_payload(draft), 200, True


def submission_count(exam, problem_id, student):
    """有效提交次数；判题系统异常不计入，避免服务器故障消耗学生机会。"""
    return _effective_submissions(
        Submission.objects.filter(exam=exam, problem_id=problem_id, student=student)
    ).count()


def create_submission(student, exam, problem_id, code, language, request_id=None, project=None):
    """
    学生提交代码：校验后落库，并交给 Celery 异步判题。

    request_id 用于网络重试幂等；同一学生同一题同一请求编号只生成一条提交。
    返回 (submission, True) 或 (reason, http_status, False)。
    """
    request_id = str(request_id or "").strip()
    if len(request_id) > 64:
        return "requestId 过长", 400, False
    if not request_id:
        request_id = uuid4().hex
    digest = hashlib.sha256()
    if project is not None:
        digest.update(b"project\0")
        digest.update(json.dumps({k: v for k, v in project.items() if k != "requestId"},
                                 sort_keys=True, ensure_ascii=False).encode())
    else:
        digest.update(b"code\0")
        digest.update(code.encode("utf-8"))
    digest.update(b"\0")
    digest.update(str(language or "").encode("utf-8"))
    request_hash = digest.hexdigest()
    with transaction.atomic():
        # 锁住考试行，避免并发提交同时通过「次数上限」检查
        locked_exam = lock_exam(exam.pk)
        now = timezone.now()
        # 幂等重试：在检查时间 / 次数前先返回原提交，避免重复扣次数。
        existing = Submission.objects.filter(
            student=student,
            exam=locked_exam,
            problem_id=problem_id,
            request_id=request_id,
        ).first()
        if existing is not None:
            if (existing.request_hash != request_hash and
                    (existing.request_hash or project is not None or existing.code != code
                     or (language and existing.language != language))):
                return "同一请求编号对应的提交内容不一致，请重新确认提交", 409, False
            return existing, 200, True
        if ExamCompletion.objects.filter(exam=locked_exam, student=student).exists():
            return "考试已结束，不能再提交", 400, False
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

        bundle = getattr(item.problem, "project_bundle", None)
        if bundle is not None and bundle.preparation_status != "ready":
            return "此工程题运行环境尚未准备完成", 400, False
        if item.problem.type == Problem.TYPE_ENGINEERING and bundle is None:
            return "请联系教师重新导入工程题 ZIP", 400, False

        if bundle is not None and project is not None:
            from .project_workspace import bundle_files, WorkspaceConflict
            try:
                files = bundle_files(locked_exam, item.problem, student, project)
            except WorkspaceConflict as exc:
                return str(exc), 409, False
            except ValueError as exc:
                return str(exc), 400, False
            code = json.dumps({"files": files}, ensure_ascii=False, sort_keys=True)
            if len(code.encode()) > 200_000:
                return "代码过长（上限 200 KB）", 400, False
        submission = Submission.objects.create(
            exam=locked_exam, problem=item.problem, student=student,
            code=code, language=language or item.problem.language,
            request_id=request_id, request_hash=request_hash,
        )
        # 事务提交后再入队，避免 worker 读到尚未可见的记录
        transaction.on_commit(
            lambda sid=submission.id: _enqueue_judge(sid)
        )

    submission.refresh_from_db(fields=["status"])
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
        brief["requestId"] = submission.request_id
        brief["code"] = submission.code
    return brief


def exam_submissions(exam, problem_id=None):
    """管理端：本场考试的提交记录（默认不含代码正文，前端点开再看）"""
    queryset = exam.submissions.select_related("student", "problem", "project").defer("project__archive")
    if problem_id:
        queryset = queryset.filter(problem_id=problem_id)
    limits = dict(exam.exam_problems.values_list("problem_id", "score"))
    totals = {}
    rows = list(queryset.order_by("created", "id"))
    for row in rows:
        entry = totals.setdefault((row.student_id, row.problem_id), {"used": 0, "score": None})
        row.score = min(row.score, limits.get(row.problem_id, row.score))
        _apply_submission(entry, exam.scoring_mode, limits.get(row.problem_id, row.score), row)
    return [dict(_submission_brief(row), countedScore=totals[row.student_id, row.problem_id]["score"])
            for row in reversed(rows)]


def answer_status(student, exam, preview=False):
    mine = exam.submissions.filter(student=student)
    items = list(exam.exam_problems.values_list("problem_id", "score"))
    progress = _answer_progress(mine, [exam], {exam.pk: items})
    answers = {pid: progress[exam.pk, pid] for pid, _ in items}
    finished = is_finished(exam, student)
    phase = "finished" if finished or exam.status != Exam.STATUS_PUBLISHED else _student_status(exam)
    if preview and phase == "ongoing":
        from agent.models import WorkspaceFile
        latest = {}
        for row in _effective_submissions(mine).order_by("created", "id").only("problem_id", "code"):
            latest[row.problem_id] = row.code
        for draft in ExamDraft.objects.filter(exam=exam, student=student):
            if draft.problem_id in answers:
                answers[draft.problem_id]["changed"] = latest.get(draft.problem_id, draft.problem.starter_code) != draft.code
        for item in exam.exam_problems.filter(problem__type=Problem.TYPE_ENGINEERING).select_related("problem__project_bundle"):
            pid = item.problem_id
            bundle = getattr(item.problem, "project_bundle", None)
            if bundle is None:
                continue
            prefix = f"p{pid}/"
            files = {path[len(prefix):]: text for path, text in WorkspaceFile.objects.filter(
                exam=exam, student=student, problem_id=pid, path__startswith=prefix).values_list("path", "content")}
            if files:
                try:
                    submitted = json.loads(latest.get(pid, "{}")).get("files", {})
                    answers[pid]["changed"] = files != {**bundle.public_files, **submitted}
                except (ValueError, TypeError, AttributeError):
                    answers[pid]["changed"] = True
    return {"answers": answers, "status": phase, "studentFinished": finished,
            "serverTime": _iso(timezone.now()), "endTime": _iso(exam.end_time), "submitLimit": exam.submit_limit}


def my_submissions(student, exam, compact=False, problem_id=None):
    """学生侧：我在本场考试的提交记录（含代码正文）"""
    rows = exam.submissions.filter(student=student).select_related("student", "problem", "project").defer("project__archive")
    if problem_id:
        rows = rows.filter(problem_id=problem_id)
    if compact:
        rows = rows.defer("code")
    limits = dict(exam.exam_problems.values_list("problem_id", "score"))
    return [
        dict(_submission_brief(s, with_code=not compact), requestId=s.request_id,
             score=min(s.score, limits.get(s.problem_id, s.score)))
        for s in rows
    ]
