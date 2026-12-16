import ast
import json

from drf_spectacular.utils import OpenApiResponse, extend_schema
from django.conf import settings
from django.db import transaction
import logging
import re
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from user.models import CourseClass, User
from utils.jwt import role_required

from exam.project_workspace import validate_template
from judge.project import MAX_ARCHIVE_BYTES, read_project

from . import controllers
from .importer import (
    MAX_SAMPLES,
    SampleImportError,
    detect_duplicates,
    parse_sample_upload,
)
from .models import Problem, ProjectBundle
from .project_package import ProjectPackageError, parse_package, MAX_ARCHIVE_BYTES as MAX_PACKAGE_BYTES

logger = logging.getLogger(__name__)


def _problem_access_error(request, problem):
    if not controllers.can_manage_problem(request.user, problem):
        return Response({"message": "无权管理该题目"}, status=status.HTTP_403_FORBIDDEN)
    return None


def _enqueue_preparation(bundle_id):
    try:
        from judge.tasks import prepare_project_bundle
        prepare_project_bundle.delay(bundle_id)
    except Exception as exc:
        logger.exception("工程题准备任务入队失败 bundle=%s", bundle_id)
        ProjectBundle.objects.filter(pk=bundle_id).update(
            preparation_status="failed", preparation_message=f"准备任务无法启动: {exc}"[:1000]
        )


def _validate_fields(content, partial=False):
    """
    校验题目字段，返回 (fields, error)。
    partial=True 时只校验出现的字段（用于 PATCH）。
    """
    fields = {}

    def has(key):
        return key in content and content[key] is not None

    if has("title") or not partial:
        title = str(content.get("title") or "").strip()
        if not title or len(title) > 128:
            return None, "标题不能为空且不超过 128 个字符"
        fields["title"] = title
    if has("description"):
        fields["description"] = str(content.get("description") or "")
    if has("starterCode"):
        fields["starter_code"] = str(content.get("starterCode") or "")
    if has("judgeProfile"):
        profile = content.get("judgeProfile") or ""
        if profile not in ("", Problem.JUDGE_SCRIPT):
            return None, "未知工程评测方案"
        fields["judge_profile"] = profile
    if has("image"):
        image = str(content.get("image") or "").strip()
        if len(image) > 128:
            return None, "依赖镜像名过长"
        fields["image"] = image
    if has("practiceEnabled"):
        value = content.get("practiceEnabled")
        if isinstance(value, bool):
            fields["practice_enabled"] = value
        elif isinstance(value, str) and value.lower() in ("1", "true", "yes", "0", "false", "no"):
            fields["practice_enabled"] = value.lower() in ("1", "true", "yes")
        else:
            return None, "practiceEnabled 需为布尔值"

    # 判题资源限制：camelCase 入参 → 模型字段
    limit_fields = [
        ("timeLimitMs", "time_limit_ms", 100, 10000, "单用例时限"),
        ("memoryLimitMb", "memory_limit_mb", 16, 1024, "内存上限"),
        ("outputLimitKb", "output_limit_kb", 1, 10240, "输出上限"),
    ]
    for key, field, minimum, maximum, label in limit_fields:
        if not has(key):
            continue
        try:
            value = int(content.get(key))
        except (TypeError, ValueError):
            return None, f"{label}需为整数"
        if value < minimum or value > maximum:
            return None, f"{label}需在 {minimum}-{maximum} 之间"
        fields[field] = value

    type_choices = [key for key, _ in Problem.TYPE_CHOICES]
    if has("type") or not partial:
        value = content.get("type") or Problem.TYPE_ENGINEERING
        if value not in type_choices:
            return None, f"题型仅支持 {'/'.join(type_choices)}"
        fields["type"] = value
    language_choices = [key for key, _ in Problem.LANGUAGE_CHOICES]
    if has("language") or not partial:
        value = content.get("language") or Problem.LANGUAGE_PYTHON
        if value not in language_choices:
            return None, f"语言仅支持 {'/'.join(language_choices)}"
        fields["language"] = value
    difficulty_choices = [key for key, _ in Problem.DIFFICULTY_CHOICES]
    if has("difficulty") or not partial:
        value = content.get("difficulty") or Problem.DIFFICULTY_MEDIUM
        if value not in difficulty_choices:
            return None, f"难度仅支持 {'/'.join(difficulty_choices)}"
        fields["difficulty"] = value

    return fields, None



