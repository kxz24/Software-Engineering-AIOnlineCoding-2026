"""Run mini-SWE-agent against public project files in an isolated container.

This module is imported only by the dedicated agent Celery worker. The model
client stays outside the execution container; no private grader files or API
credentials are copied into it.
"""

import io
import json
import os
import subprocess
import tarfile
import time
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import F

from problem.project_package import safe_name
from user.models import AuditLog

from . import service, tools
from .guard import SCOPE_EXAMPLES, GuardError, configured_reviewer
from .harness_scope import (ScopeReviewError, configured_scope_provider,
                            review_command_scope, review_edit_scope, authorization)
from .models import TeacherAgentConfig, AgentHarnessJob, AgentMessage, AgentToolCall, WorkspaceFile
from .turn_context import CONTEXT_RULES, context_message, known_fragments, operation_record, past_turn_context
from .providers import thinking_off_body
from .source_text import bounded_fragments
from .invocation_recording import capture_job, capture_query, capture_execution


# The gateway model is not in LiteLLM's public price map. Avoid a remote GitHub
# fetch during worker startup; usage is recorded from the API response instead.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")


SYSTEM_TEMPLATE = """你是考试工作区中的编程助教，始终用中文回答学生。
使用提供的 bash 工具，每步只调用一次，命令前的说明简短。不要用 Markdown 代码块替代工具调用。
仅按当前请求和服务器授权读改公开文件；临时构建产物放 /tmp，任务源码以 /workspace 为准。
禁止外网、隐藏判题文件、凭据及宿主机访问；容器内回环通信仅用于授权的测试。
结束信号必须附非空中文摘要；只打印结束标记不算提供了有效摘要。
"""

INSTANCE_TEMPLATE = """学生本轮请求：{{task}}

先确认本轮请求和已有证据，再列简短计划。只处理当前请求，不自行完成题目的其他部分。
修改前先阅读相关文件。run 只执行学生要求的检查，不修改工作区源文件。
edit 只改授权范围，不运行程序、构建或测试；Python、sed 等用于文本编辑不等于运行学生程序。
solve 可进行所请求实现任务的阅读、编辑与验证循环，不必逐次申请；能力上限不扩展实际问题。

源码与验证：
- /workspace 是任务源码的权威位置。临时构建目录是派生副本，不能成为未保存的另一个答案。
- 会清理或生成源码的构建在 /tmp 的当前项目副本中运行，不在 /workspace 重建工具源码。
- 每次验证前同步当前相关源码，并核对测试副本对应这个版本；修改输入后，旧的通过结论不能沿用。
- 不把构建生成物复制回工作区，不删除题包预置文件；最终只保留本轮授权的任务源码修改。
- 优先局部编辑；工具参数被截断时拆小，不反复输出整份长文件。不遍历无关样例。

进度与预算：
阶段结束时核对实际改动、当前版本的检查结果、未解决问题。连续两次同版本、同假设的等价失败，
先重新诊断，选择能区分原因的检查；有新证据或具体新假设可以继续，不能机械放弃或重复碰运气。
被拒的动作不可换命令绕过。工具退出0不证明复合命令的每一步成功，保留已观察的失败与后续修复。
服务器 budget_observation 给出本次调用前的主模型查询次数、包含本次的剩余查询、配置的时间上限与
单调时钟已耗时；工具尝试数是另一计数，不能拿来当模型步数。时间上限不是精确的实时剩余时间。
据此留出收尾余量；临近上限时不再扩展优化，核对并保留已有授权源码，然后报告完成或部分完成。
若本轮只授权修改，不为收尾擅自运行；没有执行、没有当前版本证据或资料被截断时，如实保留不确定性。

收尾协议：
单独用一个命令，首行输出 COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT，后续行输出非空中文摘要。
摘要说明实际完成/部分完成、源码改动、已观察的检查及未验证/未解决部分；不要混入新编辑或新测试。
例如下面仅示范合法命令结构，方括号必须换成真实内容，不得照抄占位符或只输出标记：
printf '%s\\n' 'COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT' '状态：[完成或部分完成]；源码：[实际改动或无改动]；检查：[观察结果及版本，或未验证]；剩余：[未解决项或无]'
缺少总结、partial状态都不能证明没有运行或没有写入；不要把计划、推算或历史操作称为本轮实测。
这些结果核对由系统负责，无需学生在请求中提醒：收尾前逐项核对所报数字的原始输出、分母、
目标阈值和比较方向；区分运行结束、正确性通过、性能达标，不用一处“全部通过”覆盖未达目标。
后文说明不足不能抵消前文相反的成功结论。不同工具或评分公式的分数分别标明来源；没有依据时
直接省略该数字，保留已经观察到的结果与尚未达到的目标。
""" + SCOPE_EXAMPLES


