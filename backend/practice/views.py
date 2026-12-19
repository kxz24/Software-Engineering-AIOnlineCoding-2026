# -*- coding: utf-8 -*-
"""自由练习接口：题目浏览、练习提交与评论区。"""
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from user.models import User
from utils.jwt import login_required, role_required
from utils.pagination import page_params

from . import controllers
from .models import CommentReport, PracticeSubmission, ProblemComment


class PracticeProblemListView(APIView):
    """开放自由练习的算法题列表。"""

    @extend_schema(
        responses={200: OpenApiResponse(description="练习题目列表")},
        description="返回 practice_enabled=True 的算法题，支持关键字 / 难度 / 语言筛选",
        summary="自由练习题目",
    )
    @login_required
    def get(self, request, *args, **kwargs):
        problems = controllers.practice_problems(
            student=request.user,
            keyword=request.query_params.get("keyword") or None,
            difficulty=request.query_params.get("difficulty") or None,
            language=request.query_params.get("language") or None,
        )
        return Response(
            {"problems": [controllers.problem_summary(p) for p in problems]},
            status=status.HTTP_200_OK,
        )


class PracticeProblemDetailView(APIView):
    """题目详情：题面 + 公开样例 + 初始代码（隐藏用例不下发）。"""

    @login_required
    def get(self, request, problem_id, *args, **kwargs):
        problem = controllers.get_practice_problem(problem_id, request.user)
        if problem is None:
            return Response({"message": "题目不存在或未开放练习"},
                            status=status.HTTP_404_NOT_FOUND)
        return Response(controllers.problem_detail(problem), status=status.HTTP_200_OK)


class PracticeSubmissionView(APIView):
    """某道题的练习提交：GET 我的提交历史 / POST 提交代码。"""

    @login_required
    def get(self, request, problem_id, *args, **kwargs):
        problem = controllers.get_practice_problem(problem_id, request.user)
        if problem is None:
            return Response({"message": "题目不存在或未开放练习"},
                            status=status.HTTP_404_NOT_FOUND)
        page, page_size = page_params(request.query_params, default_page_size=10)
        submissions, meta = controllers.list_submissions(
            request.user, problem, page, page_size
        )
        return Response(
            {"submissions": submissions, "pagination": meta},
            status=status.HTTP_200_OK,
        )

    @login_required
    def post(self, request, problem_id, *args, **kwargs):
        problem = controllers.get_practice_problem(problem_id, request.user)
        if problem is None:
            return Response({"message": "题目不存在或未开放练习"},
                            status=status.HTTP_404_NOT_FOUND)
        content = request.data or {}
        try:
            submission = controllers.create_submission(
                request.user,
                problem,
                content.get("code"),
                str(content.get("language") or ""),
            )
        except controllers.PracticeError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {"submission": controllers.submission_payload(submission)},
            status=status.HTTP_201_CREATED,
        )


class PracticeSubmissionDetailView(APIView):
    """单次练习提交的结果（仅本人可见）。"""

    @login_required
    def get(self, request, submission_id, *args, **kwargs):
        submission = (
            PracticeSubmission.objects.select_related("problem")
            .filter(id=submission_id)
            .first()
        )
        if submission is None:
            return Response({"message": "提交不存在"}, status=status.HTTP_404_NOT_FOUND)
        if submission.student_id != request.user.id:
            return Response({"message": "无权查看该提交"},
                            status=status.HTTP_403_FORBIDDEN)
        return Response(
            {
                "submission": controllers.submission_payload(submission),
                "problemTitle": submission.problem.title,
            },
            status=status.HTTP_200_OK,
        )


