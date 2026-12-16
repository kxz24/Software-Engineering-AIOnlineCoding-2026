# -*- coding: utf-8 -*-
"""自由练习的业务逻辑：题目、练习提交与评论区。"""
from django.db.models import Count, Q
from django.utils import timezone

from judge.languages import normalize_language
from problem.models import Problem
from user.controllers import notify_roles, notify_user, record_audit
from user.models import CourseClass, User

from .models import CommentLike, CommentReport, PracticeSubmission, ProblemComment

COMMENT_CONTENT_LIMIT = 2000
COMMENT_CODE_LIMIT = 20000
CODE_LIMIT = 200_000
REPORT_DETAIL_LIMIT = 500


class PracticeError(Exception):
    """可直接返回给前端的业务错误。"""


def practice_problems(student=None, keyword=None, difficulty=None, language=None):
    """开放自由练习的算法题；未指定课程的旧题保持全体可见。"""
    query = (
        Problem.objects.filter(type=Problem.TYPE_ALGORITHM, practice_enabled=True)
        .annotate(comment_count=Count("comments", distinct=True))
        .prefetch_related("practice_classes")
    )
    if student is not None and student.role == User.ROLE_STUDENT:
        class_ids = list(
            CourseClass.objects.filter(
                members=student, status=CourseClass.STATUS_APPROVED
            ).values_list("id", flat=True)
        )
        query = query.filter(
            Q(practice_classes__isnull=True)
            | Q(practice_classes__id__in=class_ids)
        ).distinct()
    if keyword:
        query = query.filter(
            Q(title__icontains=keyword) | Q(description__icontains=keyword)
        )
    if difficulty:
        query = query.filter(difficulty=difficulty)
    if language:
        query = query.filter(language=language)
    return query.order_by("-updated")


def get_practice_problem(problem_id, student=None):
    problem = (
        Problem.objects.filter(
            id=problem_id,
            type=Problem.TYPE_ALGORITHM,
            practice_enabled=True,
        )
        .annotate(comment_count=Count("comments", distinct=True))
        .prefetch_related("practice_classes")
        .first()
    )
    if problem is None or student is None or student.role != User.ROLE_STUDENT:
        return problem
    if problem.practice_classes.exists() and not problem.practice_classes.filter(
        members=student
    ).exists():
        return None
    return problem


def problem_summary(problem):
    sample_count = problem.samples.filter(is_sample=True).count()
    hidden_count = problem.samples.filter(is_sample=False).count()
    return {
        "id": problem.id,
        "title": problem.title,
        "difficulty": problem.difficulty,
        "language": problem.language,
        "type": problem.type,
        "sampleCount": sample_count,
        "testCount": sample_count + hidden_count,
        "commentCount": (
            problem.comment_count
            if getattr(problem, "comment_count", None) is not None
            else problem.comments.count()
        ),
        "classNames": [item.name for item in problem.practice_classes.all()],
        "classIds": [item.id for item in problem.practice_classes.all()],
        "updated": problem.updated.isoformat() if problem.updated else None,
    }


def problem_detail(problem):
    samples = problem.samples.filter(is_sample=True).order_by("id")
    return {
        **problem_summary(problem),
        "description": problem.description,
        "starterCode": problem.starter_code,
        "timeLimitMs": problem.time_limit_ms,
        "samples": [
            {
                "name": sample.name,
                "input": sample.input_data,
                "expected": sample.expected_output,
            }
            for sample in samples
        ],
    }


# ---------------------------------------------------------------------------
# 练习提交
# ---------------------------------------------------------------------------
def submission_payload(submission):
    return {
        "id": submission.id,
        "problemId": submission.problem_id,
        "status": submission.status,
        "verdict": submission.verdict,
        "passedCount": submission.passed_count,
        "totalCount": submission.total_count,
        "samplePassed": submission.sample_passed,
        "sampleTotal": submission.sample_total,
        "hiddenPassed": submission.hidden_passed,
        "hiddenTotal": submission.hidden_total,
        "timeMs": submission.time_ms,
        "memoryKb": submission.memory_kb,
        "results": submission.results or [],
        "compileOutput": submission.compile_output,
        "judgeError": submission.judge_error,
        "created": submission.created.isoformat() if submission.created else None,
        "judgedAt": submission.judged_at.isoformat() if submission.judged_at else None,
    }