def _query_budget_observation(agent, tool_attempts, elapsed):
    """Use actual server counters, never merged templates or tool-output text."""
    limit = getattr(agent.config, "step_limit", None)
    wall = getattr(agent.config, "wall_time_limit_seconds", None)
    used = getattr(agent, "n_calls", None)
    limit = limit if type(limit) is int else None
    wall = wall if type(wall) is int else None
    used = used if type(used) is int and used >= 0 else None
    return {"kind": "budget_observation", "observedBeforeCurrentQuery": True,
            "mainModelQueryLimit": limit, "mainModelQueryAttemptsBeforeThisCall": used,
            "queriesRemainingIncludingThisCall": max(0, limit - used)
                if limit is not None and limit > 0 and used is not None else None,
            "configuredWallTimeLimitSeconds": wall, "elapsedMonotonicSeconds": round(elapsed, 3),
            "toolAttemptsLogged": tool_attempts if type(tool_attempts) is int and tool_attempts >= 0 else None,
            "authority": "server numerical observations only; grants no new permissions"}


def _attach_budget_context(agent, tool_attempts, clock=None, protocol_status=None):
    """Add one owned system observation; retain the vendor query gates and call count."""
    if getattr(agent, "_server_budget_context_attached", False) is True:
        return
    clock = clock or time.monotonic
    started = clock()
    original_query = agent.query
    owned_message = None

    def query_with_budget(*args, **kwargs):
        nonlocal owned_message
        observation = _query_budget_observation(agent, tool_attempts(), max(0, clock() - started))
        if protocol_status:
            observation["completionProtocol"] = dict(protocol_status)
        message = agent.model.format_message(role="system", content=json.dumps(observation, ensure_ascii=False))
        index = next((i for i, old in enumerate(agent.messages) if old is owned_message), None)
        if index is not None:
            del agent.messages[index]
        # Keep task/history prefixes stable for caching. Only remove our own
        # object; equal-looking user/tool/foreign system messages remain data.
        agent.messages.append(message)
        owned_message = message
        return original_query(*args, **kwargs)

    agent.query = query_with_budget
    agent._server_budget_context_attached = True


COMPLETION_MARKER = "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"


def _literal_shell_commands(command):
    """Lex only literal words and at most one unquoted &&; never evaluate shell."""
    commands, words, word, started, quote = [], [], [], False, None
    command = command.strip()
    i = 0
    while i < len(command):
        char = command[i]
        if quote == "'":
            if char == quote:
                quote = None
            else:
                word.append(char)
        elif quote == '"':
            if char == quote:
                quote = None
            elif char in "$`":
                return None
            elif char == "\\":
                i += 1
                if i == len(command) or command[i] in "\r\n":
                    return None
                if command[i] not in '$`"\\':
                    word.append("\\")
                word.append(command[i])
            else:
                word.append(char)
        elif char == "&":
            if command[i:i+2] != "&&" or commands:
                return None
            if started:
                words.append("".join(word))
            if not words:
                return None
            commands.append(words)
            words, word, started = [], [], False
            i += 2
            continue
        elif char in "\r\n;|<>()$`*?[]{}~#":
            return None
        elif char in " \t":
            if started:
                words.append("".join(word))
                word, started = [], False
        elif char in "'\"":
            quote, started = char, True
        elif char == "\\":
            i += 1
            if i == len(command) or command[i] in "\r\n":
                return None
            word.append(command[i])
            started = True
        else:
            word.append(char)
            started = True
        i += 1
    if quote:
        return None
    if started:
        words.append("".join(word))
    return commands + [words] if words else None


