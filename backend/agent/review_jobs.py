"""结算任务只向 agent 队列传递编号。评语、回放和失败尝试仍保存在原有表中。"""
from datetime import timedelta
import logging

from django.db import transaction
from django.utils import timezone

from .assessment import PROMPT_VERSION as ASSESSMENT_VERSION, generate_assessment, session_assessment_input
from .edit_replay import EDIT_VERSION, generate_edit_summaries
from .models import AgentAssessment, AgentReplaySummary, AgentSession, ReviewJob
from .replay import replay_for_session, session_records
from .replay_summary import PROMPT_VERSION, ReplaySummaryError, generate_replay_summary

logger = logging.getLogger(__name__)
ACTIVE = ("queued", "running")
MAX_AGE = timedelta(minutes=35)


def expire_jobs(session):
    session.review_jobs.filter(status__in=ACTIVE, created__lt=timezone.now() - MAX_AGE).update(
        status="failed", error="任务已超时，请重试。")


def enqueue(session, kind, model):
    from .tasks import run_review_job
    with transaction.atomic():
        AgentSession.objects.select_for_update().get(pk=session.pk)
        expire_jobs(session)
        active = session.review_jobs.filter(status__in=ACTIVE).first()
        if active:
            return active
        job = session.review_jobs.create(kind=kind, model=model, teacher_id=session.exam.created_by_id)
    try:
        run_review_job.apply_async(args=[job.pk], queue="agent", retry=False)
    except Exception:
        logger.exception("结算任务入队失败 job=%s", job.pk)
        ReviewJob.objects.filter(pk=job.pk, status="queued").update(
            status="failed", error="生成服务暂不可用，请稍后重试。")
        job.refresh_from_db()
    return job


def _save_edit_summaries(session, source, model):
    """与对话概述分开缓存，补录修改不需要重跑整段对话。"""
    fields = dict(session=session, input_hash=source["editHash"], model=model, prompt_version=EDIT_VERSION)
    try:
        content, attempts = generate_edit_summaries(source["edits"], model, session.problem.title)
    except ReplaySummaryError as exc:
        AgentReplaySummary.objects.create(**fields, attempts=exc.attempts)
        return False
    AgentReplaySummary.objects.create(**fields, content=content, attempts=attempts)
    return True


def execute(job_id):
    jobs = ReviewJob.objects.filter(pk=job_id)
    if not jobs.filter(status="queued").update(status="running"):
        return
    active = jobs.filter(status="running")
    try:
        job = jobs.select_related("session__exam__created_by", "session__student", "session__problem").get()
        session = job.session
        if (job.created < timezone.now() - MAX_AGE or session.exam.created_by_id != job.teacher_id
                or session.exam.created_by.role != "teacher"):
            active.update(status="failed", error="任务已过期或考试权限已变更。")
            return
        assessment = job.kind == "assessment"
        source_for = session_assessment_input if assessment else replay_for_session
        source = source_for(session)
        if not assessment and any(not edit["brief"] for edit in source.get("edits", [])):
            if not _save_edit_summaries(session, source, job.model):
                active.update(status="failed", error="代码修改概述生成失败，请重试。")
                return
            if source.get("summaryVersion"):
                if replay_for_session(session).get("editHash") != source["editHash"]:
                    active.update(status="failed", error="代码已更新，请刷新后重新生成。")
                else:
                    active.update(status="done")
                return
        results = AgentAssessment if assessment else AgentReplaySummary
        fields = dict(session=session, input_hash=source["inputHash"], model=job.model,
                      prompt_version=ASSESSMENT_VERSION if assessment else PROMPT_VERSION)
        try:
            if assessment:
                content, attempts = generate_assessment(source, job.model)
            else:
                _, records, _ = session_records(session)
                content, attempts = generate_replay_summary(source, records, job.model)
        except ReplaySummaryError as exc:
            results.objects.create(**fields, attempts=exc.attempts)
            active.update(status="failed", error="生成或校验失败，请检查模型配置后重试。")
            return
        current = source_for(session)
        if (current["inputHash"] != source["inputHash"] or current.get("editHash") != source.get("editHash")):
            active.update(status="failed", error="会话已更新，请刷新后重新生成。")
            return
        with transaction.atomic():
            if active.update(status="done"):
                results.objects.create(**fields, content=content, attempts=attempts)
    except Exception:
        logger.exception("结算任务失败 job=%s", job_id)
        active.update(status="failed", error="生成失败，请稍后重试。")
