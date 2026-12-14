from django.db import migrations


def import_catalogue(apps, schema_editor):
    Version = apps.get_model('agents', 'AgentVersion')
    Resource = apps.get_model('agents', 'Resource')
    Event = apps.get_model('agents', 'ResourceEvent')
    for v in Version.objects.select_related('agent').iterator():
        for kind, items in [('KNOWLEDGE', v.knowledge_bases), ('TOOL', v.tools)]:
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                n, d = item.get('name'), item.get('description')
                if not isinstance(n, str) or not isinstance(d, str) or not n.strip() or not d.strip() or len(n.strip()) > 150:
                    continue
                r, created = Resource.objects.get_or_create(department_id=v.agent.department_id, kind=kind, name=n.strip(), description=d.strip(), defaults={'created_by_id': v.created_by_id, 'status': 'DRAFT'})
                if created:
                    Event.objects.create(resource=r, actor_id=v.created_by_id, action='LEGACY_IMPORT', new_value={'status':'DRAFT'}, reason='由既有版本快照匯入，尚未獨立審查')


class Migration(migrations.Migration):
    dependencies = [('agents','0010_alter_agent_operational_status_resource_and_more')]
    operations = [migrations.RunPython(import_catalogue, migrations.RunPython.noop)]
