from django.db import migrations


def clear_stale_flags(apps, schema_editor):
    Agent = apps.get_model('agents','Agent')
    Version = apps.get_model('agents','AgentVersion')
    History = apps.get_model('agents','History')
    for a in Agent.objects.filter(operational_status='DISABLED').iterator():
        old = list(Version.objects.filter(agent_id=a.pk,is_current=True).values_list('version_number',flat=True))
        if old:
            Version.objects.filter(agent_id=a.pk,is_current=True).update(is_current=False)
            actor = History.objects.filter(agent_id=a.pk,action__in=['DISABLE_BY_DEPARTMENT','EMERGENCY_DISABLE']).order_by('-created_at','-pk').first()
            History.objects.create(agent_id=a.pk,changed_by_id=actor.changed_by_id if actor else a.owner_id,action='MIGRATE_DISABLED_FLAGS',old_value={'current_versions':old},new_value={'current_versions':[]},remark='資料升級清理已停用 Agent 的舊正式版本標記；非新的人員操作')


class Migration(migrations.Migration):
    dependencies = [('agents','0011_import_legacy_resources')]
    operations = [migrations.RunPython(clear_stale_flags,migrations.RunPython.noop)]