class PracticeCommentView(APIView):
    """题目的评论区：GET 列表 / POST 发布评论（可附带代码）。"""

    @login_required
    def get(self, request, problem_id, *args, **kwargs):
        problem = controllers.get_practice_problem(problem_id, request.user)
        if problem is None:
            return Response({"message": "题目不存在或未开放练习"},
                            status=status.HTTP_404_NOT_FOUND)
        page, page_size = page_params(request.query_params, default_page_size=10)
        comments, meta, total = controllers.list_comments(
            problem, request.user, page, page_size
        )
        return Response(
            {
                "comments": comments,
                "pagination": meta,
                "commentTotal": total,
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "讨论内容"},
                    "code": {"type": "string", "description": "可选：附带的代码"},
                    "language": {"type": "string", "description": "代码语言"},
                    "parentId": {"type": "integer", "description": "回复的评论 id，省略为顶层评论"},
                },
            }
        },
        description="发布评论；content 与 code 至少填一项，可用 parentId 回复某条评论",
        summary="发布题目评论",
    )
    @login_required
    def post(self, request, problem_id, *args, **kwargs):
        problem = controllers.get_practice_problem(problem_id, request.user)
        if problem is None:
            return Response({"message": "题目不存在或未开放练习"},
                            status=status.HTTP_404_NOT_FOUND)
        content = request.data or {}
        try:
            comment = controllers.create_comment(
                request.user,
                problem,
                content.get("content"),
                content.get("code"),
                str(content.get("language") or ""),
                content.get("parentId"),
            )
        except controllers.PracticeError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {"comment": controllers.comment_payload(comment)},
            status=status.HTTP_201_CREATED,
        )


class PracticeCommentDetailView(APIView):
    """删除自己的评论（教师 / 管理员可删除任意评论）。"""

    @login_required
    def delete(self, request, comment_id, *args, **kwargs):
        comment = ProblemComment.objects.select_related("author").filter(
            id=comment_id
        ).first()
        if comment is None:
            return Response({"message": "评论不存在"}, status=status.HTTP_404_NOT_FOUND)
        if not controllers.can_delete_comment(request.user, comment):
            return Response({"message": "无权删除该评论"},
                            status=status.HTTP_403_FORBIDDEN)
        comment.delete()
        return Response({"message": "已删除"}, status=status.HTTP_200_OK)


class PracticeCommentLikeView(APIView):
    """点赞 / 取消点赞一条评论。"""

    @login_required
    def post(self, request, comment_id, *args, **kwargs):
        comment = ProblemComment.objects.select_related("author").filter(
            id=comment_id
        ).first()
        if comment is None:
            return Response({"message": "评论不存在"}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            controllers.toggle_comment_like(request.user, comment),
            status=status.HTTP_200_OK,
        )


class PracticeCommentReportView(APIView):
    """举报一条评论；同一用户对同一条评论只生成一条举报。"""

    @login_required
    def post(self, request, comment_id, *args, **kwargs):
        comment = ProblemComment.objects.select_related("author", "problem").filter(
            id=comment_id
        ).first()
        if comment is None:
            return Response({"message": "评论不存在"}, status=status.HTTP_404_NOT_FOUND)
        content = request.data or {}
        try:
            report, created = controllers.report_comment(
                request.user,
                comment,
                str(content.get("reason") or ""),
                content.get("detail"),
            )
        except controllers.PracticeError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "report": controllers.report_payload(report),
                "created": created,
                "message": "举报已提交" if created else "你已经举报过这条评论",
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class PracticeReportListView(APIView):
    """教师 / 管理员：举报列表，分页并支持按状态筛选。"""

    @role_required(User.ROLE_TEACHER, User.ROLE_ADMIN)
    def get(self, request, *args, **kwargs):
        page, page_size = page_params(request.query_params, default_page_size=10)
        status_value = request.query_params.get("status") or CommentReport.STATUS_PENDING
        reports, meta = controllers.list_reports(status_value, page, page_size)
        return Response(
            {"reports": reports, "pagination": meta},
            status=status.HTTP_200_OK,
        )


class PracticeReportDetailView(APIView):
    """教师 / 管理员处理举报：resolve / delete / dismiss。"""

    @role_required(User.ROLE_TEACHER, User.ROLE_ADMIN)
    def patch(self, request, report_id, *args, **kwargs):
        report = CommentReport.objects.select_related(
            "comment", "comment__author", "reporter", "handled_by"
        ).filter(id=report_id).first()
        if report is None:
            return Response({"message": "举报不存在"}, status=status.HTTP_404_NOT_FOUND)
        content = request.data or {}
        try:
            message = controllers.handle_report(
                request.user,
                report,
                str(content.get("action") or ""),
                content.get("note"),
            )
        except controllers.PracticeError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"message": message}, status=status.HTTP_200_OK)
