# -*- coding: utf-8 -*-
"""级别定义：考试 AI 模式 → 会话级别 → 可用工具。

权限的强制点在工具注册表：二级会话的请求里根本不存在写文件工具，
模型无法通过提示词绕过。
"""
from exam.models import Exam

from .models import AgentSession

# 考试 ai_mode → 会话级别
AI_MODE_TO_LEVEL = {
    Exam.AI_CLOSED: AgentSession.LEVEL_NONE,
    Exam.AI_LIMITED: AgentSession.LEVEL_ADVISE,
    Exam.AI_OPEN: AgentSession.LEVEL_EDIT,
}

LEVEL_LABELS = {
    AgentSession.LEVEL_NONE: "无 AI",
    AgentSession.LEVEL_ADVISE: "AI 建议",
    AgentSession.LEVEL_EDIT: "AI 协作",
}

# 受限模式仅能读取题面、工作区和自己的提交记录。
READ_TOOLS = (
    "list_files",
    "read_workspace",
    "get_problem",
    "list_submissions",
)

# 运行程序与写文件都只开放给协作模式。
RUN_TOOLS = ("run_sample_tests",)
WRITE_TOOLS = ("write_file",)

TOOLS_BY_LEVEL = {
    AgentSession.LEVEL_NONE: (),
    AgentSession.LEVEL_ADVISE: READ_TOOLS,
    AgentSession.LEVEL_EDIT: READ_TOOLS + RUN_TOOLS + WRITE_TOOLS,
}


def level_for_exam(exam):
    """考试配置对应的会话级别。"""
    return AI_MODE_TO_LEVEL.get(exam.ai_mode, AgentSession.LEVEL_NONE)


def tools_for_level(level):
    """该级别可用的工具名（有序）。"""
    return TOOLS_BY_LEVEL.get(level, ())


def tools_for_turn(level, action="answer"):
    """The exam level is an upper bound; each student turn grants less by default."""
    if level != AgentSession.LEVEL_EDIT:
        return tools_for_level(level)
    if action == "edit":
        return READ_TOOLS + WRITE_TOOLS
    if action == "run":
        return READ_TOOLS + RUN_TOOLS
    return READ_TOOLS


def can_edit_code(level):
    """该级别是否允许 AI 写入工作区。"""
    return level == AgentSession.LEVEL_EDIT


def actions_for_problem(level, problem):
    from django.conf import settings
    from problem.models import Problem
    actions = ["answer"]
    if not can_edit_code(level) or problem is None:
        return actions
    bundle = getattr(problem, "project_bundle", None)
    if not bundle and problem.type == Problem.TYPE_ALGORITHM:
        return actions + ["run", "edit"]
    if (bundle and bundle.preparation_status == "ready" and settings.AGENT_PROJECT_HARNESS_ENABLED
            and settings.DEEPSEEK_API_KEY and settings.AGENT_HARNESS_MODEL and settings.AGENT_GUARD_MODEL):
        return actions + ["run", "edit", "solve"]
    return actions