def create_submission(student, problem, code, language=""):
    """创建一次练习提交并投递给判题队列。"""
    code = str(code or "")
    if not code.strip():
        raise PracticeError("代码不能为空")
    if len(code) > CODE_LIMIT:
        raise PracticeError("代码过长（上限 200 KB）")

    normalized = normalize_language(language, problem.language)
    if normalized is None:
        raise PracticeError(f"不支持的判题语言: {language or problem.language}")

    submission = PracticeSubmission.objects.create(
        problem=problem,
        student=student,
        code=code,
        language=normalized,
    )
    record_audit(student, "practice.submit", f"题目 {problem.id} 练习提交")

    from .tasks import enqueue

    enqueue(submission.id)
    submission.refresh_from_db()
    return submission


def list_submissions(student, problem, page=1, page_size=10):
    from utils.pagination import paginate

    query = PracticeSubmission.objects.filter(
        student=student, problem=problem
    ).order_by("-id")
    items, meta = paginate(query, page, page_size)
    return [submission_payload(item) for item in items], meta


# ---------------------------------------------------------------------------
# 评论区
# ---------------------------------------------------------------------------
def comment_payload(comment, liked_ids=None, viewer=None):
    liked_ids = liked_ids or set()
    author = comment.author
    return {
        "id": comment.id,
        "username": author.username,
        "nickname": author.nickname,
        "content": comment.content,
        "code": comment.code,
        "language": comment.language,
        "parentId": comment.parent_id,
        "likeCount": getattr(comment, "like_count", None)
        if getattr(comment, "like_count", None) is not None else comment.likes.count(),
        "replyCount": getattr(comment, "reply_count", None)
        if getattr(comment, "reply_count", None) is not None else comment.replies.count(),
        "likedByMe": comment.id in liked_ids,
        "canDelete": bool(
            viewer
            and (comment.author_id == viewer.id or viewer.role in (
                User.ROLE_TEACHER, User.ROLE_ADMIN
            ))
        ),
        "created": comment.created.isoformat() if comment.created else None,
    }


def list_comments(problem, viewer, page=1, page_size=10):
    """分页返回顶层评论，并把当前页的回复一并带回，保持两级讨论结构。"""
    from utils.pagination import paginate

    base = (
        problem.comments.select_related("author")
        .annotate(
            like_count=Count("likes", distinct=True),
            reply_count=Count("replies", distinct=True),
        )
    )
    top_query = base.filter(parent__isnull=True).order_by("-created", "-id")
    top_items, meta = paginate(top_query, page, page_size)
    parent_ids = [item.id for item in top_items]
    replies = []
    if parent_ids:
        replies = list(
            base.filter(parent_id__in=parent_ids).order_by("created", "id")
        )
    ids = parent_ids + [item.id for item in replies]
    liked_ids = set()
    if viewer and ids:
        liked_ids = set(
            CommentLike.objects.filter(
                user=viewer, comment_id__in=ids
            ).values_list("comment_id", flat=True)
        )
    items = [
        comment_payload(item, liked_ids, viewer)
        for item in list(top_items) + replies
    ]
    return items, meta, problem.comments.count()


def create_comment(author, problem, content, code, language, parent_id=None):
    content = str(content or "").strip()
    code = str(code or "")
    if not content and not code.strip():
        raise PracticeError("评论内容和代码不能同时为空")
    if len(content) > COMMENT_CONTENT_LIMIT:
        raise PracticeError(f"评论过长（上限 {COMMENT_CONTENT_LIMIT} 字）")
    if len(code) > COMMENT_CODE_LIMIT:
        raise PracticeError(f"附带代码过长（上限 {COMMENT_CODE_LIMIT} 字）")

    parent = None
    if parent_id not in (None, ""):
        try:
            parent_id = int(parent_id)
        except (TypeError, ValueError):
            raise PracticeError("parentId 必须是整数")
        parent = ProblemComment.objects.filter(id=parent_id, problem=problem).first()
        if parent is None:
            raise PracticeError("回复的评论不存在")
        # 只保留两级：回复的回复挂到顶层评论下；通知仍发给被直接回复的人
        notify_target = parent
        parent = parent.parent or parent
    else:
        notify_target = None

    choices = [key for key, _ in Problem.LANGUAGE_CHOICES]
    if language not in choices:
        language = problem.language
    comment = ProblemComment.objects.create(
        problem=problem,
        author=author,
        content=content,
        code=code,
        language=language,
        parent=parent,
    )
    if notify_target is not None and notify_target.author_id != author.id:
        snippet = content[:80] or "（附有一段代码）"
        notify_user(
            notify_target.author,
            "reply",
            f"{author.nickname} 回复了你的讨论",
            snippet,
            f"/practice/{problem.id}?comment={comment.id}",
            actor=author,
        )
    return comment


