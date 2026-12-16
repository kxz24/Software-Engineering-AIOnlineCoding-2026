import mimetypes
import os
import secrets
import string
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.core.mail import send_mail
from django.db.models import Count, Prefetch, Q
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .models import AuditLog, ClassMember, CourseClass, CourseMaterial, Notification, PasswordResetCode, User

RESET_CODE_TTL_MINUTES = 10
RESET_CODE_MAX_ATTEMPTS = 5
RESET_REQUEST_COOLDOWN_SECONDS = 60
MATERIAL_MAX_BYTES = 50 * 1024 * 1024
MATERIAL_EXTENSIONS = {
    ".pdf", ".ppt", ".pptx", ".doc", ".docx", ".xls", ".xlsx",
    ".txt", ".md", ".zip", ".rar", ".7z", ".png", ".jpg", ".jpeg", ".gif",
}


def get_user(user_id):
    try:
        u = User.objects.get(id=user_id)
        return u, True
    except ObjectDoesNotExist:
        return "not found", False
    except Exception as e:
        print(e)
        return "errors", False


def list_users(role=None, keyword=None):
    """
    账号列表：可按角色过滤、按账号 / 姓名模糊搜索，按创建时间倒序
    """
    query = User.objects.all()
    if role:
        query = query.filter(role=role)
    if keyword:
        query = query.filter(
            Q(username__icontains=keyword) | Q(nickname__icontains=keyword)
        )
    return query.order_by("-created")


def update_user(user_id, nickname=None, role=None, password=None, email=None):
    """
    编辑账号（管理员）：姓名 / 角色 / 密码 / 邮箱。
    密码需为 encrypt_password 之后的密文。
    :return: (User, True) 成功；(原因字符串, False) 失败
    """
    user, ok = get_user(user_id)
    if not ok:
        return user, False
    try:
        if nickname is not None:
            user.nickname = nickname
        if role is not None:
            user.role = role
        if password is not None:
            user.password = password
        if email is not None:
            user.email = email
        user.save()
        return user, True
    except Exception as e:
        print(e)
        return "errors", False


def record_audit(user, action, detail=""):
    """
    写入一条审计日志。审计失败不应影响业务主流程，异常吞掉即可。
    """
    try:
        AuditLog.objects.create(
            user=user if user and user.id else None,
            action=action,
            detail=detail,
        )
        return True
    except Exception as e:
        print(e)
        return False


def recent_audit_logs(limit=100):
    return AuditLog.objects.select_related("user").order_by("-created")[:limit]


def get_user_by_username(username):
    """
    按用户名查用户，用于注册时校验重名
    """
    try:
        u = User.objects.get(username=username)
        return u, True
    except ObjectDoesNotExist:
        return "not found", False
    except Exception as e:
        print(e)
        return "errors", False


def create_user(username, password, nickname, role=User.ROLE_STUDENT, email=""):
    """
    创建用户。密码需为 encrypt_password 之后的密文。
    :return: (User, True) 创建成功；(原因字符串, False) 创建失败
    """
    try:
        _, exists = get_user_by_username(username)
        if exists:
            return "exists", False
        # created / updated 由 auto_now_add / auto_now 维护
        u = User.objects.create(
            username=username,
            password=password,
            nickname=nickname,
            email=str(email or "").strip(),
            role=role,
        )
        return u, True
    except Exception as e:
        print(e)
        return "errors", False


def get_user_with_pass(username, password):
    try:
        u = User.objects.get(username=username)
        if not u.password == password:
            return "not found", False
        return u, True
    except ObjectDoesNotExist:
        return "not found", False
    except Exception as e:
        print(e)
        return "errors", False


# ---------------------------------------------------------------------------
# 个人中心（登录用户自助）
# ---------------------------------------------------------------------------
def user_audit_logs(user, limit=20):
    """当前用户自己的最近操作记录。"""
    return (
        AuditLog.objects.filter(user=user)
        .order_by("-created", "-id")[: max(1, min(limit, 100))]
    )


def profile_stats(user):
    """按角色给出个人中心里的账号使用概况。"""
    from agent.models import AgentSession
    from exam.models import Exam, Submission
    from practice.models import PracticeSubmission
    from problem.models import Problem

    if user.role == User.ROLE_STUDENT:
        return {
            "examSubmissions": Submission.objects.filter(student=user).count(),
            "practiceSubmissions": PracticeSubmission.objects.filter(student=user).count(),
            "aiSessions": AgentSession.objects.filter(student=user).count(),
        }
    if user.role == User.ROLE_TEACHER:
        return {
            "createdExams": Exam.objects.filter(created_by=user).count(),
            "publishedExams": Exam.objects.filter(
                created_by=user, status=Exam.STATUS_PUBLISHED
            ).count(),
            "createdProblems": Problem.objects.filter(created_by=user).count(),
        }
    return {
        "users": User.objects.count(),
        "auditLogs": AuditLog.objects.count(),
    }


