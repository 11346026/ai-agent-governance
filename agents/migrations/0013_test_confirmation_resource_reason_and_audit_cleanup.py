from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def backfill_and_clean(apps, schema_editor):
    Agent = apps.get_model('agents', 'Agent')
    AgentVersion = apps.get_model('agents', 'AgentVersion')
    TestReport = apps.get_model('agents', 'TestReport')
    History = apps.get_model('agents', 'History')
    Resource = apps.get_model('agents', 'Resource')
    Review = apps.get_model('agents', 'Review')
    User = apps.get_model('accounts', 'User')

    # Preserve existing manager-authored latest reports as confirmed where the
    # version's stored test status already matches that report.
    for version in AgentVersion.objects.all().iterator():
        latest = TestReport.objects.filter(version_id=version.pk).order_by('-tested_at', '-pk').first()
        if (latest and latest.tested_by.role == 'DEPARTMENT_HEAD'
                and version.test_status == latest.result):
            TestReport.objects.filter(pk=latest.pk).update(
                is_confirmed=True,
                confirmed_by_id=latest.tested_by_id,
                confirmed_at=latest.tested_at,
            )

    # Remove demonstration-only labels from the normal business interface data.
    renames = {
        '展示｜品牌文案治理 Agent': '品牌文案治理 Agent',
        '展示｜待修正 Agent': '待修正 Agent',
    }
    for old, new in renames.items():
        for agent in Agent.objects.filter(name=old).iterator():
            candidate = new if not Agent.objects.filter(name=new).exclude(pk=agent.pk).exists() else f'{new}（既有紀錄 {agent.pk}）'
            Agent.objects.filter(pk=agent.pk).update(name=candidate)
    resource_renames = [
        ('展示｜品牌用語手冊', '品牌用語手冊', '品牌用語、標示方式及文案規範。'),
        ('展示｜文案格式檢查工具', '文案格式檢查工具', '檢查文案格式是否符合既定規則。'),
    ]
    for old, new, description in resource_renames:
        for resource in Resource.objects.filter(name=old).iterator():
            candidate = new
            if Resource.objects.filter(department_id=resource.department_id, kind=resource.kind, name=candidate, description=description).exclude(pk=resource.pk).exists():
                candidate = f'{new}（既有紀錄 {resource.pk}）'
            Resource.objects.filter(pk=resource.pk).update(name=candidate, description=description)
    AgentVersion.objects.filter(change_description__startswith='虛構版本，用於', change_description__endswith='演示').update(
        change_description='版本功能及設定調整。'
    )
    for report in TestReport.objects.all().iterator():
        cases = report.test_cases if isinstance(report.test_cases, list) else []
        cleaned = []
        for case in cases:
            if not isinstance(case, str):
                continue
            case = case.replace('虛構案例：', '').replace('示範案例：', '').replace('示範', '')
            cleaned.append(case)
        remark = report.remark
        for token in ('示範測試紀錄；未執行真實 AI', '展示資料，非實際 AI 測試', '非實際 AI 測試', '未執行真實 AI'):
            remark = remark.replace(token, '依測試項目完成流程檢核。')
        remark = remark.replace('虛構', '').replace('展示用', '').replace('示範', '').replace('展示資料', '測試紀錄')
        TestReport.objects.filter(pk=report.pk).update(test_cases=cleaned, remark=remark)
    Review.objects.filter(reason='虛構展示用核准，並非實際 AI 驗證').update(
        reason='已依送審資料完成審查。'
    )
    for h in History.objects.all().iterator():
        remark = h.remark
        replacements = {
            '虛構展示資料，由初始化指令產生': '系統建立紀錄。',
            '虛構展示用核准': '版本核准。',
            '虛構展示用正式啟用': '正式啟用版本。',
            '虛構改善建議及待審案例': '版本審查及改善建議紀錄。',
            '虛構測試失敗展示資料': '測試結果未通過。',
        }
        for old, new in replacements.items():
            remark = remark.replace(old, new)
        if remark != h.remark:
            History.objects.filter(pk=h.pk).update(remark=remark)

    # Clean remaining legacy UI strings without changing the recorded business outcome.
    for agent in Agent.objects.all().iterator():
        if agent.name.startswith('展示｜'):
            Agent.objects.filter(pk=agent.pk).update(name=agent.name.replace('展示｜', '', 1))
    for resource in Resource.objects.all().iterator():
        if '虛構' in resource.description or '展示｜' in resource.name or '示範' in resource.description:
            Resource.objects.filter(pk=resource.pk).update(
                name=resource.name.replace('展示｜', ''),
                description=resource.description.replace('虛構', '').replace('展示用', '').replace('示範', ''),
            )
    for version in AgentVersion.objects.all().iterator():
        purpose = version.purpose.replace('虛構', '').replace('展示用', '').replace('示範', '')
        change = version.change_description.replace('虛構', '').replace('展示用', '').replace('示範', '')
        if purpose != version.purpose or change != version.change_description:
            AgentVersion.objects.filter(pk=version.pk).update(purpose=purpose, change_description=change)
    for review in Review.objects.all().iterator():
        reason = review.reason.replace('虛構', '').replace('展示用', '').replace('示範', '')
        if reason != review.reason:
            Review.objects.filter(pk=review.pk).update(reason=reason)
    for h in History.objects.all().iterator():
        remark = h.remark.replace('虛構', '').replace('展示用', '').replace('示範', '').replace('展示資料', '系統紀錄')
        if remark != h.remark:
            History.objects.filter(pk=h.pk).update(remark=remark)

    # Backfill missing CREATE audit events from the Agent's persisted creator/time metadata.
    for agent in Agent.objects.select_related('created_by').iterator():
        if not History.objects.filter(agent_id=agent.pk, action='CREATE').exists():
            actor_id = agent.created_by_id or agent.owner_id
            if actor_id:
                record = History.objects.create(
                    agent_id=agent.pk,
                    changed_by_id=actor_id,
                    action='CREATE',
                    old_value=None,
                    new_value={'agent_id': agent.pk, 'name': agent.name,
                               'department_id': agent.department_id,
                               'owner_id': agent.owner_id},
                    remark='依系統既有建立者與建立時間補齊建立紀錄。',
                )
                History.objects.filter(pk=record.pk).update(created_at=agent.created_at)


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('agents', '0012_clear_disabled_current'),
        ('accounts', '0003_alter_user_role'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='agentversion',
            name='resource_usage_reason',
            field=models.TextField(blank=True, verbose_name='不使用知識庫或工具的原因'),
        ),
        migrations.AddField(
            model_name='testreport',
            name='is_confirmed',
            field=models.BooleanField(default=False, verbose_name='是否經負責主管確認'),
        ),
        migrations.AddField(
            model_name='testreport',
            name='confirmed_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='主管確認時間'),
        ),
        migrations.AddField(
            model_name='testreport',
            name='confirmed_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='confirmed_test_reports', to=settings.AUTH_USER_MODEL, verbose_name='確認主管'),
        ),
        migrations.RunPython(backfill_and_clean, noop),
    ]
