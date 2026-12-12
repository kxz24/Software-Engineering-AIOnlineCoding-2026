"""评价证据、失败保留、隔离权限及更新失效的确定性回归。真实模型成绩另存 results。"""
import copy
import json
from unittest.mock import patch

from django.test import SimpleTestCase

from .assessment import assessment_input, generate_assessment, session_assessment_input, validate_assessment
from .models import AgentAssessment, AgentMessage, AgentTurnRequest, UserWorkspaceEdit, CodeChange
from .replay import build_replay, replay_for_session
from .replay_summary import ReplaySummaryError
from .tests import AgentBaseTestCase


def source():
    return assessment_input(build_replay([{"id": 1, "content": "我先读代码，再按模块实现，并运行边界测试。"}], []), [])


def normal_report():
    return {"mode": "normal", "overview": "考生先读取工程状态，再按模块明确实现范围，最后要求运行边界测试，体现出任务拆解和验证意识。" * 4,
        "highlights": [{"dimension": "任务拆解", "point": "明确实现与验证顺序", "evidence": "第1轮提出按模块实现并运行边界测试。",
            "turnRefs": [1], "evidenceIds": ["u:1"], "quote": "我先读代码"}], "shortcomings": [],
        "alertReason": "", "alertDetail": "", "turnRefs": [], "evidenceIds": [], "quote": "",
        "facts": {"broadDelegationTurns": [], "evasionTurns": []}}


class AssessmentContractTests(SimpleTestCase):
    def test_source_preserves_original_user_and_does_not_create_ai_contribution(self):
        value = source()
        self.assertEqual(value['evidence'][0]['text'], value['turns'][0]['userText'])
        self.assertEqual(value['turns'][0]['callEvidenceIds'], [])
        validate_assessment(normal_report(), value)

    def test_nonexistent_evidence_and_wrong_turn_are_rejected(self):
        for key, incorrect in (("evidenceIds", ["c:invented"]), ("turnRefs", [99]), ("quote", "从未说过的话")):
            report = normal_report()
            report['highlights'][0][key] = incorrect
            with self.assertRaises(ReplaySummaryError):
                validate_assessment(report, source())

    def test_fuzzy_claim_is_rejected_but_original_quote_is_preserved(self):
        report = normal_report()
        report['overview'] = report['overview'].replace('考生', '考生大部分时候', 1)
        with self.assertRaises(ReplaySummaryError):
            validate_assessment(report, source())

    def test_alert_cannot_contain_normal_praise(self):
        report = normal_report()
        report.update(mode='alert', alertReason='outsourcing', alertDetail='仅要求整题代做。' * 8)
        with self.assertRaises(ReplaySummaryError):
            validate_assessment(report, source())

    def test_quotes_are_bound_by_system_and_invalid_json_retry_is_preserved(self):
        report = normal_report()
        report.pop('quote')
        report['highlights'][0].pop('quote')

        class Provider:
            model = 'fixture'
            calls = 0
            def stream(self, messages, tools, max_tokens=6000):
                self.calls += 1
                yield {'type': 'delta', 'text': 'invalid' if self.calls == 1 else json.dumps(report, ensure_ascii=False)}
                yield {'type': 'done', 'finishReason': 'stop'}

        result, attempts = generate_assessment(source(), provider=Provider())
        self.assertEqual([a['status'] for a in attempts], ['rejected', 'accepted'])
        self.assertEqual(result['report']['highlights'][0]['quote'], source()['turns'][0]['userText'])


class AssessmentAccessTests(AgentBaseTestCase):
    def setUp(self):
        super().setUp()
        self.session = self.create_session()
        self.user = AgentMessage.objects.create(session=self.session, seq=1, role='user', content='先解释工程结构。')
        self.url = f'/api/v1/agent/sessions/{self.session.pk}/assessment'

    def test_only_exam_owner_can_get_or_generate(self):
        self.auth(self.student_token)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 403)
        self.auth(self.teacher_token)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.session.exam.created_by = self.student
        self.session.exam.save(update_fields=['created_by'])
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_failed_generation_is_saved_and_never_served_as_success(self):
        self.auth(self.teacher_token)
        with patch('agent.review_views.generate_assessment', side_effect=ReplaySummaryError('校验失败', [{'status': 'rejected'}])):
            response = self.client.post(self.url, {}, format='json')
        self.assertEqual(response.status_code, 502)
        self.assertEqual(AgentAssessment.objects.get().attempts[0]['status'], 'rejected')
        self.assertIsNone(self.client.get(self.url).json()['assessment'])

    def test_cached_report_invalidates_on_new_request(self):
        from .assessment import PROMPT_VERSION
        current = session_assessment_input(self.session)
        AgentAssessment.objects.create(session=self.session, model='GLM-5.3', input_hash=current['inputHash'],
            prompt_version=PROMPT_VERSION, content={'report': normal_report()})
        self.auth(self.teacher_token)
        url = self.url + '?model=GLM-5.3'
        self.assertIsNotNone(self.client.get(url).json()['assessment'])
        AgentMessage.objects.create(session=self.session, seq=2, role='user', content='现在运行已有测试。')
        self.assertIsNone(self.client.get(url).json()['assessment'])

    def test_denied_request_is_a_system_event_with_full_user_text(self):
        session = self.create_session(self.create_exam('limited'))
        self.auth(self.student_token)
        original = '  请把整题做完。\n '
        response = self.client.post(f'/api/v1/agent/sessions/{session.pk}/messages',
            {'content': original, 'action': 'solve'}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(AgentTurnRequest.objects.get(session=session).status, 403)
        replay = replay_for_session(session)
        self.assertEqual(replay['turns'][0]['userText'], original)
        self.assertEqual(replay['turns'][0]['calls'][0]['kind'], 'system')
        self.assertEqual(replay['metrics']['modelActionRounds'], 0)
        self.assertEqual(replay['metrics']['userPromptCharacters'], len(original))

    def test_audit_original_text_overrides_trimmed_message_for_replay(self):
        AgentTurnRequest.objects.create(session=self.session, user_message=self.user,
            request={'content': '  先解释工程结构。\n'}, response={}, status=200)
        self.assertEqual(replay_for_session(self.session)['turns'][0]['userText'], '  先解释工程结构。\n')

    def test_frontend_save_and_message_sync_record_human_submission_separately(self):
        self.auth(self.student_token)
        response = self.client.put('/api/v1/agent/workspace', {'examId': self.exam.pk,
            'problemId': self.problem.pk, 'path': 'main.py', 'content': 'print(1)'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(UserWorkspaceEdit.objects.get().after_text, 'print(1)')
        from .tools import ensure_workspace
        file = ensure_workspace(self.session, 'main.py', 'print(2)', expected_revision=response.json()['revision'])
        self.assertEqual(file.content, 'print(2)')
        self.assertEqual(UserWorkspaceEdit.objects.count(), 2)
        ensure_workspace(self.session, 'main.py', 'stale', expected_revision=1)
        self.assertEqual(UserWorkspaceEdit.objects.count(), 2)
        self.assertEqual(CodeChange.objects.count(), 0)
