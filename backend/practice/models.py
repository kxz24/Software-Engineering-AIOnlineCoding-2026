# -*- coding: utf-8 -*-
"""自由练习：练习提交与题目评论。"""
from django.db import models

from judge.constants import STATUS_CHOICES as SUBMISSION_STATUS_CHOICES
from judge.constants import VERDICT_CHOICES
from problem.models import Problem
from user.models import User


class PracticeSubmission(models.Model):
    """学生在自由练习中的一次代码提交（与考试提交完全独立）。"""

    STATUS_CHOICES = SUBMISSION_STATUS_CHOICES

    problem = models.ForeignKey(
        Problem, on_delete=models.CASCADE, related_name="practice_submissions"
    )
    student = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="practice_submissions"
    )
    code = models.TextField(blank=True, default="")
    language = models.CharField(max_length=16, blank=True, default="")
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default="pending"
    )
    verdict = models.CharField(
        max_length=32, choices=VERDICT_CHOICES, blank=True, default=""
    )
    passed_count = models.PositiveIntegerField(default=0)
    total_count = models.PositiveIntegerField(default=0)
    sample_passed = models.PositiveIntegerField(default=0)
    sample_total = models.PositiveIntegerField(default=0)
    hidden_passed = models.PositiveIntegerField(default=0)
    hidden_total = models.PositiveIntegerField(default=0)
    time_ms = models.PositiveIntegerField(default=0)
    memory_kb = models.PositiveIntegerField(default=0)
    # 逐用例结果（隐藏用例只保留判定与耗时/内存，不含输出）
    results = models.JSONField(default=list, blank=True, verbose_name="逐用例结果")
    compile_output = models.TextField(blank=True, default="")
    judge_error = models.TextField(blank=True, default="")
    needs_review = models.BooleanField(default=False)
    judge_started_at = models.DateTimeField(null=True, blank=True)
    judged_at = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["problem", "student"])]
        verbose_name = "练习提交"
        verbose_name_plural = "练习提交"

    def __str__(self):
        return f"{self.student.username}@practice#{self.problem_id}"


class ProblemComment(models.Model):
    """题目评论区的一条留言；可以附带一段代码。"""

    problem = models.ForeignKey(
        Problem, on_delete=models.CASCADE, related_name="comments"
    )
    author = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="problem_comments"
    )
    content = models.TextField(blank=True, default="")
    code = models.TextField(blank=True, default="", verbose_name="附带的代码")
    # 回复关系：空表示顶层评论；回复的回复统一挂到顶层，保持两级展示
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE,
        related_name="replies", verbose_name="回复的评论",
    )
    language = models.CharField(
        max_length=16, choices=Problem.LANGUAGE_CHOICES, default=Problem.LANGUAGE_PYTHON
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]
        indexes = [models.Index(fields=["problem", "created"])]
        verbose_name = "题目评论"
        verbose_name_plural = "题目评论"

    def __str__(self):
        return f"{self.author.username}@{self.problem_id}"


class CommentLike(models.Model):
    """评论点赞；同一用户对同一条评论只能点赞一次。"""

    comment = models.ForeignKey(
        ProblemComment, on_delete=models.CASCADE, related_name="likes"
    )
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="comment_likes"
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["comment", "user"], name="unique_comment_like"),
        ]
        indexes = [models.Index(fields=["comment", "-created"])]
        verbose_name = "评论点赞"
        verbose_name_plural = "评论点赞"

    def __str__(self):
        return f"{self.user.username} liked #{self.comment_id}"


class CommentReport(models.Model):
    """评论举报；教师 / 管理员可在举报列表里处理。"""

    REASON_SPAM = "spam"
    REASON_ABUSE = "abuse"
    REASON_INAPPROPRIATE = "inappropriate"
    REASON_OTHER = "other"

    REASON_CHOICES = [
        (REASON_SPAM, "垃圾广告"),
        (REASON_ABUSE, "人身攻击"),
        (REASON_INAPPROPRIATE, "不当内容"),
        (REASON_OTHER, "其他"),
    ]

    STATUS_PENDING = "pending"
    STATUS_RESOLVED = "resolved"
    STATUS_DISMISSED = "dismissed"

    STATUS_CHOICES = [
        (STATUS_PENDING, "待处理"),
        (STATUS_RESOLVED, "已处理"),
        (STATUS_DISMISSED, "已驳回"),
    ]

    comment = models.ForeignKey(
        ProblemComment, on_delete=models.CASCADE, related_name="reports"
    )
    reporter = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="comment_reports"
    )
    reason = models.CharField(max_length=24, choices=REASON_CHOICES)
    detail = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING
    )
    handled_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="handled_comment_reports",
    )
    handled_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True, default="")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]
        indexes = [
            models.Index(fields=["status", "-created"]),
            models.Index(fields=["comment", "reporter"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["comment", "reporter"], name="unique_comment_reporter"
            ),
        ]
        verbose_name = "评论举报"
        verbose_name_plural = "评论举报"

    def __str__(self):
        return f"{self.reporter.username} -> comment #{self.comment_id}"