def profile_payload(user):
    stats = profile_stats(user)
    audits = [
        {
            "action": item.action,
            "detail": item.detail,
            "created": item.created.isoformat() if item.created else None,
        }
        for item in user_audit_logs(user)
    ]
    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "email": user.email,
        "role": user.role,
        "status": "active",
        "created": user.created.isoformat() if user.created else None,
        "updated": user.updated.isoformat() if user.updated else None,
        "stats": stats,
        "audits": audits,
    }


def update_self(user, nickname=None, email=None):
    """本人修改姓名 / 邮箱；不做角色与密码变更（密码走独立接口）。"""
    if nickname is not None:
        nickname = str(nickname).strip()
        if not nickname or len(nickname) > 255:
            return "姓名不能为空且不超过 255 个字符", False
        user.nickname = nickname
    if email is not None:
        email = str(email).strip()
        if len(email) > 255:
            return "邮箱过长", False
        if email and ("@" not in email or "." not in email.split("@")[-1]):
            return "邮箱格式不正确", False
        user.email = email
    user.save(update_fields=["nickname", "email", "updated"])
    return user, True


def change_password(user, old_password, new_password):
    """校验原密码后修改密码；密码散列依赖 utils.jwt，延迟导入避免循环依赖。"""
    from utils.jwt import encrypt_password

    if not 6 <= len(str(new_password)) <= 64:
        return "新密码长度需在 6-64 个字符之间", False
    matched = User.objects.filter(
        id=user.id, password=encrypt_password(str(old_password))
    ).first()
    if matched is None:
        return "原密码不正确", False
    user.password = encrypt_password(str(new_password))
    user.save(update_fields=["password", "updated"])
    return user, True


# ---------------------------------------------------------------------------
# 站内通知
# ---------------------------------------------------------------------------
def notify_user(user, type, title, content="", link="", actor=None):
    """给单个用户写一条站内通知；通知失败不影响主业务。"""
    if user is None or (actor is not None and actor.id == user.id):
        return None
    try:
        return Notification.objects.create(
            user=user,
            actor=actor,
            type=type,
            title=str(title)[:160],
            content=str(content or ""),
            link=str(link or "")[:255],
        )
    except Exception as e:
        print(e)
        return None


def notify_roles(roles, type, title, content="", link="", actor=None):
    """给指定角色批量写通知；用于举报后提醒教师 / 管理员。"""
    users = User.objects.filter(role__in=roles)
    for user in users:
        notify_user(user, type, title, content, link, actor)


def notification_payload(item):
    return {
        "id": item.id,
        "type": item.type,
        "title": item.title,
        "content": item.content,
        "link": item.link,
        "actor": item.actor.nickname if item.actor else "",
        "read": item.read_at is not None,
        "created": item.created.isoformat() if item.created else None,
    }


def list_notifications(user, unread_only=False, page=1, page_size=10):
    from utils.pagination import paginate

    query = Notification.objects.filter(user=user).select_related("actor")
    if unread_only:
        query = query.filter(read_at__isnull=True)
    items, meta = paginate(query, page, page_size)
    return [notification_payload(item) for item in items], meta


def unread_notification_count(user):
    return Notification.objects.filter(user=user, read_at__isnull=True).count()


def mark_notification_read(user, notification_id):
    item = Notification.objects.filter(id=notification_id, user=user).first()
    if item is None:
        return None
    if item.read_at is None:
        item.read_at = timezone.now()
        item.save(update_fields=["read_at"])
    return item


def mark_all_notifications_read(user):
    now = timezone.now()
    return Notification.objects.filter(user=user, read_at__isnull=True).update(
        read_at=now
    )


# ---------------------------------------------------------------------------
# 忘记密码（邮箱验证码）
# ---------------------------------------------------------------------------
def _reset_code_hash(code):
    return salted_hmac(
        "user.password_reset", str(code), secret=settings.SECRET_KEY
    ).hexdigest()


def _send_reset_code(user, code):
    """配置 SMTP 后发送邮件；开发环境可用控制台后端在终端查看。"""
    subject = "AICoding 密码重置验证码"
    body = (
        f"{user.nickname}，你好：\n\n"
        f"你的密码重置验证码是 {code}，{RESET_CODE_TTL_MINUTES} 分钟内有效。\n"
        "如非本人操作，请忽略这封邮件。\n"
    )
    try:
        send_mail(
            subject,
            body,
            getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@example.com"),
            [user.email],
            fail_silently=False,
        )
        return True
    except Exception as e:
        print(e)
        return False


