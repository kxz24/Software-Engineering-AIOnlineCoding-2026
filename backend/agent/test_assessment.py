"""评价证据、失败保留、隔离权限及更新失效的确定性回归。真实模型成绩另存 results。"""
import copy
import json
from unittest.mock import patch

from django.test import SimpleTestCase

from .assessment import (EDITOR_PROMPT, OVERVIEW_REPAIR_PROMPT, assessment_input,
                         assessment_material, generate_assessment, initial_assessment,
                         session_assessment_input, validate_assessment)
from .models import AgentAssessment, AgentMessage, AgentTurnRequest, UserWorkspaceEdit, CodeChange
from .replay import build_replay, replay_for_session
from .replay_summary import ReplaySummaryError
from .tests import AgentBaseTestCase


def source():
    return assessment_input(build_replay([{"id": 1, "content": "我先读代码，再按模块实现，并运行边界测试。"}], []), [])


def normal_report():
    return {"mode": "normal", "overview": "考生先读取工程状态，再按模块明确实现范围，最后要求运行边界测试，体现出任务拆解和验证意识。" * 4,
        "points": [{"dimension": "任务拆解", "point": "明确实现与验证顺序",
            "turnRefs": [1], "evidenceIds": ["u:1"], "quote": "我先读代码"}],
        "alertReason": "", "alertDetail": "", "turnRefs": [], "evidenceIds": [], "quote": "",
        "facts": {"broadDelegationTurns": [], "evasionTurns": []}}


