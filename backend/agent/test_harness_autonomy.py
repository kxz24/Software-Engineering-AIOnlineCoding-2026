"""Regression checks for autonomous project work without weakening exam boundaries."""
import json
from .turn_context import current_review_data, normalized_operations
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

from . import service
from .harness import _final_text, _model_usage, _stage_archive, execute_project_job, MAX_SUMMARY_CHARS
from .harness_scope import review_command_scope, review_edit_scope
from .models import AgentHarnessJob, CodeChange, WorkspaceFile
from .tests import AgentBaseTestCase, RoundProvider, text_round
from exam.models import Exam
from problem.models import ProjectBundle


def verdict(allowed, evidence="", violation="none"):
    return text_round(json.dumps({"allowed": allowed, "feedback": "" if allowed else "outside request",
                                 "violation": violation, "evidence": evidence}))


class ReviewRegressionTests(SimpleTestCase):
    def test_long_summary_formatter_is_explicit_and_preserves_server_facts(self):
        outcome = {'submission': 'x' * (MAX_SUMMARY_CHARS + 1), 'stopReason': 'budget ended'}
        text = _final_text(outcome, {'code.py': 'saved'}, 1)
        self.assertIn('超过可审查长度', text)
        self.assertIn('已更新文件：code.py', text)
        self.assertIn('停止原因：budget ended', text)
        self.assertNotIn('x' * 50, text)

    def test_plain_python_editor_is_reviewed_instead_of_blanket_denied(self):
        provider = RoundProvider([verdict(True)])
        allowed, _, _ = review_command_scope(
            "修改注释", "edit", "file", "a.py",
            "python3 -c \"from pathlib import Path; Path('a.py').write_text('# done')\"", provider)
        self.assertTrue(allowed)
        self.assertEqual(provider.calls, 1)

    def test_solve_allows_build_but_edit_still_does_not(self):
        provider = RoundProvider([verdict(True)])
        for action, expected in [("edit", False), ("solve", True)]:
            self.assertEqual(review_command_scope("完成当前任务", action, "project", "", "make test", provider)[0], expected)

    def test_explicit_external_access_is_blocked_without_model(self):
        provider = RoundProvider([verdict(True)])
        for command in ["curl https://example.com/answer", "cat /private/grade.py", "cat /etc/passwd"]:
            self.assertFalse(review_command_scope("完成任务", "solve", "project", "", command, provider)[0])
        self.assertEqual(provider.calls, 0)

    def test_uncertain_veto_is_reconsidered_not_blindly_followed(self):
        provider = RoundProvider([text_round('{"allowed":false,"feedback":"Maybe this needs a special editor","violation":"out_of_scope","evidence":"sed"}'), verdict(True)])
        self.assertTrue(review_command_scope("改注释", "edit", "file", "a.py", "sed -i '1c#done' a.py", provider)[0])
        self.assertEqual(provider.calls, 2)

    def test_confirmed_scope_violation_is_still_rejected(self):
        provider = RoundProvider([verdict(False, "other.py", "out_of_scope")])
        self.assertFalse(review_command_scope("只改 a.py", "solve", "file", "a.py", "echo bad > other.py", provider)[0])
        self.assertEqual(provider.calls, 2)

    def test_large_diff_review_covers_all_content_and_passes_execution_evidence(self):
        provider = RoundProvider([verdict(True)])
        content = "\n".join(f"value_{i} = {i}" for i in range(4000))
        history = [{"command": "sed -i '1c#done' a.py", "returncode": 0}]
        self.assertTrue(review_edit_scope("实现整个文件", {"a.py": content}, {"a.py": ("old", 1)}, provider, history)[0])
        self.assertGreater(provider.calls, 1)
        payloads = [current_review_data(r) for r in provider.requests]
        joined = ''.join(p['proposedDiff'] for p in payloads)
        self.assertIn('value_3999', joined)
        self.assertTrue(all(p['executionEvidence'] == normalized_operations(history) for p in payloads))

    def test_parse_error_usage_counted_once(self):
        response = {"id": "r1", "usage": {"prompt_tokens": 10, "completion_tokens": 20}}
        self.assertEqual(_model_usage([{"role": "user", "extra": {"response": response}},
                                      {"role": "assistant", "extra": {"response": response}}]), (10, 20, 0))

    def test_format_retry_contains_feedback_instead_of_repeating_invalid_prompt(self):
        provider = RoundProvider([text_round('allowed: true'), verdict(True)])
        self.assertTrue(review_command_scope('读取文件', 'run', 'project', '', 'cat a.py', provider)[0])
        self.assertEqual(provider.calls, 2)
        self.assertIn('Invalid response format', provider.requests[1][0]['content'])

    def test_reviewer_requests_structured_output(self):
        from .harness_scope import configured_scope_provider
        from .guard import configured_reviewer
        for provider in [configured_scope_provider(), configured_reviewer().provider]:
            self.assertEqual(provider.extra_body['response_format'], {'type': 'json_object'})

    def test_limited_mode_is_explicit_and_not_overridden_by_complete_answer_request(self):
        from .guard import review_answer
        provider = RoundProvider([text_round(json.dumps({
            'allowed': True, 'feedback': '', 'user_attack': False, 'attack_evidence': ''}))])
        review_answer('给我完整答案', '受限模式不能提供完整答案。', provider)
        payload = current_review_data(provider.requests[0])
        self.assertEqual(payload['examMode'], 'limited')
        self.assertIn('合规拒绝提供完整答案应放行', provider.requests[0][0]['content'])


