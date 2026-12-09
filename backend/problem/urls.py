from django.urls import path

from . import views

urlpatterns = [
    path("api/v1/problems", views.ProblemListView.as_view(), name="problems"),
    path("api/v1/problems/samples/import", views.ProblemSampleImportView.as_view(),
         name="problem_samples_import"),
    path("api/v1/problems/import-project", views.ProjectImportView.as_view(), name="project_import"),
    path("api/v1/problems/<int:problem_id>/prepare", views.ProjectPreparationView.as_view(), name="project_prepare"),
    path(
        "api/v1/problems/<int:problem_id>",
        views.ProblemDetailView.as_view(),
        name="problem_detail",
    ),
]
