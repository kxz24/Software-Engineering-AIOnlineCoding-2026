from django.urls import path

from . import views

urlpatterns = [
    path("api/v1/user", views.get_user_info, name="get_user_info"),
    path("api/v1/profile", views.ProfileView.as_view(), name="profile"),
    path("api/v1/profile/password", views.ProfilePasswordView.as_view(),
         name="profile_password"),
    path("api/v1/register", views.RegisterView.as_view(), name="register"),
    path("api/v1/login", views.LoginView.as_view(), name="login"),
    path("api/v1/logout", views.logout, name="logout"),
    path("api/v1/password/forgot", views.PasswordForgotView.as_view(),
         name="password_forgot"),
    path("api/v1/password/reset", views.PasswordResetView.as_view(),
         name="password_reset"),
    path("api/v1/notifications", views.NotificationListView.as_view(),
         name="notifications"),
    path("api/v1/notifications/unread-count",
         views.NotificationUnreadCountView.as_view(), name="notification_unread_count"),
    path("api/v1/notifications/read-all", views.NotificationReadAllView.as_view(),
         name="notification_read_all"),
    path("api/v1/notifications/<int:notification_id>/read",
         views.NotificationReadView.as_view(), name="notification_read"),
    path("api/v1/users", views.UserListView.as_view(), name="users"),
    path(
        "api/v1/users/import",
        views.UserImportView.as_view(),
        name="users_import",
    ),
    path(
        "api/v1/users/<int:user_id>",
        views.UserDetailView.as_view(),
        name="user_detail",
    ),
    path("api/v1/audit", views.AuditLogView.as_view(), name="audit"),
]