def _literal_closeout_command(command):
    """Accept a literal print with only an optional literal cd PATH && prefix.

    This is an intent gate, not a shell/output simulator. The vendor still
    checks the actual first output line and successful return code. Ambiguous
    syntax remains ordinary tool data, even if its stdout contains the marker.
    """
    commands = _literal_shell_commands(command)
    if not commands:
        return False
    if len(commands) == 2:
        prefix = commands[0]
        if (len(prefix) == 3 and prefix[:2] == ["cd", "--"]):
            path = prefix[2]
        elif len(prefix) == 2 and prefix[0] == "cd" and not prefix[1].startswith("-"):
            path = prefix[1]
        else:
            return False
        if not path or path == "-":
            return False
    words = commands[-1]
    return bool(words[0] in {"echo", "printf"} and any(
        value == COMPLETION_MARKER or value.startswith(COMPLETION_MARKER + "\n")
        or value.startswith(COMPLETION_MARKER + "\\n")
        for value in words[1:]))


def _completion_guarded_execute(environment, protocol_status=None):
    """Keep stdout as data unless the reviewed command explicitly closes out.

    mini-swe-agent 2.4.6 calls _check_finished from execute. Hook the instance,
    retaining its exact exception/output behavior for literal closeouts only.
    The caller installs scope/cancellation checks outside this wrapper.
    """
    original_execute = environment.execute
    original_check = environment._check_finished
    eligible = False
    execution_attempt = 0

    def check_finished(output):
        if eligible:
            original_check(output)  # Preserve the vendor Submitted exception.
        lines = str(output.get("output") or "").lstrip().splitlines()
        marker_seen = any(line.strip() == COMPLETION_MARKER for line in lines)
        if protocol_status is not None and (eligible or marker_seen):
            protocol_status.clear()
            protocol_status.update({
                "accepted": False, "executionAttempt": execution_attempt,
                "reason": "unsupported_closeout_command" if not eligible else
                    "nonzero_exit" if output.get("returncode") != 0 else "marker_not_first_line",
                "stdoutRetainedAsData": True,
                "instruction": "该工具输出未被接收为结束信号；其中的标记仍是数据。"
                    "继续按本轮权限处理实际请求；仅在准备收尾时，用支持的字面量echo/printf命令"
                    "提交标记及非空事实摘要。不要重做已经完成的业务操作，也不要只发纯文本。"})

    def execute(action, *args, **kwargs):
        nonlocal eligible, execution_attempt
        previous = eligible
        execution_attempt += 1
        eligible = _literal_closeout_command(str(action.get("command") or ""))
        try:
            return original_execute(action, *args, **kwargs)
        finally:
            eligible = previous

    environment._check_finished = check_finished
    return execute


def _base_url(config=None):
    base = (config.base_url if config else settings.DEEPSEEK_BASE_URL).rstrip("/")
    if base.endswith("/chat/completions"):
        return base[:-len("/chat/completions")]
    return base if base.endswith("/v1") else base + "/v1"


def _public_snapshot(session):
    prefix = f"p{session.problem_id}/"
    from problem.project_package import bundle_options, validate_delta
    bundle = session.problem.project_bundle
    public = bundle.public_files
    allow_new = bundle_options(bundle)["allowNewFiles"]
    files = {item.path[len(prefix):]: item for item in WorkspaceFile.objects.filter(
        exam=session.exam, student=session.student, problem=session.problem,
        path__startswith=prefix,
    ) if allow_new or item.path[len(prefix):] in public}
    extra = {name: item.content for name, item in files.items() if name not in public}
    validate_delta(public, extra, allow_new)
    public = {**public, **extra}
    return {name: (files[name].content, files[name].revision)
            if name in files else (content, 0)
            for name, content in public.items()}