def request_password_reset(username, email):
    """
    申请密码重置验证码。

    无论账号是否存在都返回同样的提示，避免账号枚举；DEBUG 下额外返回验证码，
    方便没有配置 SMTP 的课程环境联调。生产环境应配置真实邮件后端。
    """
    username = str(username or "").strip()
    email = str(email or "").strip()
    result = {
        "message": "如果账号与邮箱匹配，验证码已发送，请在 10 分钟内完成重置。",
        "delivery": "none",
    }
    if not username or not email:
        return result

    user = User.objects.filter(username=username).first()
    if user is None or not user.email or user.email.casefold() != email.casefold():
        return result

    now = timezone.now()
    recent = PasswordResetCode.objects.filter(
        user=user,
        created__gte=now - timedelta(seconds=RESET_REQUEST_COOLDOWN_SECONDS),
    ).exists()
    if recent:
        result["retryAfter"] = RESET_REQUEST_COOLDOWN_SECONDS
        return result

    # 旧验证码立即失效，避免多个有效码并存
    PasswordResetCode.objects.filter(user=user, used_at__isnull=True).update(used_at=now)
    code = f"{secrets.randbelow(1000000):06d}"
    PasswordResetCode.objects.create(
        user=user,
        code_hash=_reset_code_hash(code),
        expires_at=now + timedelta(minutes=RESET_CODE_TTL_MINUTES),
    )
    sent = _send_reset_code(user, code)
    result["delivery"] = "email" if sent else "unavailable"
    if settings.DEBUG:
        result["debugCode"] = code
    return result


def reset_password(username, code, new_password):
    """校验邮箱验证码并重置密码；返回 (message, ok)。"""
    from utils.jwt import encrypt_password

    username = str(username or "").strip()
    code = str(code or "").strip()
    new_password = str(new_password or "")
    if not 6 <= len(new_password) <= 64:
        return "新密码长度需在 6-64 个字符之间", False
    if not username or not code:
        return "账号与验证码不能为空", False

    user = User.objects.filter(username=username).first()
    if user is None:
        return "验证码无效或已过期", False
    record = PasswordResetCode.objects.filter(
        user=user, used_at__isnull=True
    ).order_by("-created", "-id").first()
    now = timezone.now()
    if record is None or record.expires_at <= now:
        return "验证码无效或已过期", False
    if record.attempts >= RESET_CODE_MAX_ATTEMPTS:
        return "验证码尝试次数过多，请重新获取", False

    if not constant_time_compare(record.code_hash, _reset_code_hash(code)):
        record.attempts += 1
        fields = ["attempts"]
        if record.attempts >= RESET_CODE_MAX_ATTEMPTS:
            record.used_at = now
            fields.append("used_at")
        record.save(update_fields=fields)
        return "验证码不正确", False

    record.used_at = now
    record.save(update_fields=["used_at"])
    PasswordResetCode.objects.filter(user=user, used_at__isnull=True).update(used_at=now)
    user.password = encrypt_password(new_password)
    user.save(update_fields=["password", "updated"])
    record_audit(user, "account.password_reset", "通过邮箱验证码重置密码")
    return "密码已重置，请使用新密码登录", True


# ---------------------------------------------------------------------------
# 课程
# ---------------------------------------------------------------------------
_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_invite_code():
    for _ in range(30):
        code = "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(8))
        if not CourseClass.objects.filter(invite_code=code).exists():
            return code
    raise RuntimeError("无法生成唯一邀请码")


def can_manage_class(user, course_class):
    return user.role == User.ROLE_ADMIN or course_class.owner_id == user.id


def list_classes(user, detailed=True):
    query = CourseClass.objects.select_related("owner")
    if user.role != User.ROLE_ADMIN:
        query = query.filter(owner=user)
    if detailed:
        members = ClassMember.objects.select_related("student").only(
            "course_class_id", "joined_at", "student__username", "student__nickname"
        )
        query = query.prefetch_related(Prefetch("memberships", members, to_attr="roster"))
    else:
        query = query.annotate(member_count=Count("memberships"))
    return query.order_by("-updated", "-id")


def get_class(class_id):
    return CourseClass.objects.select_related("owner").filter(id=class_id).first()


