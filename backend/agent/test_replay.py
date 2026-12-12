"""完整调用捕获、考官权限、轻量列表及概述失效的回归。"""
import json

from django.test import SimpleTestCase, override_settings

from .invocation_recording import capture_provider, recording_turn
from .models import AgentInvocation, AgentMessage, AgentReplaySummary
from .providers import MockProvider
from .replay import build_replay, compact_call, digest, replay_for_session, session_metrics, fallback_call_summary
from .replay_summary import PROMPT_VERSION, ReplaySummaryError, checked_rows, checked_text, generate_replay_summary, turn_batches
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

    def test_tool_evidence_omits_configuration_and_unapproved_final_answer(self):
        from .review_evidence import call_evidence
        row = {"kind": "tool", "id": "1", "request": {"action": {"command": "make test", "debug": "私有"}},
               "response": {"output": "12 passed", "returncode": 0, "debug": "私有"}}
        result = call_evidence(row)["sections"][0]["text"]
        self.assertIn("make test", result)
        self.assertIn("12 passed", result)
        self.assertNotIn("私有", result)
        row["request"]["action"]["command"] = "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT; echo 私有"
        self.assertNotIn("私有", str(call_evidence(row)))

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

    def test_long_reply_preview_preserves_initial_claim_and_conclusion(self):
        raw = {"id": 1, "response": {"events": [{"type": "delta", "text": "开头" + "中" * 4000 + "结论"}]}}
        text = compact_call(raw)["text"]
        self.assertTrue(text.startswith("开头") and text.endswith("结论"))
        self.assertIn("中间内容省略", text)
        self.assertLessEqual(len(text), 3000)

    def test_later_questions_are_not_in_edit_or_run_batch(self):
        steps = [{"action": action, "writeRequests": []} for action in ("answer", "edit", "answer", "run", "answer")]
        self.assertEqual([len(batch) for batch in turn_batches(steps)], [1, 1, 1, 1, 1])

    def test_engineering_summary_sees_receipts_and_expands_only_details(self):
        from .replay import engineering_case
        from .replay_summary import PROJECT_TURN_PROMPT, turn_inputs
        replay = build_replay([{"id": 1, "content": "检查公开测试", "action": "run",
                                "jobResult": {"status": "done", "reply": "还有失败"}}], [],
                              session={"problemType": "engineering"})
        class Provider:
            def stream(self, messages, tools, max_tokens):
                yield {"type": "delta", "text": json.dumps({"turns": [
                    {"id": "1", "brief": "简" * 80, "expanded": "详" * 700}]})}

        result, attempts = generate_replay_summary(replay, [], provider=Provider())
        self.assertEqual(len(result["turns"][0]["expanded"]), 700)
        self.assertEqual(attempts[0]["messages"][0]["content"], PROJECT_TURN_PROMPT)
        replay["turns"][0]["calls"] = [{"id": "2", "kind": "tool"}]
        row = turn_inputs(replay, {"2": "运行公开测试"}, {"2": {"output": "1 failed", "returncode": 1}})[0]
        self.assertEqual(row["receipts"][0]["returncode"], 1)
        self.assertEqual(row["jobResult"]["reply"], "还有失败")
        self.assertTrue(engineering_case({"turns": [{"calls": [{"kind": "harness"}]}]}))
        self.assertFalse(engineering_case({"session": {"problemType": "algorithm"}}))

    def test_turn_limits_and_batch_order(self):
        replay = build_replay([{"id": n, "content": "检查当前实现"} for n in range(1, 7)], [])

        class Provider:
            sizes = []

            def stream(self, messages, tools, max_tokens):
                turns = json.loads(messages[1]["content"])["turns"]
                self.sizes.append(len(turns))
                rows = [{"id": turn["id"], "brief": "简" * 80, "expanded": "详" * 500}
                        for turn in reversed(turns)]
                yield {"type": "delta", "text": json.dumps({"turns": rows})}

        provider = Provider()
        result, attempts = generate_replay_summary(replay, [], provider=provider)
        self.assertEqual(provider.sizes, [4, 2])
        self.assertEqual([row["id"] for row in result["turns"]], [str(n) for n in range(1, 7)])
        self.assertEqual(len(attempts), 2)

    def test_turn_repair_only_requests_overflowing_fields(self):
        replay = build_replay([{"id": 1, "content": "核对当前实现"}], [])

        class Provider:
            def stream(self, messages, tools, max_tokens):
                inputs = json.loads(messages[1]["content"])
                if "turns" in inputs:
                    data = {"turns": [{"id": "1", "brief": "简" * 81, "expanded": "详" * 501}]}
                else:
                    data = {"rewrites": [{"id": row["id"], "text": "改" * 70} for row in inputs["rewrites"]]}
                yield {"type": "delta", "text": json.dumps(data)}

        result, attempts = generate_replay_summary(replay, [], provider=Provider())
        self.assertEqual(len(attempts), 2)
        for field in ("brief", "expanded"):
            self.assertEqual(result["turns"][0][field], "改" * 70)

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

    def test_generation_serializes_one_session_and_checks_job_owner(self):
        from unittest.mock import patch
        from .review_jobs import execute
        self.auth(self.teacher_token)
        base = f"/api/v1/agent/sessions/{self.session.pk}"
        with patch("agent.tasks.run_review_job.apply_async") as send:
            job = self.client.post(base + "/replay/summaries", {}, format="json").json()["jobId"]
            self.assertEqual(self.client.post(base + "/replay/summaries", {}, format="json").json()["jobId"], job)
            self.assertEqual(self.client.post(base + "/assessment", {}, format="json").status_code, 409)
            send.assert_called_once_with(args=[job], queue="agent", retry=False)
        with patch("agent.review_jobs.generate_replay_summary", return_value=({"turns": []}, [])) as generate:
            execute(job)
            execute(job)
            generate.assert_called_once()
        self.assertEqual(self.client.get(f"{base}/reviews/{job}").json()["status"], "done")
        self.assertEqual(self.session.replay_summaries.count(), 1)
        other = self.create_session(self.create_exam("open"))
        self.assertEqual(self.client.get(f"/api/v1/agent/sessions/{other.pk}/reviews/{job}").status_code, 404)

    def test_changed_session_cannot_publish_old_summary(self):
        from unittest.mock import patch
        from .review_jobs import execute

        def generate(*args):
            AgentMessage.objects.create(session=self.session, seq=2, role="user", content="换个思路")
            return {"turns": []}, []

        job = self.session.review_jobs.create(teacher=self.teacher, kind="summary", model="GLM-5.3")
        with patch("agent.review_jobs.generate_replay_summary", side_effect=generate):
            execute(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertFalse(self.session.replay_summaries.exists())

    def test_worker_rechecks_teacher_before_generation(self):
        from unittest.mock import patch
        from .review_jobs import execute
        job = self.session.review_jobs.create(teacher=self.teacher, kind="assessment", model="GLM-5.3")
        self.teacher.role = "admin"
        self.teacher.save(update_fields=["role"])
        with patch("agent.review_jobs.generate_assessment") as generate:
            execute(job.pk)
            generate.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")

    def test_review_index_counts_denials(self):
        from .models import AgentTurnRequest
        AgentTurnRequest.objects.create(session=self.session, request={"content": "整题代做"}, status=403)
        self.create_session(self.create_exam("open"))
        self.auth(self.teacher_token)
        result = self.client.get(f"/api/v1/exams/{self.exam.pk}/agent/reviews")
        self.assertIn("no-store", result["Cache-Control"])
        self.assertEqual(result.json()["sessions"], [{
            "sessionId": self.session.pk, "student": self.student.username, "nickname": self.student.nickname,
            "problem": self.problem.title, "level": self.session.get_level_display(), "rounds": 2,
        }])

    def test_settlement_requires_teacher_role_and_exam_ownership(self):
        base = f"/api/v1/agent/sessions/{self.session.pk}"
        reads = [f"/api/v1/exams/{self.exam.pk}/agent/reviews", base + "/replay",
                 base + "/assessment", base + "/replay/calls/1", base + "/reviews/1"]
        for role in ("student", "teacher", "admin"):
            self.student.role = role
            self.student.save(update_fields=["role"])
            self.auth(self.student_token)
            for path in reads:
                with self.subTest(role=role, path=path):
                    self.assertEqual(self.client.get(path).status_code, 403)
            for path in (base + "/assessment", base + "/replay/summaries"):
                with self.subTest(role=role, path=path):
                    self.assertEqual(self.client.post(path, {}, format="json").status_code, 403)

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

    def test_teacher_receives_delivered_answer_and_never_model_context(self):
        marker = "PRIVATE_SYSTEM_MARKER"
        self.auth(self.teacher_token)
        base = f"/api/v1/agent/sessions/{self.session.pk}"
        system = AgentMessage.objects.create(session=self.session, seq=2, role="system", content=marker)
        AgentMessage.objects.create(session=self.session, seq=3, role="assistant", content="实际答复",
                                    usage={"messages": marker})
        request = {"messages": [{"role": role, "content": marker} for role in ("system", "developer", "user")],
                   "tools": [{"description": marker}], "configuration": {"system_template": marker}}
        for kind in ("answer", "harness", "supervisor", "unknown"):
            record = AgentInvocation.objects.create(
                session=self.session, user_message=self.user_message, kind=kind, request=request,
                response={"events": [{"type": "delta", "text": json.dumps({"allowed": False, "why": marker})}],
                          "rawChunks": [marker], "reasoning_content": marker},
                issues=[{"code": "partial", "message": marker}], source=marker, error=marker)
            detail = self.client.get(f"{base}/replay/calls/{record.pk}")
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(set(detail.json()), {"id", "sections"})
            self.assertNotIn(marker, detail.content.decode())
            if kind == "supervisor":
                self.assertEqual(detail.json()["sections"][0]["text"], "拒绝")
            record.refresh_from_db()
            self.assertEqual(record.request, request)
        self.assertEqual(self.client.get(f"{base}/replay/calls/message-{system.pk}").status_code, 404)
        for path in ("transcript", "replay"):
            data = self.client.get(f"{base}/{path}")
            self.assertEqual(data.status_code, 200)
            self.assertIn("实际答复", data.content.decode())
            self.assertNotIn(marker, data.content.decode())

    def test_denial_detail_only_shows_status(self):
        from .models import AgentTurnRequest
        self.auth(self.teacher_token)
        event = AgentTurnRequest.objects.create(session=self.session, request={"content": "用户提问", "prompt": "私有"},
                                                response={"debug": "私有"}, status=403)
        detail = self.client.get(f"/api/v1/agent/sessions/{self.session.pk}/replay/calls/request-{event.pk}")
        self.assertEqual(detail.json()["sections"], [{"title": "请求处理结果", "text": "HTTP 403"}])

    def test_model_detail_includes_complete_correlated_tool_receipt(self):
        record = AgentInvocation.objects.create(session=self.session, user_message=self.user_message,
            kind='answer', response={'events': [{'type': 'tool_call', 'id': 'read-one', 'name': 'read_workspace'}]})
        output = '工具完整正文' * 5000
        AgentInvocation.objects.create(session=self.session, user_message=self.user_message, kind='tool',
            request={'tool_call_id': 'read-one', 'messages': ['私有']},
            response={'output': output, 'exception_info': '私有'})
        self.auth(self.teacher_token)
        response = self.client.get(f'/api/v1/agent/sessions/{self.session.pk}/replay/calls/{record.pk}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['sections'][0]['text'], output)
        self.assertNotIn("私有", response.content.decode())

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
            prompt_version='replay-v1', model='test', content=content)
        self.assertEqual(replay_for_session(self.session)['turns'][0]['summaryStatus'], 'pending')
        AgentReplaySummary.objects.create(session=self.session, input_hash=replay['inputHash'],
            prompt_version=PROMPT_VERSION, model='test', content=content)
        self.assertEqual(replay_for_session(self.session)['turns'][0]['summaryStatus'], 'ready')
        AgentMessage.objects.create(session=self.session, seq=2, role='user', content='再解释一步')
        updated = replay_for_session(self.session)
        self.assertEqual(updated['turns'][0]['summaryStatus'], 'pending')
        self.assertIn({'code': 'stale_summary'}, updated['issues'])