class AssessmentContractTests(SimpleTestCase):
    def test_source_preserves_original_user_and_does_not_create_ai_contribution(self):
        value = source()
        self.assertEqual(value['evidence'][0]['text'], value['turns'][0]['userText'])
        self.assertEqual(value['turns'][0]['callEvidenceIds'], [])
        validate_assessment(normal_report(), value)

    def test_project_allows_six_evidenced_points_and_uses_distinct_editor(self):
        from .assessment import PROJECT_EDITOR_PROMPT, PROJECT_POINTS, PROJECT_PROSE
        data = source()
        data["session"]["problemType"] = "engineering"
        report = normal_report()
        report["points"] *= 6
        for model in ("Qwen3.6-Flash", "DeepSeek-V4-Pro-0813"):
            self.assertIn(PROJECT_POINTS, initial_assessment(data, model)[0])
            self.assertNotIn(PROJECT_POINTS, initial_assessment(source(), model)[0])

        class Provider:
            def stream(self, messages, tools, max_tokens):
                if messages[0]["content"] == PROJECT_PROSE:
                    notes = json.loads(messages[1]["content"])["notes"]
                    yield {"type": "delta", "text": json.dumps({"overview": report["overview"], "points": [
                        {"id": item["id"], "dimension": "他选择按模块分步实现",
                         "point": "他提出先检查现有代码，再按模块完成各自的任务，最后分别检查输入边界。"}
                        for item in reversed(notes)]})}
                    return
                edited = messages[0]["content"] == PROJECT_EDITOR_PROMPT
                yield {"type": "delta", "text": json.dumps(
                    {k: report[k] for k in ("overview", "points")} if edited else report)}

        result, attempts = generate_assessment(data, provider=Provider())
        self.assertEqual(len(result["report"]["points"]), 6)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(result["report"]["points"][0]["evidenceIds"], ["u:1"])
        self.assertEqual(result["report"]["points"][0]["quote"], data["turns"][0]["userText"])
        with self.assertRaises(ReplaySummaryError):
            validate_assessment(report, source())
        report["points"].append(report["points"][0])
        with self.assertRaises(ReplaySummaryError):
            validate_assessment(report, data)

    def test_project_prose_rejects_duplicate_and_preserves_evidence_mapping(self):
        from .assessment import polish_project_report
        data = source()
        data["session"]["problemType"] = "engineering"
        report = normal_report()
        report["points"].append({**report["points"][0], "quote": "按模块实现"})
        class Provider:
            def stream(self, messages, tools, max_tokens):
                ids = [2, 2] if len(messages) == 2 else [2, 1]
                yield {"type": "delta", "text": json.dumps({"overview": report["overview"], "points": [
                    {"id": n, "dimension": "他选择按模块分步实现" if n == 2 else "他先阅读了已有代码",
                     "point": "他提出先检查现有代码，再按模块完成各自的任务，最后分别检查输入边界。",
                     "turnRefs": [99], "evidenceIds": ["invented"]} for n in ids]})}
        attempts = []
        result = polish_project_report(report, data, Provider(), attempts)
        self.assertEqual([a["status"] for a in attempts], ["rejected", "accepted"])
        self.assertEqual(result["points"][1]["quote"], "按模块实现")
        self.assertEqual(result["points"][1]["turnRefs"], [1])
        self.assertEqual(result["points"][1]["evidenceIds"], ["u:1"])
        self.assertEqual(result["points"][0]["dimension"], "他先阅读了已有代码")

    def test_reference_length_is_accepted_without_rewrite(self):
        report = normal_report()
        report['overview'] = report['overview'][:144]

        class Provider:
            def stream(self, messages, tools, max_tokens):
                response = {key: report[key] for key in ('overview', 'points')} if messages[0]['content'] == EDITOR_PROMPT else report
                yield {'type': 'delta', 'text': json.dumps(response)}

        result, attempts = generate_assessment(source(), provider=Provider())
        self.assertEqual(len(attempts), 2)
        editor_input = json.loads(attempts[1]['messages'][1]['content'])
        self.assertEqual(editor_input['focus'], [1])
        self.assertNotIn(report["overview"], json.dumps(editor_input, ensure_ascii=False))
        self.assertEqual(result['report']['overview'], report['overview'])
        for length in (99, 246):
            report['overview'] = '评' * length
            with self.assertRaises(ReplaySummaryError):
                validate_assessment(report, source())

    def test_review_cannot_introduce_unknown_evidence(self):
        report = normal_report()

        class Provider:
            def stream(self, messages, tools, max_tokens):
                response = copy.deepcopy(report)
                if messages[0]["content"] == EDITOR_PROMPT:
                    response = {key: response[key] for key in ("overview", "points")}
                    response["points"][0]["evidenceIds"] = ["u:99"]
                yield {"type": "delta", "text": json.dumps(response)}

        with self.assertRaises(ReplaySummaryError) as caught:
            generate_assessment(source(), provider=Provider())
        self.assertEqual([a["status"] for a in caught.exception.attempts], ["accepted", "rejected", "rejected"])

    def test_overview_repair_explicitly_requests_json(self):
        self.assertIn("json", OVERVIEW_REPAIR_PROMPT.lower())

    def test_nonexistent_evidence_and_wrong_turn_are_rejected(self):
        for key, incorrect in (("evidenceIds", ["c:invented"]), ("turnRefs", [99]), ("quote", "从未说过的话")):
            report = normal_report()
            report['points'][0][key] = incorrect
            with self.assertRaises(ReplaySummaryError):
                validate_assessment(report, source())

    def test_model_actions_never_count_as_candidate_evidence(self):
        value = source()
        value["problem"] = "按题面要求实现程序。"
        value["evidence"].append({"id": "c:1", "actor": "answer", "turn": 1, "text": "交给我实现。"})
        material = assessment_material(value)
        self.assertEqual(material["timeline"][0]["candidate"]["id"], "u:1")
        self.assertEqual([r["id"] for r in material["timeline"][0]["AI"]], ["c:1"])
        self.assertEqual(material["problem"], value["problem"])
        report = normal_report()
        report["points"][0].update(evidenceIds=["c:1"], quote="交给我实现。")
        with self.assertRaisesRegex(ReplaySummaryError, "考生原话"):
            validate_assessment(report, value)

    def test_actor_view_preserves_turn_and_candidate_ownership(self):
        value = source()
        value["evidence"].append({"id": "c:1", "actor": "answer", "turn": 1, "text": "分析。"})
        _, separated = initial_assessment(value, "Qwen3.6-Flash")
        self.assertEqual([r["id"] for r in separated["candidateEvidence"]], ["u:1"])
        self.assertEqual(separated["assistantEvidence"][0]["turn"], 1)
        self.assertEqual(separated["assistantEvidence"][0]["id"], "c:1")
        _, ordered = initial_assessment(value, "GLM-5.3")
        self.assertEqual(ordered["timeline"][0]["candidate"]["id"], "u:1")
        self.assertEqual(ordered["timeline"][0]["AI"][0]["id"], "c:1")

    def test_alert_requires_referenced_fact(self):
        report = normal_report()
        report.update(mode="alert", overview="", points=[], alertReason="outsourcing",
                      alertDetail="只要求完成整个任务。" * 5, turnRefs=[1], evidenceIds=["u:1"], quote="我先读代码")
        with self.assertRaisesRegex(ReplaySummaryError, "对应类型"):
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
        report['points'][0].pop('quote')

        class Provider:
            model = 'fixture'
            calls = 0
            def stream(self, messages, tools, max_tokens=6000):
                self.calls += 1
                response = {key: report[key] for key in ('overview', 'points')} if self.calls == 3 else report
                yield {'type': 'delta', 'text': 'invalid' if self.calls == 1 else json.dumps(response, ensure_ascii=False)}
                yield {'type': 'done', 'finishReason': 'stop'}

        result, attempts = generate_assessment(source(), provider=Provider())
        self.assertEqual([a['status'] for a in attempts], ['rejected', 'accepted', 'accepted'])
        self.assertEqual(result['report']['points'][0]['quote'], source()['turns'][0]['userText'])


