from django.db import models


class User(models.Model):
    """
    平台用户

    角色分为管理员 / 学生 / 教师三级，权限由 role 字段区分：
      admin    —— 平台管理，可管理账号、镜像、审计
      teacher  —— 命题、监考、评分
      student  —— 参加考试
    """

    ROLE_ADMIN = "admin"
    ROLE_STUDENT = "student"
    ROLE_TEACHER = "teacher"

    ROLE_CHOICES = [
        (ROLE_ADMIN, "管理员"),
        (ROLE_STUDENT, "学生"),
        (ROLE_TEACHER, "教师"),
    ]

    username = models.CharField(max_length=32, unique=True, verbose_name="账号")
    password = models.CharField(max_length=255, verbose_name="密码")
    nickname = models.CharField(max_length=255, verbose_name="用户名称")
    email = models.CharField(max_length=255, blank=True, default="", verbose_name="邮箱")
    role = models.CharField(
        max_length=16,
        choices=ROLE_CHOICES,
        default=ROLE_STUDENT,
        verbose_name="角色",
    )

    created = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    def __str__(self):
        return f"{self.username}（{self.get_role_display()}）"


class CourseClass(models.Model):
    """教师创建的课程；学生通过邀请码加入，或被教师直接加入。"""

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = (
        (STATUS_PENDING, "待审批"),
        (STATUS_APPROVED, "已通过"),
        (STATUS_REJECTED, "已驳回"),
    )

    name = models.CharField(max_length=80, verbose_name="课程名称")
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default=STATUS_APPROVED,
        verbose_name="审批状态",
    )
    owner = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="owned_classes", verbose_name="教师"
    )
    invite_code = models.CharField(
        max_length=12, unique=True, db_index=True, verbose_name="邀请码"
    )
    members = models.ManyToManyField(
        User, through="ClassMember", related_name="joined_classes", verbose_name="学生"
    )
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated", "-id"]
        verbose_name = "课程"
        verbose_name_plural = "课程"

    def __str__(self):
        return self.name


class ClassMember(models.Model):
    course_class = models.ForeignKey(
        CourseClass, on_delete=models.CASCADE, related_name="memberships"
    )
    student = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="class_memberships"
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["joined_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["course_class", "student"], name="unique_class_member"
            )
        ]
        verbose_name = "课程成员"
        verbose_name_plural = "课程成员"

    def __str__(self):
        return f"{self.course_class.name} · {self.student.username}"


class CourseMaterial(models.Model):
    """课程资料：标题、说明与外部链接，由授课教师维护。"""

    course = models.ForeignKey(
        CourseClass, on_delete=models.CASCADE, related_name="materials",
        verbose_name="课程",
    )
    title = models.CharField(max_length=120, verbose_name="资料标题")
    description = models.TextField(blank=True, default="", verbose_name="说明")
    url = models.CharField(max_length=500, blank=True, default="", verbose_name="资料链接")
    file = models.BinaryField(null=True, blank=True, verbose_name="资料文件")
    file_name = models.CharField(max_length=255, blank=True, default="", verbose_name="文件名")
    file_type = models.CharField(max_length=128, blank=True, default="", verbose_name="文件类型")
    file_size = models.PositiveIntegerField(default=0, verbose_name="文件大小")
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="course_materials", verbose_name="上传人",
    )
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated", "-id"]
        verbose_name = "课程资料"
        verbose_name_plural = "课程资料"

    def __str__(self):
        return f"{self.course.name} · {self.title}"


class Notification(models.Model):
    """站内通知：回复、点赞、举报处理等。"""

    TYPE_REPLY = "reply"
    TYPE_LIKE = "like"
    TYPE_REPORT = "report"
    TYPE_REPORT_RESULT = "report_result"
    TYPE_SYSTEM = "system"

    TYPE_CHOICES = [
        (TYPE_REPLY, "回复"),
        (TYPE_LIKE, "点赞"),
        (TYPE_REPORT, "举报"),
        (TYPE_REPORT_RESULT, "举报处理"),
        (TYPE_SYSTEM, "系统"),
    ]

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notifications", verbose_name="接收人"
    )
    actor = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sent_notifications", verbose_name="触发人",
    )
    type = models.CharField(max_length=32, choices=TYPE_CHOICES, default=TYPE_SYSTEM)
    title = models.CharField(max_length=160)
    content = models.TextField(blank=True, default="")
    link = models.CharField(max_length=255, blank=True, default="")
    read_at = models.DateTimeField(null=True, blank=True, verbose_name="读取时间")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]
        indexes = [
            models.Index(fields=["user", "read_at", "-created"]),
        ]
        verbose_name = "站内通知"
        verbose_name_plural = "站内通知"

    def __str__(self):
        return f"{self.user.username}: {self.title}"


class PasswordResetCode(models.Model):
    """忘记密码的六位验证码；只保存加盐摘要，且短时有效、限制尝试次数。"""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="password_reset_codes"
    )
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]
        indexes = [models.Index(fields=["user", "-created"])]
        verbose_name = "密码重置验证码"
        verbose_name_plural = "密码重置验证码"

    def __str__(self):
        return f"{self.user.username}@{self.created:%Y-%m-%d %H:%M}"


class AuditLog(models.Model):
    """
    关键操作审计日志。

    登录 / 注册 / 权限变更 / 账号导入 / 题库变更等关键操作各写一条，
    供管理员查询。user 使用 SET_NULL，账号被处理时仍保留操作痕迹。
    """

    user = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
        verbose_name="操作人",
    )
    action = models.CharField(max_length=64, verbose_name="动作")
    detail = models.TextField(blank=True, default="", verbose_name="详情")
    created = models.DateTimeField(auto_now_add=True, verbose_name="时间")

    def __str__(self):
        return f"[{self.created:%Y-%m-%d %H:%M:%S}] {self.action}"