def class_payload(course_class, detailed=False):
    if detailed:
        members = getattr(course_class, "roster", None)
        if members is None:
            members = list(course_class.memberships.select_related("student"))
        count = len(members)
    elif hasattr(course_class, "member_count"):
        count = course_class.member_count
    else:
        count = course_class.memberships.count()
    payload = {
        "id": course_class.id,
        "name": course_class.name,
        "status": course_class.status,
        "statusLabel": course_class.get_status_display(),
        "inviteCode": course_class.invite_code,
        "owner": course_class.owner.nickname,
        "ownerUsername": course_class.owner.username,
        "memberCount": count,
        "created": course_class.created.isoformat() if course_class.created else None,
        "updated": course_class.updated.isoformat() if course_class.updated else None,
    }
    if detailed:
        payload["members"] = [
            {
                "id": item.student_id,
                "username": item.student.username,
                "nickname": item.student.nickname,
                "joinedAt": item.joined_at.isoformat() if item.joined_at else None,
            }
            for item in members
        ]
    return payload


def create_class(user, name):
    name = str(name or "").strip()
    if not name or len(name) > 80:
        return "课程名称不能为空且不超过 80 个字符", False
    approved = user.role == User.ROLE_ADMIN
    course_class = CourseClass.objects.create(
        name=name,
        owner=user,
        invite_code=generate_invite_code(),
        status=CourseClass.STATUS_APPROVED if approved else CourseClass.STATUS_PENDING,
    )
    record_audit(
        user,
        "class.create",
        f"{course_class.id} {course_class.name}"
        + ("" if approved else "（待管理员审批）"),
    )
    return course_class, True


def update_class(user, course_class, name):
    name = str(name or "").strip()
    if not name or len(name) > 80:
        return "课程名称不能为空且不超过 80 个字符", False
    course_class.name = name
    course_class.save(update_fields=["name", "updated"])
    record_audit(user, "class.update", f"{course_class.id} {course_class.name}")
    return course_class, True


def delete_class(user, course_class):
    if course_class.exams.exists():
        return "课程已有考试，不能删除", False
    from problem.models import Problem
    if Problem.objects.filter(practice_classes=course_class).exists():
        return "课程已有关联练习题目，不能删除", False
    title = course_class.name
    course_class.delete()
    record_audit(user, "class.delete", title)
    return True, True


def add_class_members(user, course_class, usernames):
    if course_class.status != CourseClass.STATUS_APPROVED:
        return "课程尚未通过管理员审批，暂不能添加学生", False
    usernames = [str(name or "").strip() for name in usernames if str(name or "").strip()]
    if not usernames:
        return "请填写学生账号", False
    users = {
        item.username: item
        for item in User.objects.filter(username__in=usernames, role=User.ROLE_STUDENT)
    }
    missing = [name for name in usernames if name not in users]
    if missing:
        return f"以下账号不存在或不是学生：{', '.join(missing[:10])}", False
    added = 0
    for username in usernames:
        _, created = ClassMember.objects.get_or_create(
            course_class=course_class, student=users[username]
        )
        added += 1 if created else 0
    record_audit(user, "class.members", f"{course_class.id} 新增 {added} 人")
    return {"added": added, "memberCount": course_class.members.count()}, True


def remove_class_member(user, course_class, student_id):
    membership = ClassMember.objects.filter(
        course_class=course_class, student_id=student_id
    ).first()
    if membership is None:
        return "该学生不在课程中", False
    membership.delete()
    record_audit(user, "class.member_remove", f"{course_class.id} 移除 {student_id}")
    return True, True


def join_class(student, code):
    code = str(code or "").strip().upper()
    if not code:
        return "请填写邀请码", False
    course_class = CourseClass.objects.select_related("owner").filter(
        invite_code=code
    ).first()
    if course_class is None:
        return "邀请码无效", False
    if course_class.status != CourseClass.STATUS_APPROVED:
        return "课程尚未通过管理员审批", False
    _, created = ClassMember.objects.get_or_create(
        course_class=course_class, student=student
    )
    return {"courseClass": course_class, "created": created}, True


def regenerate_invite_code(user, course_class):
    course_class.invite_code = generate_invite_code()
    course_class.save(update_fields=["invite_code", "updated"])
    record_audit(user, "class.code", f"{course_class.id} 重新生成邀请码")
    return course_class, True


def student_classes(student):
    return (
        # 用子查询限制可见课程，避免只统计当前学生。
        CourseClass.objects.filter(
            pk__in=student.class_memberships.values("course_class_id"),
            status=CourseClass.STATUS_APPROVED,
        )
        .annotate(member_count=Count("memberships"))
        .select_related("owner")
        .order_by("-updated", "-id")
    )


