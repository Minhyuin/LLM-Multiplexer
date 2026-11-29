"""Report whether the token columns still agree with ``raw_payload``.

The dashboard trend aggregates ``cached_tokens``/``reasoning_tokens`` straight off
the row instead of parsing JSONB on every page load. That is only sound while
every import path writes those columns, so this command walks the load per model
and prints where the two sources disagree. Run it after changing an importer, or
whenever the trend numbers look wrong.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Count
from django.utils import timezone

from usage.models import UsageLog
from usage.services import audit_token_columns


class Command(BaseCommand):
    help = "对比 cached/thinking token 的列值与 raw_payload 内容，报告不一致的模型"

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=0,
            help="只检查最近 N 天（默认 0 表示全表）",
        )
        parser.add_argument(
            "--models",
            type=int,
            default=0,
            help="只显示前 N 个模型（按 cached token 排序，默认 0 表示全部）",
        )

    def handle(self, *args, **options):
        queryset = UsageLog.objects.all()
        days = options["days"]
        if days and days > 0:
            since = timezone.now() - timedelta(days=days)
            queryset = queryset.filter(request_time__gte=since)

        total = queryset.aggregate(rows=Count("id"))["rows"] or 0
        if not total:
            self.stdout.write("没有可检查的用量记录。")
            return

        report = audit_token_columns(queryset, models_limit=options["models"] or None)
        rows = report["rows"]
        width = max((len(str(row["model_name"])) for row in rows), default=8)

        self.stdout.write(
            f"检查 {total} 行 / {len(rows)} 个模型"
            + (f"（最近 {days} 天）" if days and days > 0 else "（全表）")
        )
        self.stdout.write(
            f"{'模型'.ljust(width)}  {'行数':>8}  {'列缓存':>14}  {'payload':>14}  "
            f"{'列思考':>12}  {'payload':>12}  结果"
        )
        for row in rows:
            mark = "OK" if row["matches"] else "不一致"
            self.stdout.write(
                f"{str(row['model_name']).ljust(width)}  {row['rows']:>8}  "
                f"{row['column_cached']:>14}  {row['payload_cached']:>14}  "
                f"{row['column_thinking']:>12}  {row['payload_thinking']:>12}  {mark}"
            )

        if report["mismatched"]:
            self.stdout.write(
                self.style.WARNING(
                    f"{report['mismatched']} 个模型的列值与 raw_payload 不一致："
                    "这些行需要重新导入，或运行修复脚本把列值补写成 payload 的值。"
                )
            )
        else:
            self.stdout.write(self.style.SUCCESS("全部一致：trend 直接读列是安全的。"))
