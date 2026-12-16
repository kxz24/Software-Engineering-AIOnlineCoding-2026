from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from datetime import timedelta
from exam.models import Exam
from rest_framework.test import APIClient

from utils.jwt import encrypt_password, verify_jwt

from .models import AuditLog, ClassMember, CourseClass, CourseMaterial, Notification, User

# Create your tests here.
# 测试代码见test文件夹，因为测试跨APP，所以放在根目录下
# 单 app 内的接口测试放在本文件，跨 app 的放根目录 test 文件夹


class BasicTestCase(TestCase):
    pass


class RegisterAPITestCase(TestCase):
    """
    POST /api/v1/register 注册接口
    """

    def setUp(self):
        self.client = APIClient()

    def test_register_student(self):
        """默认注册为学生，返回与登录一致的字段"""
        resp = self.client.post(
            "/api/v1/register",
            {"username": "2023012345", "password": "secret6", "nickname": "李同学"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["role"], "student")
        self.assertEqual(resp.json()["username"], "2023012345")
        self.assertTrue(resp.json()["jwt"])

        user = User.objects.get(username="2023012345")
        # 库里存的应是加密后的密码，而不是明文
        self.assertEqual(user.password, encrypt_password("secret6"))
        self.assertNotEqual(user.password, "secret6")

    def test_register_teacher_rejected(self):
        """公开注册拒绝教师角色，且不创建账号"""
        resp = self.client.post(
            "/api/v1/register",
            {
                "username": "liu_teacher",
                "password": "secret6",
                "nickname": "刘老师",
                "role": "teacher",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(User.objects.filter(username="liu_teacher").exists())

    def test_register_admin_rejected(self):
        """管理员不开放注册"""
        resp = self.client.post(
            "/api/v1/register",
            {
                "username": "hacker",
                "password": "secret6",
                "nickname": "越权",
                "role": "admin",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(User.objects.filter(username="hacker").exists())

    def test_register_duplicate_username(self):
        """用户名重复时返回 400"""
        body = {
            "username": "2023012345",
            "password": "secret6",
            "nickname": "李同学",
        }
        resp = self.client.post("/api/v1/register", body, format="json")
        self.assertEqual(resp.status_code, 201)
        resp = self.client.post("/api/v1/register", body, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("message", resp.json())

    def test_register_invalid_arguments(self):
        """缺字段 / 用户名过短 / 密码过短均返回 400"""
        cases = [
            {"username": "", "password": "secret6", "nickname": "李同学"},
            {"username": "ab", "password": "secret6", "nickname": "李同学"},
            {"username": "2023012345", "password": "123", "nickname": "李同学"},
            {"username": "2023012345", "password": "secret6", "nickname": ""},
        ]
        for body in cases:
            resp = self.client.post("/api/v1/register", body, format="json")
            self.assertEqual(resp.status_code, 400)

    def test_register_then_login(self):
        """注册后可用相同凭证登录，且注册下发的 JWT 能换取用户信息"""
        reg = self.client.post(
            "/api/v1/register",
            {"username": "2023012345", "password": "secret6", "nickname": "李同学"},
            format="json",
        )
        self.assertEqual(reg.status_code, 201)

        login = self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "secret6"},
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.json()["role"], "student")

        user_info = self.client.get(
            "/api/v1/user", HTTP_AUTHORIZATION=reg.json()["jwt"]
        )
        self.assertEqual(user_info.status_code, 200)
        self.assertEqual(user_info.json()["username"], "2023012345")

        # 错误密码不能登录
        bad = self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "wrong99"},
            format="json",
        )
        self.assertEqual(bad.status_code, 401)

    def test_register_jwt_payload(self):
        """JWT 载荷中带有用户 id 与角色"""
        reg = self.client.post(
            "/api/v1/register",
            {"username": "2023012345", "password": "secret6", "nickname": "李同学"},
            format="json",
        )
        payload = verify_jwt(reg.json()["jwt"])
        self.assertIsNotNone(payload)
        self.assertEqual(payload["user_id"], reg.json()["userId"])
        self.assertEqual(payload["role"], "student")


class AccountAdminAPITestCase(TestCase):
    """
    账号管理接口（GET/POST /api/v1/users、PATCH /api/v1/users/:id、
    POST /api/v1/users/import、GET /api/v1/audit）：仅管理员可用
    """

    def setUp(self):
        self.client = APIClient()
        # 直接建管理员，避免依赖注册接口（注册不开放 admin）
        User.objects.create(
            username="admin1",
            password=encrypt_password("secret6"),
            nickname="管理员",
            role=User.ROLE_ADMIN,
        )
        create_resp = self.client.patch(
            "/api/v1/login",
            {"username": "admin1", "password": "secret6"},
            format="json",
        )
        self.admin_token = create_resp.json()["jwt"]

        # 一个普通学生，用于验证权限与被编辑
        User.objects.create(
            username="2023012345",
            password=encrypt_password("secret6"),
            nickname="李同学",
            role=User.ROLE_STUDENT,
        )

    def auth(self, token=None):
        self.client.credentials(HTTP_AUTHORIZATION=token or self.admin_token)

    def test_rbac(self):
        """未登录 401；学生 / 教师访问账号接口 403；管理员 200"""
        self.assertEqual(self.client.get("/api/v1/users").status_code, 401)

        student_token = self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "secret6"},
            format="json",
        ).json()["jwt"]
        self.auth(student_token)
        self.assertEqual(self.client.get("/api/v1/users").status_code, 403)
        self.assertEqual(
            self.client.post("/api/v1/users/import", {"content": "a,b"}, format="json").status_code,
            403,
        )
        self.assertEqual(self.client.get("/api/v1/audit").status_code, 403)

        User.objects.create(
            username="teacher1",
            password=encrypt_password("secret6"),
            nickname="刘老师",
            role=User.ROLE_TEACHER,
        )
        teacher_token = self.client.patch(
            "/api/v1/login",
            {"username": "teacher1", "password": "secret6"},
            format="json",
        ).json()["jwt"]
        self.auth(teacher_token)
        self.assertEqual(self.client.get("/api/v1/users").status_code, 403)

        self.auth()
        self.assertEqual(self.client.get("/api/v1/users").status_code, 200)

    def test_list_filter(self):
        """列表按角色过滤、按关键字搜索"""
        self.auth()
        resp = self.client.get("/api/v1/users", {"role": "student"})
        usernames = [item["username"] for item in resp.json()["users"]]
        self.assertEqual(usernames, ["2023012345"])

        resp = self.client.get("/api/v1/users", {"keyword": "李"})
        self.assertEqual(resp.json()["users"][0]["nickname"], "李同学")

    def test_admin_create_user(self):
        """管理员可创建任意角色账号，重复账号返回 400"""
        self.auth()
        resp = self.client.post(
            "/api/v1/users",
            {
                "username": "teacher2",
                "nickname": "新老师",
                "password": "secret6",
                "role": "teacher",
                "email": "t2@tsinghua.edu.cn",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["role"], "teacher")

        # 用初始密码能登录
        login = self.client.patch(
            "/api/v1/login", {"username": "teacher2", "password": "secret6"}, format="json"
        )
        self.assertEqual(login.status_code, 200)

        # 重复创建
        resp = self.client.post(
            "/api/v1/users",
            {"username": "teacher2", "nickname": "重复", "password": "secret6"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_admin_update_user(self):
        """编辑姓名 / 角色 / 重置密码；不能修改自己的角色"""
        self.auth()
        student = User.objects.get(username="2023012345")

        resp = self.client.patch(
            f"/api/v1/users/{student.id}",
            {"nickname": "李同学（改名）", "role": "teacher", "password": "newsecret"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        student.refresh_from_db()
        self.assertEqual(student.nickname, "李同学（改名）")
        self.assertEqual(student.role, "teacher")

        login = self.client.patch(
            "/api/v1/login", {"username": "2023012345", "password": "newsecret"}, format="json"
        )
        self.assertEqual(login.status_code, 200)

        admin = User.objects.get(username="admin1")
        resp = self.client.patch(
            f"/api/v1/users/{admin.id}", {"role": "student"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

        self.assertEqual(
            self.client.patch("/api/v1/users/9999", {"nickname": "x"}, format="json").status_code,
            404,
        )

    def test_import_users(self):
        """批量导入：成功 / 重复 / 非法角色逐行给出明细，中文角色可用"""
        self.auth()
        csv_content = "\n".join(
            [
                "username,nickname,role",
                "2023010001,张三,student",
                "2023010002,李四,学生",
                "2023010001,重复账号,student",
                "2023010003,王五,boss",
                "ab,过短,student",
            ]
        )
        resp = self.client.post("/api/v1/users/import", {"content": csv_content}, format="json")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["created"], 2)
        self.assertEqual(body["total"], 5)

        by_user = {item["username"]: item for item in body["results"]}
        self.assertTrue(by_user["2023010002"]["ok"])  # 中文角色「学生」同样有效
        self.assertIn("角色", by_user["2023010003"]["message"])
        self.assertFalse(by_user["ab"]["ok"])

        # 同一账号出现两次：首行成功，重复行失败
        duplicates = [r for r in body["results"] if r["username"] == "2023010001"]
        self.assertEqual(len(duplicates), 2)
        self.assertTrue(duplicates[0]["ok"])
        self.assertFalse(duplicates[1]["ok"])

        # 导入的学生初始密码为账号本身
        login = self.client.patch(
            "/api/v1/login", {"username": "2023010001", "password": "2023010001"}, format="json"
        )
        self.assertEqual(login.status_code, 200)

    def test_audit_log(self):
        """登录 / 注册 / 账号操作写入审计日志，管理员可查询"""
        self.auth()
        self.client.post(
            "/api/v1/users",
            {"username": "teacher9", "nickname": "审计", "password": "secret6"},
            format="json",
        )
        student = User.objects.get(username="2023012345")
        self.client.patch(
            f"/api/v1/users/{student.id}", {"role": "student"}, format="json"
        )

        resp = self.client.get("/api/v1/audit")
        self.assertEqual(resp.status_code, 200)
        actions = [log["action"] for log in resp.json()["logs"]]
        # setUp 里的登录 + 上面两步操作至少各有一条
        self.assertIn("login", actions)
        self.assertIn("account.create", actions)
        self.assertIn("account.update", actions)

        # 审计记录真实落库
        self.assertTrue(AuditLog.objects.filter(action="account.create").exists())


class ProfileAPITestCase(TestCase):
    """个人中心：查看资料、本人修改资料与密码。"""

    def setUp(self):
        self.client = APIClient()
        self.student = User.objects.create(
            username="2023012345", password=encrypt_password("secret6"),
            nickname="李同学", role=User.ROLE_STUDENT, email="li@example.com",
        )
        self.other = User.objects.create(
            username="2023019999", password=encrypt_password("secret6"),
            nickname="王同学", role=User.ROLE_STUDENT,
        )
        self.token = self.login("2023012345")
        self.auth()

    def login(self, username, password="secret6"):
        resp = self.client.patch(
            "/api/v1/login", {"username": username, "password": password}, format="json"
        )
        return resp.json().get("jwt")

    def auth(self, token=None):
        self.client.credentials(HTTP_AUTHORIZATION=token or self.token)

    def test_profile_get(self):
        resp = self.client.get("/api/v1/profile")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["username"], "2023012345")
        self.assertEqual(body["role"], "student")
        self.assertEqual(body["status"], "active")
        self.assertIn("examSubmissions", body["stats"])
        self.assertIn("audits", body)

    def test_update_self(self):
        resp = self.client.patch(
            "/api/v1/profile",
            {"nickname": "李同学（新）", "email": "new@example.com"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual(self.student.nickname, "李同学（新）")
        self.assertEqual(self.student.email, "new@example.com")
        self.assertTrue(AuditLog.objects.filter(
            user=self.student, action="account.update_self"
        ).exists())

    def test_update_self_rejects_bad_email(self):
        resp = self.client.patch(
            "/api/v1/profile", {"email": "not-an-email"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

    def test_change_password(self):
        resp = self.client.patch(
            "/api/v1/profile/password",
            {"oldPassword": "secret6", "newPassword": "newpass8"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual(self.student.password, encrypt_password("newpass8"))

        # 新密码可以登录，旧密码失效
        self.auth()
        self.assertEqual(self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "secret6"}, format="json",
        ).status_code, 401)
        self.assertEqual(self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "newpass8"}, format="json",
        ).status_code, 200)

    def test_change_password_validation(self):
        self.auth()
        resp = self.client.patch(
            "/api/v1/profile/password",
            {"oldPassword": "wrong", "newPassword": "newpass8"}, format="json",
        )
        self.assertEqual(resp.status_code, 400)
        resp = self.client.patch(
            "/api/v1/profile/password",
            {"oldPassword": "secret6", "newPassword": "123"}, format="json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_profile_requires_login(self):
        self.client.credentials()
        self.assertEqual(self.client.get("/api/v1/profile").status_code, 401)
        self.assertEqual(
            self.client.patch("/api/v1/profile/password", {}, format="json").status_code,
            401,
        )


class RegisterEmailTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_with_email(self):
        resp = self.client.post(
            "/api/v1/register",
            {"username": "2023012345", "password": "secret6",
             "nickname": "李同学", "email": "li@example.com"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(User.objects.get(username="2023012345").email, "li@example.com")
        self.assertEqual(
            self.client.post(
                "/api/v1/register",
                {"username": "2023012346", "password": "secret6",
                 "nickname": "王同学", "email": "bad-email"},
                format="json",
            ).status_code,
            400,
        )


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", DEBUG=True)
class PasswordResetTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(
            username="2023012345", password=encrypt_password("secret6"),
            nickname="李同学", email="li@example.com",
        )

    def test_request_code_and_reset_password(self):
        resp = self.client.post(
            "/api/v1/password/forgot",
            {"username": "2023012345", "email": "li@example.com"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(len(body["debugCode"]), 6)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(body["debugCode"], mail.outbox[0].body)

        reset = self.client.post(
            "/api/v1/password/reset",
            {"username": "2023012345", "code": body["debugCode"],
             "newPassword": "newpass8"},
            format="json",
        )
        self.assertEqual(reset.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.password, encrypt_password("newpass8"))
        self.assertEqual(self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "newpass8"}, format="json",
        ).status_code, 200)
        self.assertEqual(self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "secret6"}, format="json",
        ).status_code, 401)

    def test_wrong_or_unknown_code_does_not_leak_account(self):
        resp = self.client.post(
            "/api/v1/password/forgot",
            {"username": "missing", "email": "missing@example.com"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("debugCode", resp.json())
        self.assertEqual(len(mail.outbox), 0)

        code = self.client.post(
            "/api/v1/password/forgot",
            {"username": "2023012345", "email": "li@example.com"},
            format="json",
        ).json()["debugCode"]
        wrong = self.client.post(
            "/api/v1/password/reset",
            {"username": "2023012345", "code": "000000" if code != "000000" else "111111",
             "newPassword": "newpass8"},
            format="json",
        )
        self.assertEqual(wrong.status_code, 400)


class NotificationAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(
            username="2023012345", password=encrypt_password("secret6"),
            nickname="李同学", role=User.ROLE_STUDENT,
        )
        self.other = User.objects.create(
            username="2023019999", password=encrypt_password("secret6"),
            nickname="王同学", role=User.ROLE_STUDENT,
        )
        self.token = self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "secret6"}, format="json",
        ).json()["jwt"]
        self.client.credentials(HTTP_AUTHORIZATION=self.token)

    def make_notification(self, title, read=False):
        return Notification.objects.create(
            user=self.user, actor=self.other, type=Notification.TYPE_SYSTEM,
            title=title, content="内容", link="/practice/1",
            read_at=None if not read else timezone.now(),
        )

    def test_list_count_read_and_read_all(self):
        self.make_notification("未读一")
        self.make_notification("未读二")
        self.make_notification("已读", read=True)

        body = self.client.get("/api/v1/notifications?page=1&pageSize=2").json()
        self.assertEqual(body["unreadCount"], 2)
        self.assertEqual(body["pagination"]["total"], 3)
        self.assertEqual(len(body["notifications"]), 2)

        item = next(entry for entry in body["notifications"] if not entry["read"])
        marked = self.client.patch(f"/api/v1/notifications/{item['id']}/read").json()
        self.assertEqual(marked["unreadCount"], 1)

        all_read = self.client.post("/api/v1/notifications/read-all").json()
        self.assertEqual(all_read["unreadCount"], 0)
        self.assertEqual(
            self.client.get("/api/v1/notifications/unread-count").json()["unreadCount"],
            0,
        )


class ClassAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.teacher = User.objects.create(
            username="teacher-class", password=encrypt_password("secret6"),
            nickname="刘老师", role=User.ROLE_TEACHER,
        )
        self.student = User.objects.create(
            username="2023012345", password=encrypt_password("secret6"),
            nickname="李同学", role=User.ROLE_STUDENT,
        )
        self.other = User.objects.create(
            username="2023019999", password=encrypt_password("secret6"),
            nickname="王同学", role=User.ROLE_STUDENT,
        )
        self.admin = User.objects.create(
            username="admin-class", password=encrypt_password("secret6"),
            nickname="管理员", role=User.ROLE_ADMIN,
        )
        self.teacher_token = self.login("teacher-class")
        self.student_token = self.login("2023012345")
        self.admin_token = self.login("admin-class")

    def login(self, username):
        return self.client.patch(
            "/api/v1/login",
            {"username": username, "password": "secret6"}, format="json",
        ).json()["jwt"]

    def auth(self, token=None):
        self.client.credentials(HTTP_AUTHORIZATION=token or self.teacher_token)

    def approve(self, class_id):
        self.auth(self.admin_token)
        response = self.client.patch(
            f"/api/v1/classes/{class_id}/approval", {"action": "approve"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_class_lists_have_bounded_queries_and_correct_counts(self):
        from .controllers import class_payload, list_classes, student_classes

        for i in range(3):
            course = CourseClass.objects.create(owner=self.teacher, name=f"课程{i}", invite_code=f"TEST{i}")
            course.members.add(self.student, self.other)
        with self.assertNumQueries(2):
            rows = [class_payload(c, detailed=True) for c in list_classes(self.teacher)]
        self.assertEqual([len(row["members"]) for row in rows], [2, 2, 2])
        with self.assertNumQueries(1):
            rows = [class_payload(c) for c in student_classes(self.student)]
        self.assertEqual([row["memberCount"] for row in rows], [2, 2, 2])
        with self.assertNumQueries(1):
            rows = [class_payload(c) for c in list_classes(self.teacher, detailed=False)]
        self.auth()
        self.assertEqual(self.client.get("/api/v1/classes?summary=1").json()["classes"], rows)
        self.assertNotIn("members", rows[0])
        self.assertEqual(rows[0]["memberCount"], 2)

    def test_teacher_create_class_and_student_join(self):
        self.auth()
        created = self.client.post(
            "/api/v1/classes", {"name": "软件工程 1 班"}, format="json"
        )
        self.assertEqual(created.status_code, 201)
        course_class = created.json()
        self.assertEqual(len(course_class["inviteCode"]), 8)
        self.assertEqual(course_class["status"], "pending")

        self.auth(self.student_token)
        pending_join = self.client.post(
            "/api/v1/classes/join", {"code": course_class["inviteCode"]}, format="json"
        )
        self.assertEqual(pending_join.status_code, 400)
        self.approve(course_class["id"])
        self.auth(self.student_token)
        joined = self.client.post(
            "/api/v1/classes/join", {"code": course_class["inviteCode"]}, format="json"
        )
        self.assertEqual(joined.status_code, 200)
        self.assertTrue(joined.json()["class"]["memberCount"] >= 0)
        self.assertTrue(
            ClassMember.objects.filter(
                course_class_id=course_class["id"], student=self.student
            ).exists()
        )
        # 重复加入保持幂等
        self.assertEqual(
            self.client.post("/api/v1/classes/join",
                             {"code": course_class["inviteCode"]}, format="json").status_code,
            200,
        )

    def test_teacher_add_remove_and_search_students(self):
        self.auth()
        course_class = self.client.post(
            "/api/v1/classes", {"name": "软件工程 2 班"}, format="json"
        ).json()
        pending_add = self.client.post(
            f"/api/v1/classes/{course_class['id']}/members",
            {"usernames": ["2023012345"]}, format="json",
        )
        self.assertEqual(pending_add.status_code, 400)
        self.approve(course_class["id"])
        self.auth()
        result = self.client.post(
            f"/api/v1/classes/{course_class['id']}/members",
            {"usernames": ["2023012345"]}, format="json",
        )
        self.assertEqual(result.status_code, 200)
        detail = self.client.get(f"/api/v1/classes/{course_class['id']}").json()
        self.assertEqual([item["username"] for item in detail["members"]], ["2023012345"])
        self.assertEqual(
            self.client.get("/api/v1/classes/students?keyword=202301").json()["students"][0]["username"],
            "2023012345",
        )
        removed = self.client.delete(
            f"/api/v1/classes/{course_class['id']}/members/{self.student.id}"
        )
        self.assertEqual(removed.status_code, 200)
        self.assertFalse(
            ClassMember.objects.filter(course_class_id=course_class["id"]).exists()
        )

    def test_student_cannot_manage_class_and_code_can_be_regenerated(self):
        self.auth()
        course_class = self.client.post(
            "/api/v1/classes", {"name": "软件工程 3 班"}, format="json"
        ).json()
        self.auth(self.student_token)
        self.assertEqual(
            self.client.post("/api/v1/classes", {"name": "x"}, format="json").status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/classes/{course_class['id']}/members",
                             {"usernames": ["2023019999"]}, format="json").status_code,
            403,
        )
        self.auth()
        old_code = course_class["inviteCode"]
        new_class = self.client.post(
            f"/api/v1/classes/{course_class['id']}/invite-code"
        ).json()
        self.assertNotEqual(new_class["inviteCode"], old_code)

    def test_student_class_list_only_contains_joined(self):
        self.auth()
        course_class = self.client.post(
            "/api/v1/classes", {"name": "软件工程 4 班"}, format="json"
        ).json()
        self.approve(course_class["id"])
        self.auth(self.student_token)
        self.assertEqual(self.client.get("/api/v1/classes").json()["classes"], [])
        self.client.post("/api/v1/classes/join", {"code": course_class["inviteCode"]}, format="json")
        classes = self.client.get("/api/v1/classes").json()["classes"]
        self.assertEqual([item["id"] for item in classes], [course_class["id"]])

    def test_only_admin_can_approve_course(self):
        self.auth()
        course_class = self.client.post(
            "/api/v1/classes", {"name": "待审批课程"}, format="json"
        ).json()
        denied = self.client.patch(
            f"/api/v1/classes/{course_class['id']}/approval",
            {"action": "approve"}, format="json",
        )
        self.assertEqual(denied.status_code, 403)
        rejected = self.approve(course_class["id"])
        self.assertEqual(rejected["status"], "approved")

    def test_invalid_code_and_other_teacher_class_permission(self):
        self.auth()
        first = self.client.post("/api/v1/classes", {"name": "一班"}, format="json").json()
        self.auth(self.student_token)
        self.assertEqual(
            self.client.post("/api/v1/classes/join", {"code": "BADCODE"}, format="json").status_code,
            400,
        )
        self.auth()
        self.assertEqual(
            self.client.post("/api/v1/classes/join", {"code": "BADCODE"}, format="json").status_code,
            403,
        )
        other_teacher = User.objects.create(
            username="teacher-other", password=encrypt_password("secret6"),
            nickname="王老师", role=User.ROLE_TEACHER,
        )
        self.auth(self.login(other_teacher.username))
        self.assertEqual(
            self.client.get(f"/api/v1/classes/{first['id']}").status_code, 403
        )
        self.assertEqual(
            self.client.post("/api/v1/classes", {"name": "二班"}, format="json").status_code,
            201,
        )


class ClassExamVisibilityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.teacher = User.objects.create(
            username="teacher-exam", password=encrypt_password("secret6"),
            nickname="刘老师", role=User.ROLE_TEACHER,
        )
        self.student = User.objects.create(
            username="2023012345", password=encrypt_password("secret6"),
            nickname="李同学", role=User.ROLE_STUDENT,
        )
        self.other = User.objects.create(
            username="2023019999", password=encrypt_password("secret6"),
            nickname="王同学", role=User.ROLE_STUDENT,
        )
        self.course_class = CourseClass.objects.create(
            name="软件工程（2026 秋）", owner=self.teacher, invite_code="CLASS001",
        )
        self.course_class.members.add(self.student)
        now = timezone.now()
        self.exam = Exam.objects.create(
            title="课程考试", created_by=self.teacher, course_class=self.course_class,
            status=Exam.STATUS_PUBLISHED, start_time=now, end_time=now + timedelta(hours=1),
        )
        self.teacher_token = self.client.patch(
            "/api/v1/login", {"username": "teacher-exam", "password": "secret6"},
            format="json",
        ).json()["jwt"]
        self.student_token = self.client.patch(
            "/api/v1/login", {"username": "2023012345", "password": "secret6"},
            format="json",
        ).json()["jwt"]
        self.other_token = self.client.patch(
            "/api/v1/login", {"username": "2023019999", "password": "secret6"},
            format="json",
        ).json()["jwt"]

    def test_class_membership_controls_exam_visibility(self):
        self.client.credentials(HTTP_AUTHORIZATION=self.student_token)
        visible = self.client.get("/api/v1/my/exams").json()["exams"]
        self.assertEqual([item["id"] for item in visible], [self.exam.id])
        self.assertEqual(visible[0]["className"], "软件工程（2026 秋）")

        self.client.credentials(HTTP_AUTHORIZATION=self.other_token)
        self.assertEqual(self.client.get("/api/v1/my/exams").json()["exams"], [])
        self.assertEqual(
            self.client.get(f"/api/v1/my/exams/{self.exam.id}").status_code, 403
        )

    def test_create_exam_with_class(self):
        self.client.credentials(HTTP_AUTHORIZATION=self.teacher_token)
        created = self.client.post(
            "/api/v1/exams",
            {"title": "新考试", "classId": self.course_class.id}, format="json",
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["classId"], self.course_class.id)
        self.assertEqual(created.json()["className"], "软件工程（2026 秋）")

    def test_pending_course_cannot_be_used_for_exam(self):
        self.course_class.status = CourseClass.STATUS_PENDING
        self.course_class.save(update_fields=["status"])
        self.client.credentials(HTTP_AUTHORIZATION=self.teacher_token)
        response = self.client.post(
            "/api/v1/exams",
            {"title": "待审批课程考试", "classId": self.course_class.id}, format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("审批", response.json()["message"])

    def test_teacher_cannot_use_other_teacher_class(self):
        other_teacher = User.objects.create(
            username="teacher-other-exam", password=encrypt_password("secret6"),
            nickname="王老师", role=User.ROLE_TEACHER,
        )
        self.client.credentials(HTTP_AUTHORIZATION=self.client.patch(
            "/api/v1/login",
            {"username": "teacher-other-exam", "password": "secret6"}, format="json",
        ).json()["jwt"])
        response = self.client.post(
            "/api/v1/exams",
            {"title": "越权考试", "classId": self.course_class.id}, format="json",
        )
        self.assertEqual(response.status_code, 400)


class CreateAdminTests(TestCase):
    def test_initial_admin_cannot_replace_existing_user(self):
        from django.core.management import call_command, CommandError
        from unittest.mock import patch

        with patch("user.management.commands.create_admin.getpass", side_effect=["secret6", "secret6"]):
            call_command("create_admin", "teacheradmin")
            with self.assertRaises(CommandError):
                call_command("create_admin", "teacheradmin")
        self.assertEqual(User.objects.get(username="teacheradmin").role, User.ROLE_ADMIN)


class CourseMaterialAndStatsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.teacher = User.objects.create(
            username="teacher-material", password=encrypt_password("secret6"),
            nickname="刘老师", role=User.ROLE_TEACHER,
        )
        self.student = User.objects.create(
            username="2023012345", password=encrypt_password("secret6"),
            nickname="李同学", role=User.ROLE_STUDENT,
        )
        self.other = User.objects.create(
            username="2023019999", password=encrypt_password("secret6"),
            nickname="王同学", role=User.ROLE_STUDENT,
        )
        self.course = CourseClass.objects.create(
            name="软件工程（2026 秋）", owner=self.teacher, invite_code="MAT001",
            status=CourseClass.STATUS_APPROVED,
        )
        self.course.members.add(self.student)
        self.teacher_token = self.client.patch(
            "/api/v1/login",
            {"username": "teacher-material", "password": "secret6"}, format="json",
        ).json()["jwt"]
        self.student_token = self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "secret6"}, format="json",
        ).json()["jwt"]

    def test_material_crud_and_member_access(self):
        self.client.credentials(HTTP_AUTHORIZATION=self.teacher_token)
        created = self.client.post(
            f"/api/v1/classes/{self.course.id}/materials",
            {"title": "课程大纲", "url": "https://example.com/syllabus",
             "description": "教学安排"}, format="json",
        )
        self.assertEqual(created.status_code, 201)

        self.client.credentials(HTTP_AUTHORIZATION=self.student_token)
        listed = self.client.get(f"/api/v1/classes/{self.course.id}/materials")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["materials"]), 1)
        self.assertNotIn("inviteCode", listed.json()["course"])

        self.client.patch(
            "/api/v1/login",
            {"username": "2023012345", "password": "secret6"}, format="json",
        )
        other_login = self.client.patch(
            "/api/v1/login",
            {"username": "2023019999", "password": "secret6"}, format="json",
        ).json()["jwt"]
        self.client.credentials(HTTP_AUTHORIZATION=other_login)
        self.assertEqual(
            self.client.get(f"/api/v1/classes/{self.course.id}/materials").status_code, 403
        )

        self.client.credentials(HTTP_AUTHORIZATION=self.teacher_token)
        deleted = self.client.delete(
            f"/api/v1/classes/{self.course.id}/materials/{created.json()['id']}"
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(CourseMaterial.objects.filter(course=self.course).exists())

    def test_material_file_upload_and_download(self):
        self.client.credentials(HTTP_AUTHORIZATION=self.teacher_token)
        upload = SimpleUploadedFile(
            "第一章课件.pdf", b"%PDF-1.4 demo content", content_type="application/pdf"
        )
        created = self.client.post(
            f"/api/v1/classes/{self.course.id}/materials",
            {"title": "第一章课件", "file": upload}, format="multipart",
        )
        self.assertEqual(created.status_code, 201)
        material = created.json()
        self.assertTrue(material["hasFile"])
        self.assertEqual(material["fileName"], "第一章课件.pdf")

        self.client.credentials(HTTP_AUTHORIZATION=self.student_token)
        downloaded = self.client.get(
            f"/api/v1/classes/{self.course.id}/materials/{material['id']}/download"
        )
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(b"".join(downloaded.streaming_content), b"%PDF-1.4 demo content")
        self.assertIn("attachment", downloaded["Content-Disposition"])

        self.client.credentials(HTTP_AUTHORIZATION=self.teacher_token)
        bad = SimpleUploadedFile("run.exe", b"binary", content_type="application/octet-stream")
        rejected = self.client.post(
            f"/api/v1/classes/{self.course.id}/materials",
            {"title": "可执行文件", "file": bad}, format="multipart",
        )
        self.assertEqual(rejected.status_code, 400)

    def test_student_course_stats(self):
        from datetime import timedelta
        from django.utils import timezone
        from exam.models import Exam
        from practice.models import PracticeSubmission, ProblemComment
        from problem.models import Problem

        now = timezone.now()
        Exam.objects.create(
            title="课程考试", created_by=self.teacher, course_class=self.course,
            status=Exam.STATUS_PUBLISHED, start_time=now, end_time=now + timedelta(hours=1),
        )
        problem = Problem.objects.create(
            title="课程练习", type=Problem.TYPE_ALGORITHM, practice_enabled=True,
            created_by=self.teacher,
        )
        problem.practice_classes.add(self.course)
        PracticeSubmission.objects.create(
            problem=problem, student=self.student, code="print(1)"
        )
        ProblemComment.objects.create(
            problem=problem, author=self.student, content="课程讨论"
        )
        CourseMaterial.objects.create(
            course=self.course, title="资料", created_by=self.teacher
        )

        self.client.credentials(HTTP_AUTHORIZATION=self.student_token)
        classes = self.client.get("/api/v1/classes").json()["classes"]
        stats = classes[0]["stats"]
        self.assertEqual(stats["examCount"], 1)
        self.assertEqual(stats["practiceCount"], 1)
        self.assertEqual(stats["practiceDone"], 1)
        self.assertEqual(stats["practicePending"], 0)
        self.assertEqual(stats["discussionCount"], 1)
        self.assertEqual(stats["myDiscussionCount"], 1)
        self.assertEqual(stats["materialCount"], 1)