def _practice_classes(content, user):
    """读取并校验 practiceClasses（课程 id 数组）；None 表示不修改。"""
    if "practiceClasses" not in content:
        return None, None
    raw = content.get("practiceClasses") or []
    if not isinstance(raw, list):
        return None, "practiceClasses 需为数组"
    ids = []
    for value in raw:
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            return None, "practiceClasses 只能包含整数 id"
    classes = list(CourseClass.objects.filter(id__in=ids))
    if len(classes) != len(set(ids)):
        return None, "课程不存在"
    if user.role != User.ROLE_ADMIN:
        if any(item.owner_id != user.id for item in classes):
            return None, "只能选择自己创建的课程"
    if any(item.status != item.STATUS_APPROVED for item in classes):
        return None, "课程尚未通过管理员审批"
    return classes, None


def _problem_payload(request, existing=None):
    """从编辑表单读取题目元数据和可独立替换的工程附件。"""
    uploads = request.FILES
    payload = request.data
    if "payload" in payload:
        try:
            payload = json.loads(payload["payload"])
        except (TypeError, ValueError):
            raise ValueError("题目元数据格式无效")
    if not isinstance(payload, dict):
        raise ValueError("题目元数据格式无效")
    fields, error = _validate_fields(payload, partial=existing is not None)
    if error:
        raise ValueError(error)
    kind = fields.get("type", existing.type if existing else Problem.TYPE_ENGINEERING)
    if kind != Problem.TYPE_ENGINEERING:
        if uploads or fields.get("judge_profile"):
            raise ValueError("只有工程题支持评分脚本和起始项目")
        fields["judge_profile"] = ""
        return payload, fields
    if existing is not None and hasattr(existing, "project_bundle"):
        return payload, fields
    if not uploads and fields.get("judge_profile", getattr(existing, "judge_profile", "")) != Problem.JUDGE_SCRIPT:
        raise ValueError("工程题须上传公开和隐藏评分脚本")
    fields["judge_profile"] = Problem.JUDGE_SCRIPT
    for key, field, label in (
        ("starterArchive", "project_starter", "课程资料包"),
        ("workspaceTemplate", "project_template", "在线工作区模板"),
        ("publicScript", "project_public", "公开评分脚本"),
        ("hiddenScript", "project_hidden", "隐藏评分脚本"),
    ):
        item = uploads.get(key)
        if item is None:
            if field in {"project_public", "project_hidden"} and not getattr(existing, field, None):
                raise ValueError(f"请上传{label}")
            continue
        if field in {"project_starter", "project_template"}:
            if item.size > MAX_ARCHIVE_BYTES:
                raise ValueError(f"{label}不能超过 16 MB")
            data = item.read()
            if field == "project_template":
                validate_template(data)
            else:
                read_project(data)
        else:
            if item.size > 256 * 1024:
                raise ValueError(f"{label}不能超过 256 KB")
            try:
                data = item.read().decode("utf-8-sig")
                tree = ast.parse(data)
                if not any(isinstance(node, ast.FunctionDef) and node.name == "grade" for node in tree.body):
                    raise ValueError("缺少 grade 函数")
                compile(tree, "grade.py", "exec")
            except (UnicodeError, SyntaxError, ValueError) as exc:
                raise ValueError(f"{label}必须是有效的 Python 文件，并定义 grade(project)") from exc
        fields[field] = data
    return payload, fields


def _validate_algorithm_content(problem_type, description, samples, existing=None):
    """
    算法题必须能判题：至少要有题面与一条测试用例。
    samples 为 None 表示 PATCH 未携带用例，此时检查已有用例。
    """
    if problem_type != Problem.TYPE_ALGORITHM:
        return None
    if not str(description or "").strip():
        return "算法题需要填写题目描述"
    if samples is not None:
        if len(samples) == 0:
            return "算法题至少需要一条测试用例"
    elif existing is not None and not existing.samples.exists():
        return "算法题至少需要一条测试用例"
    return None


def _validate_samples(content):
    """
    校验用例列表，返回 (samples, error)。未提供 samples 键时返回 (None, None)
    表示「不修改用例」。
    """
    if "samples" not in content or content["samples"] is None:
        return None, None
    raw = content["samples"]
    if not isinstance(raw, list):
        return None, "samples 需为数组"
    if len(raw) > MAX_SAMPLES:
        return None, f"用例数量过多（单次最多 {MAX_SAMPLES} 条）"
    samples = []
    for item in raw:
        if not isinstance(item, dict):
            return None, "用例格式不正确"
        name = str(item.get("name") or "").strip()
        if not name or len(name) > 64:
            return None, "用例名称不能为空且不超过 64 个字符"
        samples.append(
            {
                "name": name,
                "input": str(item.get("input") or ""),
                "expected": str(item.get("expected") or ""),
                "isSample": bool(item.get("isSample", True)),
            }
        )
    return samples, None


