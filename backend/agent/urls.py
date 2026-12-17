from django.urls import path

from . import views
from .review_views import AssessmentView, ReviewIndexView, ReviewJobView, ReplayView, ReplayCallView, ReplaySummaryView

urlpatterns = [
    path("api/v1/agent/config", views.AgentConfigView.as_view(), name="agent_config"),
    path("api/v1/agent/sessions/<int:session_id>/reviews/<int:job_id>",
         ReviewJobView.as_view(), name="agent_review_job"),
    path("api/v1/exams/<int:exam_id>/agent/reviews", ReviewIndexView.as_view(), name="agent_review_index"),
    path("api/v1/agent/sessions/<int:session_id>/assessment", AssessmentView.as_view(), name="agent_assessment"),
    path("api/v1/agent/sessions/<int:session_id>/replay", ReplayView.as_view(), name="agent_replay"),
    path("api/v1/agent/sessions/<int:session_id>/replay/calls/<str:call_id>",
         ReplayCallView.as_view(), name="agent_replay_call"),
    path("api/v1/agent/sessions/<int:session_id>/replay/summaries",
         ReplaySummaryView.as_view(), name="agent_replay_summary"),
    path("api/v1/agent/capabilities", views.AgentCapabilitiesView.as_view(),
         name="agent_capabilities"),
    path("api/v1/agent/sessions", views.AgentSessionView.as_view(),
         name="agent_sessions"),
    path("api/v1/agent/sessions/<int:session_id>/messages",
         views.AgentMessagesView.as_view(), name="agent_messages"),
    path("api/v1/agent/sessions/<int:session_id>/jobs/<int:job_id>",
         views.AgentHarnessJobView.as_view(), name="agent_harness_job"),
    path("api/v1/agent/sessions/<int:session_id>/jobs/<int:job_id>/cancel",
         views.AgentHarnessJobCancelView.as_view(), name="agent_harness_job_cancel"),
    path("api/v1/agent/sessions/<int:session_id>/changes",
         views.AgentChangeListView.as_view(), name="agent_changes"),
    path("api/v1/agent/sessions/<int:session_id>/transcript",
         views.AgentSessionTranscriptView.as_view(), name="agent_transcript"),
    path("api/v1/agent/changes/<int:change_id>/revert",
         views.AgentChangeRevertView.as_view(), name="agent_change_revert"),
    path("api/v1/agent/workspace", views.AgentWorkspaceView.as_view(),
         name="agent_workspace"),
    path("api/v1/exams/<int:exam_id>/agent/sessions",
         views.AgentExamSessionsView.as_view(), name="agent_exam_sessions"),
    path("api/v1/exams/<int:exam_id>/agent/summary",
         views.AgentExamSummaryView.as_view(), name="agent_exam_summary"),
]