def toggle_comment_like(user, comment):
    """点赞 / 取消点赞，返回最新计数与本人状态。"""
    existing = CommentLike.objects.filter(comment=comment, user=user).first()
    if existing is None:
        _, created = CommentLike.objects.get_or_create(comment=comment, user=user)
        if created and comment.author_id != user.id:
            snippet = comment.content[:80] or "（一条带代码的讨论）"
            notify_user(
                comment.author,
                "like",
                f"{user.nickname} 点赞了你的讨论",
                snippet,
                f"/practice/{comment.problem_id}?comment={comment.id}",
                actor=user,
            )
        liked = True
    else:
        existing.delete()
        liked = False
    return {
        "likeCount": comment.likes.count(),
        "likedByMe": liked,
    }


def can_delete_comment(user, comment):
    return comment.author_id == user.id or user.role in (
        User.ROLE_TEACHER, User.ROLE_ADMIN
    )


# ---------------------------------------------------------------------------
# 举报与审核
# ---------------------------------------------------------------------------
def report_comment(reporter, comment, reason, detail=""):
    choices = [key for key, _ in CommentReport.REASON_CHOICES]
    if reason not in choices:
        raise PracticeError("请选择有效的举报原因")
    detail = str(detail or "").strip()
    if len(detail) > REPORT_DETAIL_LIMIT:
        raise PracticeError(f"补充说明不能超过 {REPORT_DETAIL_LIMIT} 字")
    if comment.author_id == reporter.id:
        raise PracticeError("不能举报自己的评论")

    report, created = CommentReport.objects.get_or_create(
        comment=comment,
        reporter=reporter,
        defaults={"reason": reason, "detail": detail},
    )
    if created:
        notify_roles(
            (User.ROLE_TEACHER, User.ROLE_ADMIN),
            "report",
            "收到一条评论举报",
            f"{reporter.nickname} 举报了 {comment.author.nickname} 的评论："
            f"{dict(CommentReport.REASON_CHOICES).get(reason, reason)}",
            "/manage/comment-reports",
            actor=reporter,
        )
    return report, created


def report_payload(report):
    comment = report.comment
    return {
        "id": report.id,
        "reason": report.reason,
        "reasonLabel": dict(CommentReport.REASON_CHOICES).get(report.reason, report.reason),
        "detail": report.detail,
        "status": report.status,
        "statusLabel": dict(CommentReport.STATUS_CHOICES).get(report.status, report.status),
        "reporter": report.reporter.nickname,
        "reporterUsername": report.reporter.username,
        "author": comment.author.nickname,
        "authorUsername": comment.author.username,
        "problemId": comment.problem_id,
        "commentId": comment.id,
        "content": comment.content,
        "code": comment.code,
        "language": comment.language,
        "created": report.created.isoformat() if report.created else None,
        "handledBy": report.handled_by.nickname if report.handled_by else "",
        "handledAt": report.handled_at.isoformat() if report.handled_at else None,
        "resolutionNote": report.resolution_note,
    }


def list_reports(status=None, page=1, page_size=10):
    from utils.pagination import paginate

    query = CommentReport.objects.select_related(
        "comment", "comment__author", "comment__problem", "reporter", "handled_by"
    )
    if status in (CommentReport.STATUS_PENDING, CommentReport.STATUS_RESOLVED,
                  CommentReport.STATUS_DISMISSED):
        query = query.filter(status=status)
    elif status != "all":
        query = query.filter(status=CommentReport.STATUS_PENDING)
    query = query.order_by("-created", "-id")
    items, meta = paginate(query, page, page_size)
    return [report_payload(item) for item in items], meta


def handle_report(moderator, report, action, note=""):
    """处理举报：resolve 保留评论，delete 删除评论，dismiss 驳回。"""
    if action not in ("resolve", "delete", "dismiss"):
        raise PracticeError("action 仅支持 resolve / delete / dismiss")
    note = str(note or "").strip()
    if len(note) > REPORT_DETAIL_LIMIT:
        raise PracticeError(f"处理说明不能超过 {REPORT_DETAIL_LIMIT} 字")

    comment = report.comment
    report.status = (
        CommentReport.STATUS_DISMISSED if action == "dismiss"
        else CommentReport.STATUS_RESOLVED
    )
    report.handled_by = moderator
    report.handled_at = timezone.now()
    report.resolution_note = note
    report.save(update_fields=[
        "status", "handled_by", "handled_at", "resolution_note"
    ])
    notify_user(
        report.reporter,
        "report_result",
        "你的举报已处理" if action != "dismiss" else "你的举报已驳回",
        note or ("评论已被删除" if action == "delete" else "感谢你的反馈"),
        f"/practice/{comment.problem_id}?comment={comment.id}",
        actor=moderator,
    )
    if action == "delete":
        comment.delete()
        return "举报已处理，评论已删除"
    return "举报已驳回" if action == "dismiss" else "举报已处理"
