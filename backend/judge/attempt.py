"""判题结果只能由当前领取任务的 worker 写入。"""
from exam.models import Submission


class StaleAttempt(Exception):
    """本次判题已被重置或替代。"""


def finish_attempt(submission, **fields):
    # 调用方在同一事务中更新提交、明细及工程分数，过期时全部回滚。
    updated = Submission.objects.filter(
        pk=submission.pk, status=Submission.STATUS_JUDGING,
        judge_started_at=submission.judge_started_at,
    ).update(**fields)
    if not updated:
        raise StaleAttempt