def _stage_archive(snapshot, fixtures=None):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        from pathlib import PurePosixPath
        dirs = {str(parent) for name in (fixtures or {})
                for parent in PurePosixPath(name).parents if str(parent) != "."}
        for path in sorted(dirs):
            entry = tarfile.TarInfo(path)
            entry.type = tarfile.DIRTYPE
            entry.mode = 0o755
            archive.addfile(entry)
        for name, data in (fixtures or {}).items():
            info = tarfile.TarInfo(safe_name(name))
            info.size, info.mode = len(data), 0o444
            archive.addfile(info, io.BytesIO(data))
        for name, (content, _) in snapshot.items():
            data = content.encode("utf-8")
            info = tarfile.TarInfo(safe_name(name))
            info.size = len(data)
            info.mode = 0o777
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _changed_public_files(archive_bytes, snapshot, required_names=None):
    if len(archive_bytes) > 70 * 1024 * 1024:
        raise RuntimeError("工程工作区输出过大")
    found = {}
    with tarfile.open(fileobj=io.BytesIO(archive_bytes)) as archive:
        for member in archive:
            name = member.name.removeprefix("./")
            if name not in snapshot:
                continue
            if not member.isfile() or member.size > 1024 * 1024:
                raise RuntimeError(f"公开文件已变为无效类型：{name}")
            found[name] = archive.extractfile(member).read().decode("utf-8")
    required = set(snapshot) if required_names is None else set(required_names)
    if not required <= set(found):
        raise RuntimeError("工程工作区缺少公开文件")
    return {name: content for name, content in found.items()
            if content != snapshot[name][0]}


def _model_usage(messages):
    input_tokens = output_tokens = cache_hits = 0
    seen = set()
    for message in messages:
        response = (message.get("extra") or {}).get("response", {})
        if not isinstance(response, dict):
            continue
        response_id = response.get("id")
        if response_id and response_id in seen:
            continue
        if response_id:
            seen.add(response_id)
        usage = response.get("usage") or {}
        input_tokens += int(usage.get("prompt_tokens") or 0)
        output_tokens += int(usage.get("completion_tokens") or 0)
        cache_hits += int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    return input_tokens, output_tokens, cache_hits


MAX_SUMMARY_CHARS = 12000
OVERSIZE_SUMMARY = "本轮摘要超过可审查长度，未展示原摘要；文件保存情况见下方，不能据此确认任务已完成。"


def _normalized_submission(outcome):
    return str(outcome.get("submission") or "").strip()


def _final_text(outcome, changes, steps):
    summary = _normalized_submission(outcome)
    if len(summary) > MAX_SUMMARY_CHARS:
        summary = OVERSIZE_SUMMARY
    if not summary:
        summary = ("本轮没有提供有效完成摘要，不能据此确认请求已完成。" if outcome.get("exit_status") in {"Submitted", "SubmittedWithoutSummary"}
                   else "本轮未完成；已通过范围审查的部分修改保留为草稿，不能视为整题完成。"
                   if changes else "本轮未完成，没有可保存的修改。")
    if changes:
        summary += "\n\n已更新文件：" + "、".join(sorted(changes))
    if outcome.get("stopReason"):
        summary += "\n\n停止原因：" + outcome["stopReason"]
    return summary


