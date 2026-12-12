"""Asynchronous, explicitly authorized project harness runs."""

import logging

from celery import shared_task
from django.conf import settings

from .models import AgentHarnessJob

logger = logging.getLogger(__name__)


@shared_task(bind=True, time_limit=settings.AGENT_HARNESS_WALL_SECONDS + 300,
             soft_time_limit=settings.AGENT_HARNESS_WALL_SECONDS + 240)
def run_agent_harness_job(self, job_id, token=None):
    job = AgentHarnessJob.objects.select_related("session__problem").get(pk=job_id)
    started = AgentHarnessJob.objects.filter(
        pk=job_id, status=AgentHarnessJob.STATUS_QUEUED,
    ).update(status=AgentHarnessJob.STATUS_RUNNING)
    if not started:
        return
    job.status = AgentHarnessJob.STATUS_RUNNING
    try:
        from .harness import execute_project_job
        execute_project_job(job, token)
    except Exception as exc:
        logger.exception("工程 Agent 任务失败 job=%s", job_id)
        job.refresh_from_db()
        if job.status == AgentHarnessJob.STATUS_CANCELLED:
            return
        job.status = AgentHarnessJob.STATUS_FAILED
        from .harness_scope import ScopeReviewError
        from exam.project_workspace import WorkspaceConflict
        if isinstance(exc, WorkspaceConflict):
            job.error = "任务期间工作区已更新，未应用 AI 改动，请使用最新代码重试。"
        elif isinstance(exc, ScopeReviewError):
            job.error = "改动范围审查未通过，文件未应用。"
        else:
            job.error = "工程任务执行失败，请查看服务端日志后重试。"
        job.save(update_fields=["status", "error", "updated"])
        raise


@shared_task(time_limit=1800, soft_time_limit=1740, ignore_result=True)
def run_review_job(job_id):
    from .review_jobs import execute
    execute(job_id)
