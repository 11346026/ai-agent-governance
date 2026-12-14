"""Resource bindings: live catalogue permission checks and immutable version snapshots."""
from django import forms
from .models import Resource


def snapshots(resources):
    kb, tools = [], []
    for r in sorted(resources, key=lambda r: r.pk):
        target = kb if r.kind == Resource.Kind.KNOWLEDGE else tools
        target.append({'resource_id': r.pk, 'name': r.name, 'description': r.description})
    return kb, tools


def approved_resources(department):
    return Resource.objects.filter(department=department, department__is_active=True, status=Resource.Status.APPROVED) if department is not None else Resource.objects.none()


def binding_errors(version):
    resources = list(version.resources.all())
    if any(r.department_id != version.agent.department_id or r.status != Resource.Status.APPROVED or r.kind not in Resource.Kind.values or not r.name.strip() or not r.description.strip() for r in resources):
        return ['知識庫或工具未經核准，或不屬於 Agent 所在部門']
    kb, tools = snapshots(resources)
    if version.knowledge_bases != kb or version.tools != tools:
        return ['知識庫／工具尚未完成獨立核准與綁定，請退回草稿並重新選擇已核准資源']
    return []


def prepare_form(form, department, initial_version=None):
    """Use department-scoped choice validation; posted JSON cannot set bindings."""
    form.fields.pop('knowledge_bases', None)
    form.fields.pop('tools', None)
    choices = approved_resources(department)
    for key, kind, label in [('knowledge_resources', Resource.Kind.KNOWLEDGE, '已核准知識庫'), ('tool_resources', Resource.Kind.TOOL, '已核准工具')]:
        form.fields[key] = forms.ModelMultipleChoiceField(queryset=choices.filter(kind=kind), required=False, label=label, widget=forms.CheckboxSelectMultiple)
        if initial_version is not None:
            form.initial[key] = list(initial_version.resources.filter(kind=kind, status=Resource.Status.APPROVED).values_list('pk', flat=True))
    return form


def chosen_resources(form, department):
    """Recheck after entering transaction, including approval and department."""
    from django.core.exceptions import PermissionDenied
    ids = [r.pk for k in ('knowledge_resources', 'tool_resources') for r in form.cleaned_data[k]]
    rows = list(approved_resources(department).select_for_update().filter(pk__in=ids))
    if len(rows) != len(set(ids)):
        raise PermissionDenied('資源狀態或權限已改變，請重新選擇')
    return rows