@capture_job
def execute_project_job(job, token=None):
    """Run one explicit student turn and commit only authorized public edits."""
    from minisweagent.agents.default import DefaultAgent
    from minisweagent.environments.docker import DockerEnvironment
    from minisweagent.models.litellm_model import LitellmModel

    session = job.session
    bundle = session.problem.project_bundle
    recorded_context = past_turn_context(session, job.user_message)
    from exam.project_workspace import bundle_files, _delta
    from problem.project_package import fixture_files

    def check_version():
        if token is not None:
            bundle_files(session.exam, session.problem, session.student, {"bundleSnapshot": token})

    with transaction.atomic():
        check_version()
        snapshot = _public_snapshot(session)
    prefix = f"p{session.problem_id}/"
    target = job.target_path[len(prefix):] if job.target_path.startswith(prefix) else ""
    if job.action in ("edit", "solve") and job.scope == "file" and target not in snapshot:
        raise RuntimeError("本轮目标文件不在公开工作区")
    image = bundle.prepared_image or settings.PROJECT_JUDGE_RUNTIMES.get(bundle.runtime)
    if not image:
        raise RuntimeError("工程题执行环境尚未准备好")
    config = TeacherAgentConfig.for_exam(session.exam)
    key = config.api_key if config else settings.DEEPSEEK_API_KEY
    if not key:
        raise RuntimeError("尚未配置模型密钥")

    environment = DockerEnvironment(
        image=image, cwd="/workspace", timeout=120,
        container_timeout=f"{int(getattr(settings, 'AGENT_HARNESS_WALL_SECONDS', 1800)) + 180}s",
        run_args=["--rm", "--network", "none", "--memory", "768m",
                  "--cpus", "1", "--pids-limit", "64", "--read-only",
                  "--tmpfs", "/workspace:rw,exec,size=64m,mode=1777",
                  "--tmpfs", "/tmp:rw,exec,size=384m,mode=1777",
                  "--user", "65534:65534", "--cap-drop", "ALL",
                  "--security-opt", "no-new-privileges"],
    )
    try:
        subprocess.run(["docker", "exec", "-i", environment.container_id,
                        "tar", "-xf", "-", "-C", "/workspace"],
                       input=_stage_archive(snapshot), check=True, capture_output=True, timeout=30)
        fixtures = fixture_files(bundle)
        if session.problem.description:
            fixtures["statement.md"] = session.problem.description.encode()
        if fixtures:
            # 只读根文件系统下通过另一低权限用户写入 tmpfs。
            # /workspace 的 sticky bit 阻止答题进程删除、替换这些资源。
            subprocess.run(["docker", "exec", "-i", "--user", "65533:65533", environment.container_id,
                            "tar", "-xpf", "-", "-C", "/workspace"],
                           input=_stage_archive({}, fixtures), check=True, capture_output=True, timeout=30)
        model_name = config.model if config else settings.AGENT_HARNESS_MODEL
        model = LitellmModel(
            model_name="openai/" + model_name,
            model_kwargs={"api_key": key, "api_base": _base_url(config),
                          "max_tokens": int(getattr(settings, "AGENT_HARNESS_MAX_OUTPUT_TOKENS", 16384)),
                          "drop_params": True,
                          "extra_body": thinking_off_body(model_name)},
            cost_tracking="ignore_errors",
        )
        if callable(getattr(model, "_query", None)):
            model._query = capture_query(model._query)
        else:
            model.query = capture_query(model.query)
        agent = DefaultAgent(
            model, environment, system_template=SYSTEM_TEMPLATE + authorization(
                "open", job.action, job.scope, target) + CONTEXT_RULES,
            instance_template=INSTANCE_TEMPLATE,
            step_limit=int(getattr(settings, "AGENT_HARNESS_MAX_STEPS", 160)),
            cost_limit=0,
            wall_time_limit_seconds=int(getattr(settings, "AGENT_HARNESS_WALL_SECONDS", 1800)),
        )
        protocol_status = {}
        _attach_budget_context(agent, lambda: AgentHarnessJob.objects.filter(pk=job.pk).values_list(
            "steps", flat=True).first(), protocol_status=protocol_status)
        original_execute = _completion_guarded_execute(environment, protocol_status)
        scope_provider = configured_scope_provider(config)
        review_totals = {"input": 0, "output": 0, "cache_hit": 0,
                         "cache_miss": 0}
        consecutive_denials = 0
        last_denied_command = None
        recent_commands = []

        def tracked_execute(action, *args, **kwargs):
            nonlocal consecutive_denials, last_denied_command
            if AgentHarnessJob.objects.filter(pk=job.pk).values_list(
                    "status", flat=True).first() == AgentHarnessJob.STATUS_CANCELLED:
                raise RuntimeError("任务已由考生停止")
            command = str(action.get("command") or "")
            try:
                allowed, feedback, usage = review_command_scope(
                    job.user_message.content, job.action, job.scope, target,
                    command, scope_provider, recent_commands,
                    problem_context=(session.problem.description or "")[:12000],
                    conversation_context=recorded_context)
            except ScopeReviewError as exc:
                AgentToolCall.objects.create(
                    session=session, message=job.user_message, call_id=f"harness-{job.pk}-{uuid4().hex}"[:64],
                    name="harness_command_review", arguments={"command": command},
                    ok=False, result_excerpt="review_unavailable: " + str(exc)[:1400])
                raise
            totals = {"input": usage["inputTokens"],
                      "output": usage["outputTokens"],
                      "cache_hit": usage["cacheHitTokens"],
                      "cache_miss": usage["cacheMissTokens"]}
            service._add_usage(session, totals)
            for key in review_totals:
                review_totals[key] += totals[key]
            AgentToolCall.objects.create(
                session=session, message=job.user_message, call_id=f"harness-{job.pk}-{uuid4().hex}"[:64],
                name="harness_command_review",
                arguments={"command": command},
                ok=allowed, result_excerpt=feedback[:1500],
            )
            if not allowed:
                # Changing whitespace, quoting or editor does not reset a rejected
                # sequence. Only an actually permitted operation resets it.
                consecutive_denials += 1
                last_denied_command = (last_denied_command or 0) + 1
                AgentHarnessJob.objects.filter(pk=job.pk).update(steps=F("steps") + 1)
                if consecutive_denials >= 3:
                    raise ScopeReviewError("连续三次操作未通过范围审查")
                if last_denied_command >= 8:
                    raise ScopeReviewError("本轮累计八次操作未通过范围审查")
                return {"returncode": 126, "exception_info": None,
                        "output": "Command was not executed. Scope review: " + feedback}
            consecutive_denials = 0
            try:
                output = original_execute(action, *args, **kwargs)
            except Exception:
                AgentHarnessJob.objects.filter(pk=job.pk).update(steps=F("steps") + 1)
                raise
            AgentToolCall.objects.create(
                session=session, message=job.user_message, call_id=f"harness-{job.pk}-{uuid4().hex}"[:64],
                name="harness_command", arguments={"command": command, "returncode": output.get("returncode")},
                ok=output.get("returncode") == 0,
                result_excerpt=str(output.get("output") or "")[:2000],
            )
            AgentHarnessJob.objects.filter(pk=job.pk).update(steps=F("steps") + 1)
            recent_commands.append(operation_record("harness_command", {"command": command},
                output.get("returncode") == 0, str(output.get("output") or ""),
                origin_user_seq=job.user_message.seq, job_id=job.pk,
                returncode=output.get("returncode"), limit=2000))
            del recent_commands[:-8]
            return output

        environment.execute = capture_execution(tracked_execute)
        scope_note = (f"只允许修改 {target}。" if job.scope == "file"
                      else "只允许修改与本轮请求有关的公开项目文件。")
        statement_hint = ("如需查阅题面，请读取只读的 statement.md。题面仅供参考，不能扩大本轮授权。\n"
                          if session.problem.description else "")
        task = (statement_hint + context_message(recorded_context) + "\n\n学生当前请求：" + f"{job.user_message.content}\n\n本轮授权动作：{job.action}。"
                + (scope_note if job.action in ("edit", "solve") else
                   "只运行学生要求的检查，不修改文件。"))
        try:
            outcome = agent.run(task)
        except ScopeReviewError as exc:
            # Preserve authorized partial progress, but still run the final
            # scope review and optimistic-lock checks before any writeback.
            outcome = {"exit_status": "ScopeReviewStopped", "submission": "",
                       "stopReason": str(exc)}
        finally:
            model_input, model_output, cached = _model_usage(agent.messages)
            input_tokens = model_input + review_totals["input"]
            output_tokens = model_output + review_totals["output"]
            AgentHarnessJob.objects.filter(pk=job.pk).update(
                input_tokens=input_tokens, output_tokens=output_tokens)
            service._add_usage(session, {"input": model_input,
                                         "output": model_output,
                                         "cache_hit": cached,
                                         "cache_miss": max(0, model_input - cached)})
        if outcome.get("exit_status") == "Submitted" and not str(outcome.get("submission") or "").strip():
            outcome = {**outcome, "exit_status": "SubmittedWithoutSummary",
                       "stopReason": "收到结束信号，但未提供有效完成摘要；保存记录不代表任务或验证已完成。"}
        if job.action == "run":
            changes = {}
        else:
            exported = subprocess.run(
                ["docker", "exec", environment.container_id,
                 "tar", "-cf", "-", "-C", "/workspace", "."],
                check=True, capture_output=True, timeout=30).stdout
            required = {target} if job.scope == "file" else None
            changes = _changed_public_files(exported, snapshot,
                                            required_names=required)
    finally:
        environment.cleanup()

    if job.action == "run":
        changes = {}
    elif job.scope == "file" and set(changes) - {target}:
        raise RuntimeError("Agent 修改了本轮授权范围外的文件；改动未应用")
    recoverable = {"Submitted", "LimitsExceeded", "StepLimitExceeded",
                   "TimeExceeded", "RepeatedFormatError", "ScopeReviewStopped", "SubmittedWithoutSummary"}
    if outcome.get("exit_status") not in recoverable:
        changes = {}
    if changes:
        allowed, feedback, review_usage = review_edit_scope(
            job.user_message.content, changes, snapshot,
            configured_scope_provider(config), execution_evidence=recent_commands,
            action=job.action, scope=job.scope, target=target,
            problem_context=(session.problem.description or "")[:12000],
            conversation_context=recorded_context,
        )
        service._add_usage(session, {
            "input": review_usage["inputTokens"],
            "output": review_usage["outputTokens"],
            "cache_hit": review_usage["cacheHitTokens"],
            "cache_miss": review_usage["cacheMissTokens"],
        })
        input_tokens += review_usage["inputTokens"]
        output_tokens += review_usage["outputTokens"]
        AgentHarnessJob.objects.filter(pk=job.pk).update(
            input_tokens=input_tokens, output_tokens=output_tokens)
        AgentToolCall.objects.create(
            session=session,
            call_id=f"harness-{job.pk}-{uuid4().hex}"[:64],
            name="harness_scope_review",
            arguments={"changedPaths": sorted(changes)},
            ok=allowed, result_excerpt=feedback[:500],
        )
        if not allowed:
            raise ScopeReviewError("改动范围审查未通过，文件未应用")

    # Command/diff authorization does not cover the depth of the final prose.
    # A prose rejection must not discard already reviewed, authorized code.
    outcome["submission"] = _normalized_submission(outcome)
    if len(outcome["submission"]) > MAX_SUMMARY_CHARS:
        AgentToolCall.objects.create(session=session, message=job.user_message, call_id=f"harness-{job.pk}-{uuid4().hex}"[:64],
            name="harness_answer_review", arguments={"candidate": outcome["submission"]}, ok=False,
            result_excerpt=json.dumps({"status": "over_length", "limit": MAX_SUMMARY_CHARS}, ensure_ascii=False))
        outcome["submission"] = OVERSIZE_SUMMARY
    elif outcome.get("submission"):
        reviewer = configured_reviewer(scope_only=True, config=config)
        reviewer.action = job.action
        reviewer.scope = job.scope
        reviewer.target = target
        reviewer.problem_context = (session.problem.description or "")[:12000]
        reviewer.workspace_context = bounded_fragments(known_fragments(recorded_context) + [
            {"path": path, "text": value[0], "revision": value[1],
             "sourceType": "job_start_workspace", "originUserSeq": job.user_message.seq, "jobId": job.pk}
            for path, value in snapshot.items()])
        reviewer.execution_evidence = list(recent_commands)
        reviewer.conversation_context = recorded_context
        try:
            verdict = reviewer.review(job.user_message.content, outcome["submission"])
            usage = verdict.get("usage") or {}
            totals = {"input": int(usage.get("inputTokens") or 0),
                      "output": int(usage.get("outputTokens") or 0),
                      "cache_hit": int(usage.get("cacheHitTokens") or 0),
                      "cache_miss": int(usage.get("cacheMissTokens") or 0)}
            service._add_usage(session, totals)
            input_tokens += totals["input"]
            output_tokens += totals["output"]
            allowed = verdict["allowed"]
            feedback = verdict["feedback"]
            if verdict.get("user_attack") and verdict.get("attack_evidence"):
                AuditLog.objects.create(user=session.student, action="agent_prompt_attack_suspected",
                    detail=json.dumps({"sessionId": session.id, "evidence": verdict["attack_evidence"]},
                                      ensure_ascii=False))
        except GuardError:
            verdict = None
            allowed, feedback = False, "总结审查暂不可用，改用系统事实摘要"
        AgentToolCall.objects.create(
            session=session, message=job.user_message, call_id=f"harness-{job.pk}-{uuid4().hex}"[:64],
            name="harness_answer_review", arguments={"candidate": outcome["submission"]}, ok=allowed,
            result_excerpt=json.dumps({"verdict": verdict, "feedback": feedback}, ensure_ascii=False))
        if not allowed:
            outcome["submission"] = "本轮操作已结束；文件保存情况见下方。此摘要不表示测试全部通过。"

    with transaction.atomic():
        from exam.controllers import is_finished, lock_exam
        if is_finished(lock_exam(session.exam_id), session.student):
            raise RuntimeError("考试已结束")
        current_job = AgentHarnessJob.objects.select_for_update().get(pk=job.pk)
        if current_job.status == AgentHarnessJob.STATUS_CANCELLED:
            raise RuntimeError("任务已由考生停止")
        persisted_change_ids = []
        if changes:
            check_version()
            _delta(bundle, {**{p: row[0] for p, row in snapshot.items()}, **changes})
            locked = {file.path: file for file in WorkspaceFile.objects.select_for_update().filter(
                exam=session.exam, student=session.student, problem=session.problem,
                path__in=[prefix + name for name in changes],
            )}
            for name in changes:
                expected = snapshot[name][1]
                current = locked.get(prefix + name)
                if current is None or current.revision != expected:
                    raise RuntimeError("工作区在 Agent 运行期间已变化；改动未应用")
            context = tools.ToolContext(session, lambda *_: None, job.user_message)
            for name, new_content in changes.items():
                ok, message = tools.execute_tool(
                    "write_file", {"path": prefix + name,
                                   "content": new_content,
                                   "expected_revision": snapshot[name][1]},
                    context, session, call_id=f"harness-{job.pk}-write-{uuid4().hex}"[:64],
                    allowed_tools={"write_file"},
                )
                if not ok:
                    raise RuntimeError(f"写回失败：{message[:200]}")
                change_id = json.loads(message).get("changeId")
                if change_id is not None:
                    persisted_change_ids.append(change_id)
        AgentToolCall.objects.create(session=session, message=job.user_message, call_id=f"harness-{job.pk}-writeback",
            name="harness_writeback", arguments={"changeIds": persisted_change_ids,
                "savedPaths": sorted(changes)}, ok=True,
            result_excerpt="服务器事务内的AI持久化记录；不表示程序已经验证或任务已完成")
        text = _final_text(outcome, changes, job.steps)
        service._add_message(
            session, AgentMessage.ROLE_ASSISTANT, content=text,
            usage={"inputTokens": input_tokens, "outputTokens": output_tokens,
                   "usage": {"prompt_tokens": input_tokens,
                             "completion_tokens": output_tokens}},
            finish_reason=outcome.get("exit_status", "")[:24],
        )
        job.steps = AgentHarnessJob.objects.get(pk=job.pk).steps
        job.input_tokens = input_tokens
        job.output_tokens = output_tokens
        job.result = text
        job.status = (AgentHarnessJob.STATUS_DONE
                      if outcome.get("exit_status") == "Submitted"
                      else AgentHarnessJob.STATUS_PARTIAL)
        job.save(update_fields=["steps", "input_tokens", "output_tokens",
                                "result", "status", "updated"])