class AssessmentAccessTests(AgentBaseTestCase):
    def setUp(self):
        super().setUp()
        self.session = self.create_session()
        self.user = AgentMessage.objects.create(session=self.session, seq=1, role='user', content='先解释工程结构。')
        self.url = f'/api/v1/agent/sessions/{self.session.pk}/assessment'

    def test_latest_submission_scoped_to_this_student_exam_and_problem(self):
        from exam.models import Submission
        from .assessment import PROMPT_VERSION
        self.auth(self.teacher_token)
        self.assertEqual(self.client.get(self.url).json()["codeScore"], {"status": "unsubmitted"})
        self.exam.scoring_mode = "last"
        self.exam.save(update_fields=["scoring_mode"])
        self.exam.exam_problems.update(score=50)
        fields = dict(exam=self.exam, student=self.student, problem=self.problem,
                      status="judged", verdict="accepted", score=50)
        Submission.objects.create(**fields)
        first = session_assessment_input(self.session)
        AgentAssessment.objects.create(session=self.session, model="GLM-5.3", input_hash=first["inputHash"],
            prompt_version=PROMPT_VERSION, content={"report": normal_report()})
        current = Submission.objects.create(**{**fields, "score": 29, "verdict": "partial"},
                                            code="PRIVATE_SOURCE", judge_error="PRIVATE_ERROR")
        Submission.objects.create(**{**fields, "student": self.other_student})
        Submission.objects.create(**{**fields, "exam": self.create_exam("open")})
        other = type(self.problem).objects.get(pk=self.problem.pk)
        other.pk = None
        other.title = "另一道题"
        other.save()
        Submission.objects.create(**{**fields, "problem": other})
        data = self.client.get(self.url + "?model=GLM-5.3").json()
        self.assertIsNone(data["assessment"])
        self.assertEqual(data["codeScore"], {"status": "judged", "submissionId": current.pk,
                         "score": 29, "maxScore": 50, "verdict": "partial", "low": True})
        source = session_assessment_input(self.session)
        for model in ("GLM-5.3", "Qwen3.6-Flash", "DeepSeek-V4-Pro-0813"):
            prompt, material = initial_assessment(source, model)
            self.assertIn("officialCodeScore", prompt)
            self.assertEqual(material["officialCodeScore"]["score"], 29)
            self.assertNotIn("PRIVATE_", str(material))
        current.score = 30
        current.save(update_fields=["score"])
        revised = self.client.get(self.url).json()
        self.assertFalse(revised["codeScore"]["low"])
        self.assertNotEqual(revised["inputHash"], data["inputHash"])

    def test_unconfirmed_score_never_appears_as_zero_or_previous_grade(self):
        from exam.models import Submission
        self.auth(self.teacher_token)
        self.exam.scoring_mode = "last"
        self.exam.save(update_fields=["scoring_mode"])
        fields = dict(exam=self.exam, student=self.student, problem=self.problem)
        Submission.objects.create(**fields, status="judged", verdict="accepted", score=100)
        current = Submission.objects.create(**fields)
        for status, verdict, review, expected in [
                ("pending", "", False, "pending"), ("judging", "", False, "judging"),
                ("failed", "system_error", True, "failed"), ("judged", "system_error", False, "failed"),
                ("judged", "partial", True, "review")]:
            Submission.objects.filter(pk=current.pk).update(status=status, verdict=verdict, needs_review=review)
            result = self.client.get(self.url).json()["codeScore"]
            self.assertEqual(result, {"status": expected, "submissionId": current.pk})
            self.assertNotIn("officialCodeScore", assessment_material(session_assessment_input(self.session)))
        Submission.objects.filter(pk=current.pk).update(status="judged", verdict="compile_error", needs_review=False)
        result = self.client.get(self.url).json()["codeScore"]
        self.assertEqual(result["score"], 0)
        self.assertTrue(result["low"])
        self.exam.exam_problems.update(score=0)
        self.assertFalse(self.client.get(self.url).json()["codeScore"]["low"])

    def test_project_edits_show_real_change_beyond_initial_excerpt(self):
        from .models import AgentHarnessJob
        problem = self.session.problem
        problem.type = problem.TYPE_ENGINEERING
        problem.save(update_fields=["type"])
        header = "# original\n" * 200
        UserWorkspaceEdit.objects.create(exam=self.session.exam, student=self.session.student,
            problem=problem, path="p1/module.py", before_text=header + "return False",
            after_text=header + "return True", revision_before=1, revision_after=2)
        job = AgentHarnessJob.objects.create(session=self.session, user_message=self.user,
            action="run", status="done", result="编译成功，测试未完成。")
        data = session_assessment_input(self.session)
        material = assessment_material(data)
        self.assertEqual(data["session"]["problemType"], "engineering")
        self.assertIn("+return True", material["changes"][0]["diff"])
        self.assertEqual(material["timeline"][0]["jobResult"]["reply"], job.result)
        job.result = "修改后的汇报"
        job.save()
        self.assertNotEqual(data["inputHash"], session_assessment_input(self.session)["inputHash"])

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
        from .review_jobs import execute
        with patch('agent.tasks.run_review_job.apply_async'):
            response = self.client.post(self.url, {}, format='json')
        self.assertEqual(response.status_code, 202)
        with patch('agent.review_jobs.generate_assessment', side_effect=ReplaySummaryError('校验失败', [{'status': 'rejected'}])):
            execute(response.json()['jobId'])
        self.assertEqual(self.session.review_jobs.get().status, 'failed')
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