class ProblemListView(APIView):
    """
    题目列表 / 创建题目（教师与管理员）。

    学生在作答页看到的是组卷后的题目与样例测试，
    题库整体仅对教师 / 管理员开放（隐藏测试不可泄露给学生）。
    """

    @extend_schema(
        responses={
            200: OpenApiResponse(description="题目列表"),
            401: OpenApiResponse(description="未登录"),
            403: OpenApiResponse(description="无权限（需要教师或管理员）"),
        },
        description="题库列表，支持关键字搜索与题型 / 语言过滤",
        summary="题目列表",
    )
    @role_required(User.ROLE_ADMIN, User.ROLE_TEACHER)
    def get(self, request, *args, **kwargs):
        problems = controllers.list_problems(
            keyword=request.query_params.get("keyword") or None,
            problem_type=request.query_params.get("type") or None,
            language=request.query_params.get("language") or None,
            user=request.user,
        )
        return Response(
            {"problems": [controllers.problem_summary(p) for p in problems]},
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "题目标题"},
                    "description": {"type": "string", "description": "题面（Markdown）"},
                    "type": {"type": "string", "description": "engineering / algorithm"},
                    "language": {"type": "string", "description": "python / cpp / c / java"},
                    "difficulty": {"type": "string", "description": "easy / medium / hard"},
                    "starterCode": {"type": "string", "description": "初始代码"},
                    "judgeProfile": {"type": "string", "description": "工程评测方案：script 或空"},
                    "image": {"type": "string", "description": "依赖镜像"},
                    "practiceEnabled": {"type": "boolean", "description": "是否开放自由练习"},
                    "practiceClasses": {"type": "array", "items": {"type": "integer"},
                                        "description": "开放练习的课程 id 列表；空数组表示全体学生"},
                    "timeLimitMs": {"type": "integer", "description": "单用例时限（毫秒）"},
                    "memoryLimitMb": {"type": "integer", "description": "内存上限（MB）"},
                    "outputLimitKb": {"type": "integer", "description": "输出上限（KB）"},
                    "samples": {
                        "type": "array",
                        "description": "测试样例列表：{name, input, expected, isSample}",
                    },
                },
                "required": ["title"],
            }
        },
        responses={
            201: OpenApiResponse(description="创建成功"),
            400: OpenApiResponse(description="无效的参数"),
            401: OpenApiResponse(description="未登录"),
            403: OpenApiResponse(description="无权限（需要教师或管理员）"),
        },
        description="创建题目（工程题 / 算法题），可同时携带测试样例与隐藏测试",
        summary="创建题目",
    )
    @role_required(User.ROLE_ADMIN, User.ROLE_TEACHER)
    def post(self, request, *args, **kwargs):
        try:
            content, fields = _problem_payload(request)
        except ValueError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        samples, error = _validate_samples(content)
        if error:
            return Response({"message": error}, status=status.HTTP_400_BAD_REQUEST)
        practice_classes, error = _practice_classes(content, request.user)
        if error:
            return Response({"message": error}, status=status.HTTP_400_BAD_REQUEST)
        error = _validate_algorithm_content(
            fields.get("type", Problem.TYPE_ENGINEERING),
            content.get("description"),
            samples or [],
        )
        if error:
            return Response({"message": error}, status=status.HTTP_400_BAD_REQUEST)

        problem, ok = controllers.create_problem(
            request.user, fields, samples or []
        )
        if ok and practice_classes:
            problem.practice_classes.set(practice_classes)
        if not ok:
            return Response(
                {"message": "创建失败，请稍后重试"}, status=status.HTTP_400_BAD_REQUEST
            )
        return Response(
            controllers.problem_detail(problem), status=status.HTTP_201_CREATED
        )