def review_class(user, course_class, action):
    """管理员审批教师创建的课程。"""
    if user.role != User.ROLE_ADMIN:
        return "仅管理员可以审批课程", False
    if action not in ("approve", "reject"):
        return "action 仅支持 approve / reject", False
    course_class.status = (
        CourseClass.STATUS_APPROVED if action == "approve"
        else CourseClass.STATUS_REJECTED
    )
    course_class.save(update_fields=["status", "updated"])
    record_audit(
        user, "class.review",
        f"{course_class.id} {course_class.name} {course_class.get_status_display()}",
    )
    return course_class, True


def search_students(keyword=None, limit=20):
    query = User.objects.filter(role=User.ROLE_STUDENT)
    if keyword:
        query = query.filter(
            Q(username__icontains=keyword) | Q(nickname__icontains=keyword)
        )
    return query.order_by("username")[: max(1, min(limit, 50))]


def course_stats(course_class, student):
    """学生课程卡片上的统计数据（考试 / 练习 / 讨论 / 资料）。"""
    from exam.models import Exam
    from practice.models import PracticeSubmission, ProblemComment
    from problem.models import Problem

    exams = Exam.objects.filter(
        course_class=course_class,
        status__in=[Exam.STATUS_PUBLISHED, Exam.STATUS_ARCHIVED],
    )
    practice_ids = list(
        Problem.objects.filter(
            type=Problem.TYPE_ALGORITHM,
            practice_enabled=True,
            practice_classes=course_class,
        ).values_list("id", flat=True)
    )
    done = 0
    if practice_ids:
        done = (
            PracticeSubmission.objects.filter(
                student=student, problem_id__in=practice_ids
            ).values("problem_id").distinct().count()
        )
    discussion = 0
    my_discussion = 0
    if practice_ids:
        discussion = ProblemComment.objects.filter(problem_id__in=practice_ids).count()
        my_discussion = ProblemComment.objects.filter(
            problem_id__in=practice_ids, author=student
        ).count()
    return {
        "examCount": exams.count(),
        "practiceCount": len(practice_ids),
        "practiceDone": done,
        "practicePending": max(0, len(practice_ids) - done),
        "discussionCount": discussion,
        "myDiscussionCount": my_discussion,
        "materialCount": course_class.materials.count(),
    }


def material_payload(material):
    return {
        "id": material.id,
        "title": material.title,
        "description": material.description,
        "url": material.url,
        "fileName": material.file_name,
        "fileSize": material.file_size,
        "fileType": material.file_type,
        "hasFile": material.file is not None and bool(material.file_name),
        "createdBy": material.created_by.nickname if material.created_by else "",
        "created": material.created.isoformat() if material.created else None,
        "updated": material.updated.isoformat() if material.updated else None,
    }


def list_course_materials(course_class):
    return course_class.materials.select_related("created_by").all()


def create_course_material(user, course_class, title, url="", description="", upload=None):
    title = str(title or "").strip()
    url = str(url or "").strip()
    description = str(description or "").strip()
    if not title or len(title) > 120:
        return "资料标题不能为空且不超过 120 个字符", False
    if url and not url.startswith(("http://", "https://")):
        return "资料链接需以 http:// 或 https:// 开头", False
    if len(url) > 500:
        return "资料链接过长", False
    if len(description) > 5000:
        return "资料说明不能超过 5000 个字符", False
    file_name = file_type = ""
    file_size = 0
    file_data = None
    if upload is not None:
        if upload.size > MATERIAL_MAX_BYTES:
            return "资料文件不能超过 50 MB", False
        file_name = os.path.basename(str(upload.name or ""))
        extension = os.path.splitext(file_name)[1].lower()
        if extension not in MATERIAL_EXTENSIONS:
            return "资料文件仅支持 PDF、PPT、Word、Excel、文本、压缩包或图片", False
        file_data = upload.read()
        file_size = len(file_data)
        if file_size == 0:
            return "资料文件为空", False
        file_type = (
            getattr(upload, "content_type", "")
            or mimetypes.guess_type(file_name)[0]
            or "application/octet-stream"
        )
    material = CourseMaterial.objects.create(
        course=course_class,
        title=title,
        url=url,
        description=description,
        file=file_data,
        file_name=file_name,
        file_type=file_type,
        file_size=file_size,
        created_by=user,
    )
    record_audit(user, "course.material", f"{course_class.id} {title}")
    return material, True


def delete_course_material(user, material):
    title = material.title
    material.delete()
    record_audit(user, "course.material_delete", title)
    return True
