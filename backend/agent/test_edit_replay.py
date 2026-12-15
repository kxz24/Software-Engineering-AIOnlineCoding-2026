"""教师回放中，代码保存独立于消息、工具和 AI 直接写入。"""
import json
from unittest.mock import patch

from .assessment import assessment_material, session_assessment_input
from .edit_replay import EDIT_VERSION, generate_edit_summaries
from .models import AgentMessage, AgentTurnRequest, UserWorkspaceEdit
from .replay import replay_for_session
from .replay_summary import PROMPT_VERSION
from .review_jobs import execute
from .tests import AgentBaseTestCase


class EditReplayTests(AgentBaseTestCase):
    def setUp(self):
        super().setUp()
        self.session = self.create_session()
        self.url = f"/api/v1/agent/sessions/{self.session.pk}/replay"
        self.auth(self.teacher_token)

    def message(self, text="解释", role="user"):
        return AgentMessage.objects.create(session=self.session, seq=self.session.messages.count() + 1,
                                           role=role, content=text)

    def save(self, before, after, path="main.py", student=None):
        return UserWorkspaceEdit.objects.create(
            exam=self.exam, problem=self.problem, student=student or self.student, path=path,
            before_text=before, after_text=after, revision_before=1, revision_after=2)

    def test_initial_snapshot_and_other_student_are_excluded_and_request_sync_precedes_turn(self):
        self.save("", "start")
        self.message()
        self.save("start", "intermediate")
        self.save("", "private", student=self.other_student)
        request = AgentTurnRequest.objects.create(session=self.session, request={"content": "运行"}, status=200)
        self.save("intermediate", "final")
        self.save("", "test", "tests.py")
        request.user_message = self.message("运行")
        request.save()
        self.save("final", "last")
        result = self.client.get(self.url).json()
        self.assertEqual([item["afterTurn"] for item in result["edits"]], [1, 2])
        changes = result["edits"][0]["changes"]
        self.assertEqual([item["path"] for item in changes], ["main.py", "tests.py"])
        self.assertIn("-start\n+final", changes[0]["diff"])
        self.assertNotIn("saveIds", result["edits"][0])
        self.assertEqual(result["metrics"]["dialogueRounds"], 2)
        self.assertEqual(result["metrics"]["userPromptCharacters"], 4)
        self.assertEqual(result["metrics"]["modelActionRounds"], 0)
        self.auth(self.student_token)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_same_timestamp_preserves_save_order(self):
        from django.utils import timezone
        with patch("django.utils.timezone.now", return_value=timezone.now()):
            self.save("", "starter")
            self.message()
            first = self.save("starter", "one")
            self.message()
            second = self.save("one", "two")
        events = replay_for_session(self.session)["edits"]
        self.assertEqual([e["saveIds"] for e in events], [[first.pk], [second.pk]])

    def test_reverted_save_and_direct_ai_writes_do_not_add_an_event(self):
        self.message()
        self.save("one", "two")
        self.save("two", "one")
        self.message("再试")
        self.assertNotIn("edits", replay_for_session(self.session))
        self.save("one", "mine")
        self.save("written by AI", "mine again")
        changes = replay_for_session(self.session)["edits"][0]["changes"]
        self.assertEqual(len(changes), 2)
        self.assertIn("-written by AI", changes[1]["diff"])
        self.assertNotIn("+written by AI", str(changes))

    def test_copy_is_recognized_only_from_prior_delivered_code(self):
        self.message()
        self.message("示例\n```python\nprint(2)\n```", "assistant")
        self.save("print(1)", "intermediate")
        self.save("intermediate", "print(2)\n")
        self.save("", "print(3)", "other.py")
        self.message()
        self.message("```python\nprint(3)\n```", "assistant")
        changes = self.client.get(self.url).json()["edits"][0]["changes"]
        self.assertTrue(changes[0]["matchesReply"])
        self.assertNotIn("matchesReply", changes[1])
        material = assessment_material(session_assessment_input(self.session))
        self.assertEqual(material["changes"][0]["afterTurn"], 1)
        self.assertNotIn("matchesReply", material["changes"][0])
        self.assertTrue(material["changes"][1]["matchesReply"])

    def test_project_editor_saves_create_one_event_including_add_and_delete(self):
        from exam.project_workspace import open_workspace, save_workspace
        workspace = open_workspace(self.exam, self.problem, self.student)
        initial = save_workspace(workspace, {"a.py": "old", "b.py": "old"}, {}, workspace.revision)
        self.message()
        saved = save_workspace(workspace, {"a.py": "new", "c.py": "new"},
                               {"a.py": 1, "b.py": 1}, initial["version"])
        save_workspace(workspace, {"a.py": "new", "c.py": "new"},
                       {"a.py": 2, "c.py": 1}, saved["version"])
        self.message()
        event, = replay_for_session(self.session)["edits"]
        self.assertEqual({c["path"] for c in event["changes"]}, {"a.py", "b.py", "c.py"})
        self.assertEqual(len(event["saveIds"]), 3)

    def test_backfill_cached_dialogue_and_invalidate_only_changed_edits(self):
        self.message()
        self.save("a", "b")
        self.message()
        original = replay_for_session(self.session)
        self.session.replay_summaries.create(input_hash=original["inputHash"], prompt_version=PROMPT_VERSION,
            model="GLM-5.3", content={"inputHash": original["inputHash"], "promptVersion": PROMPT_VERSION})
        job = self.session.review_jobs.create(teacher=self.teacher, kind="summary", model="GLM-5.3")

        class Provider:
            def stream(self, messages, tools, max_tokens):
                inputs = json.loads(messages[1]["content"])
                yield {"type": "delta", "text": json.dumps({"edits": [
                    {"id": inputs["edits"][0]["id"], "brief": "改变了默认值。"}]})}

        with patch("agent.edit_replay.provider_for", return_value=Provider()), \
                patch("agent.review_jobs.generate_replay_summary") as summary:
            execute(job.pk)
            summary.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, "done")
        self.assertEqual(self.client.get(self.url).json()["edits"][0]["brief"], "改变了默认值。")
        self.save("b", "c")
        updated = self.client.get(self.url).json()
        self.assertEqual(updated["summaryVersion"], PROMPT_VERSION)
        self.assertEqual(updated["edits"][-1]["brief"], "")
        self.assertEqual(self.session.replay_summaries.filter(prompt_version=EDIT_VERSION).count(), 1)

    def test_generation_batches_edits_and_retries_missing_id(self):
        class Provider:
            sizes = []

            def stream(self, messages, tools, max_tokens):
                inputs = json.loads(messages[1]["content"])
                rows = inputs["edits"]
                self.sizes.append(len(rows))
                if len(self.sizes) == 1:
                    rows = rows[1:]
                yield {"type": "delta", "text": json.dumps({"edits": [
                    {"id": row["id"], "brief": "删除旧的判断条件。"} for row in rows]})}

        events = [{"id": str(i), "changes": [{"path": "a.py", "diff": "-old"}]} for i in range(5)]
        provider = Provider()
        content, attempts = generate_edit_summaries(events, "test", "测试", provider=provider)
        self.assertEqual(provider.sizes, [4, 4, 1])
        self.assertEqual(len(content["edits"]), 5)
        self.assertEqual(attempts[0]["status"], "rejected")