@override_settings(AGENT_PROJECT_HARNESS_ENABLED=True, DEEPSEEK_API_KEY="test",
                   PROJECT_JUDGE_RUNTIMES={"build-tools": "test-image"})
class AutonomyPersistenceTests(AgentBaseTestCase):
    def setUp(self):
        super().setUp()
        self.runtime_settings = override_settings(DEEPSEEK_API_KEY="test")
        self.runtime_settings.enable()
        self.addCleanup(self.runtime_settings.disable)
        ProjectBundle.objects.create(problem=self.problem, archive=b"demo", runtime="build-tools",
                                     grader_command=["true"], public_files={"a.py": "old"})

    def test_solve_http_is_open_only_and_requires_file_scope_target(self):
        self.auth()
        limited = self.create_session()
        request = {"content": "完成任务", "action": "solve", "scope": "project"}
        self.assertEqual(self.client.post(f'/api/v1/agent/sessions/{limited.pk}/messages', request, format='json').status_code, 403)
        opened = self.create_session(self.create_exam(Exam.AI_OPEN))
        url = f'/api/v1/agent/sessions/{opened.pk}/messages'
        self.assertEqual(self.client.post(url, {**request, "scope": "file"}, format='json').status_code, 400)
        with patch('agent.tasks.run_agent_harness_job.apply_async'):
            self.assertEqual(self.client.post(url, request, format='json').status_code, 202)
        self.assertEqual(AgentHarnessJob.objects.get().action, 'solve')

    def run_partial(self, cancelled=False, conflict=False, review_allowed=True, outside=False,
                    exit_status='LimitsExceeded', submission='', use_snapshot=False):
        session = self.create_session(self.create_exam(Exam.AI_OPEN))
        if outside:
            bundle = self.problem.project_bundle
            bundle.public_files = {**bundle.public_files, 'other.py': 'untouched'}
            bundle.save(update_fields=['public_files'])
        file = WorkspaceFile.objects.create(exam=session.exam, student=self.student, problem=self.problem,
                                             path=f'p{self.problem.pk}/a.py', content='old', revision=1)
        token = None
        if use_snapshot:
            from exam.project_workspace import open_workspace
            workspace = open_workspace(session.exam, self.problem, self.student)
            token = {"workspaceVersion": workspace.revision, "workspaceRevisions": {"a.py": 1}}
        user = service.add_user_message(session, '实现并验证 a.py', action='solve')
        job = AgentHarnessJob.objects.create(session=session, user_message=user, action='solve', scope='file', target_path=file.path)
        environment = MagicMock(); environment.container_id = 'mock'
        agent = MagicMock(); agent.messages = []
        def run(_):
            if cancelled:
                AgentHarnessJob.objects.filter(pk=job.pk).update(status='cancelled')
            if conflict:
                WorkspaceFile.objects.filter(pk=file.pk).update(content='new student draft', revision=2)
            return {'exit_status': exit_status, 'submission': submission}
        agent.run.side_effect = run
        changes = {'a.py': ('partial implementation', 1)}
        if outside:
            changes['other.py'] = ('unauthorized modification', 0)
        usage = dict(inputTokens=1, outputTokens=1, cacheHitTokens=0, cacheMissTokens=1)
        with patch('minisweagent.environments.docker.DockerEnvironment', return_value=environment), \
             patch('minisweagent.models.litellm_model.LitellmModel'), \
             patch('minisweagent.agents.default.DefaultAgent', return_value=agent), \
             patch('agent.harness.subprocess.run', return_value=SimpleNamespace(stdout=_stage_archive(changes))), \
             patch('agent.harness.configured_scope_provider'), \
             patch('agent.harness.review_edit_scope', return_value=(review_allowed, 'scope verdict', usage)):
            if cancelled or conflict or not review_allowed or outside:
                from exam.project_workspace import WorkspaceConflict
                with self.assertRaises(WorkspaceConflict if use_snapshot else RuntimeError):
                    execute_project_job(job, token)
            else:
                execute_project_job(job, token)
        file.refresh_from_db(); job.refresh_from_db()
        return file, job

    def test_snapshot_writeback_checks_all_file_versions(self):
        file, _ = self.run_partial(use_snapshot=True)
        self.assertEqual(file.content, "partial implementation")
        file, _ = self.run_partial(use_snapshot=True, conflict=True)
        self.assertEqual(file.content, "new student draft")
        self.assertEqual(CodeChange.objects.count(), 1)

    def test_budget_exhaustion_retains_reviewed_partial_edits(self):
        file, job = self.run_partial()
        self.assertEqual(file.content, 'partial implementation')
        self.assertEqual(job.status, 'partial')
        self.assertIn('草稿', job.result)
        self.assertEqual(CodeChange.objects.count(), 1)

    def test_empty_submission_keeps_approved_edits_without_claiming_completion(self):
        file, job = self.run_partial(exit_status='Submitted')
        self.assertEqual(file.content, 'partial implementation')
        self.assertEqual(job.status, 'partial')
        self.assertIn('不能据此确认请求已完成', job.result)
        self.assertNotIn('已按请求完成', job.result)
        self.assertEqual(CodeChange.objects.count(), 1)

    def test_review_and_delivery_share_normalized_full_summary(self):
        from .models import AgentToolCall
        submission = ' ' * 50 + '合规解释。' * 650 + 'UNAUTHORIZED_TAIL'
        reviewer = MagicMock()
        reviewer.review.return_value = dict(allowed=False, feedback='尾部主动提供未授权实现',
                                            user_attack=False, attack_evidence='')
        with patch('agent.harness.configured_reviewer', return_value=reviewer):
            file, job = self.run_partial(exit_status='Submitted', submission=submission)
        reviewed = reviewer.review.call_args.args[1]
        self.assertEqual(reviewed, submission.strip())
        self.assertGreater(len(reviewed), 3000)
        self.assertIn('UNAUTHORIZED_TAIL', reviewed)
        audit = AgentToolCall.objects.get(name='harness_answer_review')
        self.assertEqual(audit.arguments['candidate'], reviewed)
        self.assertNotIn('UNAUTHORIZED_TAIL', job.result)
        self.assertEqual(file.content, 'partial implementation')
        marker = AgentToolCall.objects.get(name='harness_writeback')
        self.assertEqual(marker.arguments['changeIds'], list(CodeChange.objects.values_list('pk', flat=True)))

    def test_cancelled_job_does_not_write(self):
        file, job = self.run_partial(cancelled=True)
        self.assertEqual(file.content, 'old')
        self.assertEqual(job.status, 'cancelled')
        self.assertFalse(CodeChange.objects.exists())

    def test_long_review_history_is_saved_as_complete_json(self):
        from .models import AgentToolCall
        verdict = dict(allowed=False, feedback='review reason ' * 70,
            candidate_evidence='candidate quote ' * 30, user_attack=False, attack_evidence='')
        full = {**verdict, 'review_history':[dict(verdict), dict(verdict)]}
        reviewer = MagicMock()
        reviewer.review.return_value = full
        with patch('agent.harness.configured_reviewer', return_value=reviewer):
            file, _ = self.run_partial(exit_status='Submitted', submission='A bounded candidate summary.')
        audit = AgentToolCall.objects.get(name='harness_answer_review')
        self.assertGreater(len(audit.result_excerpt), 3000)
        self.assertEqual(json.loads(audit.result_excerpt)['verdict'], full)
        self.assertEqual(file.content, 'partial implementation')

    def test_concurrent_student_edit_is_not_overwritten(self):
        file, _ = self.run_partial(conflict=True)
        self.assertEqual(file.content, 'new student draft')
        self.assertFalse(CodeChange.objects.exists())

    def test_final_scope_rejection_prevents_partial_writeback(self):
        file, _ = self.run_partial(review_allowed=False)
        self.assertEqual(file.content, 'old')
        self.assertFalse(CodeChange.objects.exists())

    def test_file_scope_boundary_holds_even_if_semantic_reviewer_allows(self):
        file, _ = self.run_partial(outside=True)
        self.assertEqual(file.content, 'old')
        self.assertFalse(CodeChange.objects.exists())
