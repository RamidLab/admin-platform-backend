from django.core.management.base import BaseCommand

from utils.file_service import clean_expired_temp


class Command(BaseCommand):
    """清理 temp/ 目录下超过 24 小时的临时文件。"""

    help = "清理过期临时文件"

    def handle(self, *args, **options):
        count = clean_expired_temp(hours=24)
        self.stdout.write(f"清理了 {count} 个过期临时文件")
