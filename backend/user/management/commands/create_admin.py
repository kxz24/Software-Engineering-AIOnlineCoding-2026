from getpass import getpass

from django.core.management.base import BaseCommand, CommandError

from user.controllers import record_audit
from user.models import User
from utils.jwt import encrypt_password


class Command(BaseCommand):
    help = "创建平台管理员，并交互输入初始密码。"

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--nickname", default="管理员")

    def handle(self, *args, **options):
        username = options["username"].strip()
        nickname = options["nickname"].strip()
        if not 3 <= len(username) <= 32:
            raise CommandError("账号长度需在 3-32 个字符之间。")
        if not 1 <= len(nickname) <= 255:
            raise CommandError("姓名长度需在 1-255 个字符之间。")
        if User.objects.filter(username=username).exists():
            raise CommandError("该账号已存在。")

        password = getpass("初始密码: ")
        if not 6 <= len(password) <= 64:
            raise CommandError("初始密码长度需在 6-64 个字符之间。")
        if password != getpass("确认初始密码: "):
            raise CommandError("两次输入的密码不一致。")

        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "nickname": nickname,
                "password": encrypt_password(password),
                "role": User.ROLE_ADMIN,
            },
        )
        if not created:
            raise CommandError("该账号已存在。")

        record_audit(user, "account.create", f"部署时创建管理员账号 {username}")
        self.stdout.write(self.style.SUCCESS(f"已创建管理员账号 {username}。"))