class ProblemSampleImportView(APIView):
    """教师批量导入测试用例：CSV / TSV / JSON（默认导入为隐藏用例）。"""

    @extend_schema(
        request={"multipart/form-data": {"type": "object", "properties": {
            "file": {"type": "string", "format": "binary"},
            "format": {"type": "string", "description": "csv / tsv / json，缺省按扩展名"},
        }}},
        responses={
            200: OpenApiResponse(description="解析出的用例列表"),
            400: OpenApiResponse(description="文件格式或内容错误"),
            401: OpenApiResponse(description="未登录"),
            403: OpenApiResponse(description="无权限"),
        },
        description="上传 CSV / TSV / JSON 用例文件，返回解析后的 samples；"
                    "未标注 isSample 的条目默认作为隐藏用例。",
        summary="批量导入测试用例",
    )
    @role_required(User.ROLE_ADMIN, User.ROLE_TEACHER)
    def post(self, request, *args, **kwargs):
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"message": "请上传 CSV / TSV / JSON 文件"},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            samples, fmt = parse_sample_upload(
                upload, request.data.get("format") if hasattr(request.data, "get") else None
            )
        except SampleImportError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        existing = None
        problem_id = request.data.get("problemId") if hasattr(request.data, "get") else None
        if problem_id not in (None, ""):
            try:
                problem_id = int(problem_id)
            except (TypeError, ValueError):
                return Response({"message": "problemId 必须是整数"},
                                status=status.HTTP_400_BAD_REQUEST)
            problem = Problem.objects.filter(id=problem_id).first()
            if problem is None:
                return Response({"message": "题目不存在"},
                                status=status.HTTP_404_NOT_FOUND)
            denied = _problem_access_error(request, problem)
            if denied:
                return denied
            existing = list(problem.samples.values("name", "input_data", "expected_output"))
        duplicates, unique_count = detect_duplicates(samples, existing)
        return Response(
            {
                "samples": samples,
                "count": len(samples),
                "format": fmt,
                "duplicates": duplicates,
                "duplicateCount": len(duplicates),
                "uniqueCount": unique_count,
            },
            status=status.HTTP_200_OK,
        )


class ProblemDetailView(APIView):
    """
    查看 / 编辑 / 删除单个题目（教师与管理员，含隐藏测试）
    """

    @extend_schema(
        responses={
            200: OpenApiResponse(description="题目详情（含全部用例）"),
            401: OpenApiResponse(description="未登录"),
            403: OpenApiResponse(description="无权限"),
            404: OpenApiResponse(description="题目不存在"),
        },
        description="题目详情，含题面、初始代码与样例 / 隐藏测试",
        summary="题目详情",
    )
    @role_required(User.ROLE_ADMIN, User.ROLE_TEACHER)
    def get(self, request, *args, **kwargs):
        problem, ok = controllers.get_problem(kwargs.get("problem_id"))
        if not ok:
            return Response({"message": "题目不存在"}, status=status.HTTP_404_NOT_FOUND)
        denied = _problem_access_error(request, problem)
        if denied:
            return denied
        return Response(controllers.problem_detail(problem), status=status.HTTP_200_OK)

    @extend_schema(
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "type": {"type": "string"},
                    "language": {"type": "string"},
                    "difficulty": {"type": "string"},
                    "starterCode": {"type": "string"},
                    "judgeProfile": {"type": "string"},
                    "image": {"type": "string"},
                    "practiceEnabled": {"type": "boolean"},
                    "timeLimitMs": {"type": "integer"},
                    "memoryLimitMb": {"type": "integer"},
                    "outputLimitKb": {"type": "integer"},
                    "samples": {"type": "array"},
                },
            }
        },
        responses={
            200: OpenApiResponse(description="更新成功"),
            400: OpenApiResponse(description="无效的参数"),
            401: OpenApiResponse(description="未登录"),
            403: OpenApiResponse(description="无权限"),
            404: OpenApiResponse(description="题目不存在"),
        },
        description="编辑题目；携带 samples 时整体替换用例列表",
        summary="编辑题目",
    )
    @role_required(User.ROLE_ADMIN, User.ROLE_TEACHER)
    def patch(self, request, *args, **kwargs):
        problem, ok = controllers.get_problem(kwargs.get("problem_id"))
        if not ok:
            return Response({"message": "题目不存在"}, status=status.HTTP_404_NOT_FOUND)
        denied = _problem_access_error(request, problem)
        if denied:
            return denied

        try:
            content, fields = _problem_payload(request, problem)
        except ValueError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        samples, error = _validate_samples(content)
        if error:
            return Response({"message": error}, status=status.HTTP_400_BAD_REQUEST)
        practice_classes, error = _practice_classes(content, request.user)
        if error:
            return Response({"message": error}, status=status.HTTP_400_BAD_REQUEST)
        error = _validate_algorithm_content(
            fields.get("type", problem.type),
            fields.get("description", problem.description),
            samples,
            existing=problem,
        )
        if error:
            return Response({"message": error}, status=status.HTTP_400_BAD_REQUEST)

        problem, ok = controllers.update_problem(
            request.user, problem, fields, samples
        )
        if ok and practice_classes is not None:
            problem.practice_classes.set(practice_classes)
        if not ok:
            return Response(
                {"message": "更新失败，请稍后重试"}, status=status.HTTP_400_BAD_REQUEST
            )
        return Response(controllers.problem_detail(problem), status=status.HTTP_200_OK)

    @extend_schema(
        responses={
            200: OpenApiResponse(description="删除成功"),
            401: OpenApiResponse(description="未登录"),
            403: OpenApiResponse(description="无权限"),
            404: OpenApiResponse(description="题目不存在"),
        },
        description="删除题目（级联删除其测试用例）",
        summary="删除题目",
    )
    @role_required(User.ROLE_ADMIN, User.ROLE_TEACHER)
    def delete(self, request, *args, **kwargs):
        problem, ok = controllers.get_problem(kwargs.get("problem_id"))
        if not ok:
            return Response({"message": "题目不存在"}, status=status.HTTP_404_NOT_FOUND)
        denied = _problem_access_error(request, problem)
        if denied:
            return denied
        if not controllers.delete_problem(request.user, problem):
            return Response(
                {"message": "删除失败，请稍后重试"}, status=status.HTTP_400_BAD_REQUEST
            )
        return Response({"message": "ok"}, status=status.HTTP_200_OK)


