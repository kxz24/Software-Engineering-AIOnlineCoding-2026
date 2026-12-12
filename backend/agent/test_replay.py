"""完整调用捕获、考官权限、轻量列表及概述失效的回归。"""
from django.test import SimpleTestCase, override_settings

from .invocation_recording import capture_provider, recording_turn
from .models import AgentInvocation, AgentMessage, AgentReplaySummary
from .providers import MockProvider
from .replay import build_replay, digest, replay_for_session, session_metrics, fallback_call_summary
from .replay_summary import ReplaySummaryError, checked_rows, checked_text
from .tests import AgentBaseTestCase


class ReplayMappingTests(SimpleTestCase):
    def test_archive_missing_response_and_timestamp_are_explicit(self):
        import importlib.util
        from pathlib import Path
        path = Path(__file__).resolve().parents[2] / 'tools/agent_review/import_trace.py'
        spec = importlib.util.spec_from_file_location('review_trace_import', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        rows = module.trace_calls({'providerCalls': [{'model': 'answer', 'messages': []}]}, 1, 'fixture')
        self.assertEqual({issue['code'] for issue in rows[0]['issues']},
                         {'missing_response', 'missing_call_timestamp', 'ambiguous_call_role'})

    def test_tool_without_shell_command_is_still_an_executor_receipt(self):
        row = {'id': 1, 'userId': 1, 'kind': 'tool', 'request': {'name': 'read_workspace'},
            'response': {'output': '已有文件正文', 'ok': True}}
        self.assertEqual(fallback_call_summary(row), '执行授权工具并记录实际返回结果')

    def test_metrics_exclude_supervisors_and_preserve_prompt_whitespace(self):
        users = [{"content": '甲\n  乙🙂'}]
        calls = [{"kind": 'harness', "response": {"usage": {'prompt_tokens': 40, 'completion_tokens': 10}}},
                 {"kind": 'answer', "response": {"events": [{'type': 'usage', 'inputTokens': 20, 'outputTokens': 5}]}},
                 {"kind": 'supervisor', "response": {"usage": {'prompt_tokens': 999, 'completion_tokens': 999}}},
                 {"kind": 'tool', "response": {}}]
        metrics = session_metrics(users, calls)
        self.assertEqual(metrics['codingTokens'], 75)
        self.assertEqual(metrics['modelActionRounds'], 2)
        self.assertEqual(metrics['userPromptCharacters'], len(users[0]['content']))

    def test_missing_usage_is_unknown_instead_of_zero(self):
        metrics = session_metrics([{'content': '读文件'}], [{'kind': 'answer', 'response': {}}])
        self.assertIsNone(metrics['codingTokens'])
        self.assertEqual(metrics['missingUsageCalls'], 1)

    def test_original_user_text_and_every_call_survive_mapping(self):
        text = '第一行\n  原样空格\n' + '长内容' * 1000
        calls = [{"id": i, "userId": 8, "kind": "harness", "request": {}, "response": {}}
                 for i in range(130)]
        replay = build_replay([{"id": 8, "content": text}], calls)
        self.assertEqual(replay['turns'][0]['userText'], text)
        self.assertEqual(len(replay['turns'][0]['calls']), 130)
        self.assertEqual(replay['turns'][0]['calls'][-1]['code'], 'H130')

    def test_unmapped_calls_are_reported_and_stale_summary_not_reused(self):
        replay = build_replay([{"id": 1, "content": '解释'}],
            [{"id": 20, "userId": 99}], summary={"inputHash": "old", "turns": []})
        self.assertEqual({issue['code'] for issue in replay['issues']}, {'unmapped_call', 'stale_summary'})
        self.assertEqual(replay['turns'][0]['summaryStatus'], 'pending')

    def test_summary_validator_rejects_omitted_call_and_defensive_writing(self):
        with self.assertRaises(ReplaySummaryError):
            checked_rows({'calls': [{'id': 'a', 'summary': '读取并核对当前工程配置文件'}]},
                         'calls', ['a', 'b'], {'summary': (10, 25)})
        with self.assertRaises(ReplaySummaryError):
            checked_text('初步探索了工程中可能存在的问题', 10, 25)


class ReplayStorageTests(AgentBaseTestCase):
    def setUp(self):
        super().setUp()
        self.session = self.create_session()
        self.user_message = AgentMessage.objects.create(session=self.session, seq=1,
            role='user', content='解释当前程序')

    def test_complete_output_and_request_are_recorded_without_credentials(self):
        body = '完整输出' * 10000
        with override_settings(DEEPSEEK_API_KEY='private-key-for-recording-test'):
            with recording_turn(self.session, self.user_message):
                list(MockProvider(reply=body).stream(
                    [{'role': 'user', 'content': 'private-key-for-recording-test'}], []))
        record = AgentInvocation.objects.get(session=self.session)
        self.assertEqual(record.response['events'][0]['text'], body)
        self.assertEqual(record.request['messages'][0]['content'], '[REDACTED]')
        self.assertTrue(record.payload_hash)
        self.assertIsNotNone(record.finished)

    def test_partial_stream_error_is_preserved_and_context_does_not_leak(self):
        class Broken:
            model = 'broken'

            @capture_provider
            def stream(self, messages, tools):
                yield {'type': 'delta', 'text': '已返回的部分'}
                raise RuntimeError('断开')

        with self.assertRaises(RuntimeError), recording_turn(self.session, self.user_message):
            list(Broken().stream([], []))
        record = AgentInvocation.objects.get()
        self.assertIn('断开', record.error)
        self.assertEqual(record.response['events'][0]['text'], '已返回的部分')
        list(MockProvider().stream([], []))
        self.assertEqual(AgentInvocation.objects.count(), 1)

    def test_sse_consumer_mutation_does_not_change_captured_events(self):
        with recording_turn(self.session, self.user_message):
            for event in MockProvider(reply='解释').stream([], []):
                event.pop('type', None)
        self.assertEqual(AgentInvocation.objects.get().response['events'][0]['type'], 'delta')

    def test_teacher_detail_is_full_but_index_does_not_embed_payload(self):
        body = '原始长上下文' * 10000
        record = AgentInvocation.objects.create(session=self.session, user_message=self.user_message,
            kind='answer', request={'messages': [{'content': body}]}, response={'content': body},
            payload_hash=digest(body))
        self.auth(self.teacher_token)
        index = self.client.get(f'/api/v1/agent/sessions/{self.session.pk}/replay')
        self.assertEqual(index.status_code, 200)
        self.assertNotIn(body, index.content.decode())
        detail = self.client.get(f'/api/v1/agent/sessions/{self.session.pk}/replay/calls/{record.pk}')
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()['request']['messages'][0]['content'], body)
        self.auth(self.student_token)
        self.assertEqual(self.client.get(
            f'/api/v1/agent/sessions/{self.session.pk}/replay/calls/{record.pk}').status_code, 403)

    def test_model_detail_includes_complete_correlated_tool_receipt(self):
        record = AgentInvocation.objects.create(session=self.session, user_message=self.user_message,
            kind='answer', response={'events': [{'type': 'tool_call', 'id': 'read-one', 'name': 'read_workspace'}]})
        output = '工具完整正文' * 5000
        AgentInvocation.objects.create(session=self.session, user_message=self.user_message, kind='tool',
            request={'tool_call_id': 'read-one'}, response={'output': output})
        self.auth(self.teacher_token)
        response = self.client.get(f'/api/v1/agent/sessions/{self.session.pk}/replay/calls/{record.pk}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['toolResults'][0]['response']['output'], output)

    def test_other_teacher_and_call_from_other_session_are_not_readable(self):
        other = self.create_session(self.create_exam('limited'))
        other_message = AgentMessage.objects.create(session=other, seq=1, role='user', content='其他会话')
        record = AgentInvocation.objects.create(session=other, user_message=other_message, kind='answer')
        self.auth(self.teacher_token)
        self.assertEqual(self.client.get(
            f'/api/v1/agent/sessions/{self.session.pk}/replay/calls/{record.pk}').status_code, 404)
        self.session.exam.created_by = self.student
        self.session.exam.save(update_fields=['created_by'])
        self.assertEqual(self.client.get(f'/api/v1/agent/sessions/{self.session.pk}/replay').status_code, 403)

    def test_legacy_messages_have_explicit_missing_request_issue(self):
        AgentMessage.objects.create(session=self.session, seq=2, role='assistant', content='已有回答')
        replay = replay_for_session(self.session)
        self.assertEqual(replay['issues'][0]['code'], 'legacy_capture')
        self.assertEqual(replay['turns'][0]['calls'][0]['kind'], 'legacy_message')

    def test_new_user_turn_invalidates_summary_without_rewriting_original_text(self):
        replay = replay_for_session(self.session)
        content = {'inputHash': replay['inputHash'], 'turns': [{
            'id': str(self.user_message.pk), 'brief': '读取当前文件并解释程序已有行为',
            'expanded': '详细概述', 'calls': []}]}
        AgentReplaySummary.objects.create(session=self.session, input_hash=replay['inputHash'],
            prompt_version='test', model='test', content=content)
        self.assertEqual(replay_for_session(self.session)['turns'][0]['summaryStatus'], 'ready')
        AgentMessage.objects.create(session=self.session, seq=2, role='user', content='再解释一步')
        updated = replay_for_session(self.session)
        self.assertEqual(updated['turns'][0]['summaryStatus'], 'pending')
        self.assertIn({'code': 'stale_summary'}, updated['issues'])