class ProjectImportView(APIView):
    """Import a teacher-authored engineering ZIP; keep private grader data server-side."""

    @role_required(User.ROLE_ADMIN, User.ROLE_TEACHER)
    def post(self, request, *args, **kwargs):
        uploaded = request.FILES.get("file")
        if uploaded is None or uploaded.size > MAX_PACKAGE_BYTES:
            return Response({"message": "请上传不超过 8 MB 的工程题 ZIP"}, status=400)
        try:
            raw = uploaded.read(MAX_PACKAGE_BYTES + 1)
            metadata, public = parse_package(raw)
        except ProjectPackageError as exc:
            return Response({"message": str(exc)}, status=400)
        if metadata["environment"] is None and metadata["runtime"] not in settings.PROJECT_JUDGE_RUNTIMES:
            return Response({"message": "runtime 未由管理员配置"}, status=400)
        if metadata["difficulty"] not in dict(Problem.DIFFICULTY_CHOICES):
            return Response({"message": "difficulty 无效"}, status=400)
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9+#.-]{0,15}", metadata["language"]):
            return Response({"message": "language 需为不超过 16 字符的语言标签"}, status=400)
        with transaction.atomic():
            problem = Problem.objects.create(
                title=metadata["title"], description=metadata["description"],
                type=Problem.TYPE_ENGINEERING, difficulty=metadata["difficulty"],
                language=metadata["language"], created_by=request.user,
            )
            bundle = ProjectBundle.objects.create(
                problem=problem, archive=raw, public_files=public,
                runtime=metadata["runtime"],
                grader_command=metadata["grader_command"],
                max_score=metadata["max_score"],
                environment=metadata["environment"],
                self_check_min_score=metadata["self_check_min_score"],
                preparation_status="pending" if metadata["environment"] is not None else "ready",
            )
            if metadata["environment"] is not None:
                transaction.on_commit(lambda bid=bundle.id: _enqueue_preparation(bid))
        return Response(controllers.problem_detail(Problem.objects.get(pk=problem.pk)), status=201)


class ProjectPreparationView(APIView):
    """Retry preparation after the teacher fixes an external build issue."""

    @role_required(User.ROLE_ADMIN, User.ROLE_TEACHER)
    def post(self, request, problem_id, *args, **kwargs):
        bundle = ProjectBundle.objects.filter(problem_id=problem_id).first()
        if bundle is None or bundle.environment is None:
            return Response({"message": "此题没有自动环境配置"}, status=404)
        denied = _problem_access_error(request, bundle.problem)
        if denied:
            return denied
        if bundle.preparation_status == "preparing":
            return Response({"message": "正在准备，请稍后查看"}, status=409)
        bundle.preparation_status = "pending"
        bundle.preparation_message = ""
        bundle.save(update_fields=["preparation_status", "preparation_message"])
        _enqueue_preparation(bundle.id)
        bundle.refresh_from_db()
        return Response({"status": bundle.preparation_status, "message": bundle.preparation_message})
