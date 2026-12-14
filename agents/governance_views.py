"""Additional governance features, kept separate from the core Agent lifecycle."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction, IntegrityError
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods
from accounts.models import Department
from .models import Agent, AgentVersion, History, Improvement, Resource, ResourceEvent, Review, TestReport

CENTRAL = 'CENTRAL_REVIEWER'
HEAD = 'DEPARTMENT_HEAD'
MEMBER = 'DEPARTMENT_MEMBER'


def scope(user):
    if user.role == CENTRAL:
        return Agent.objects.all()
    if user.role in (HEAD, MEMBER) and user.department_id and user.department.is_active:
        return Agent.objects.filter(department_id=user.department_id)
    raise PermissionDenied('沒有有效部門或角色')


def resource_scope(user):
    if user.role == CENTRAL:
        return Resource.objects.exclude(status=Resource.Status.DRAFT)
    scope(user)
    return Resource.objects.filter(department_id=user.department_id)


class ResourceForm(forms.ModelForm):
    class Meta:
        model = Resource
        fields = ['kind', 'name', 'description']
        labels = {'kind':'資源類型','name':'名稱','description':'用途及資料範圍說明'}
        widgets = {'description': forms.Textarea(attrs={'rows':4,'maxlength':5000})}
    def clean_description(self):
        value = self.cleaned_data['description'].strip()
        if not value or len(value) > 5000:
            raise forms.ValidationError('請填寫說明，最多 5000 字。')
        return value


def resource_snapshot(r):
    return {'kind':r.kind,'name':r.name,'description':r.description,'status':r.status}


@login_required
def resource_list(request):
    rows = resource_scope(request.user).select_related('department','created_by').prefetch_related('events__actor')
    kind = request.GET.get('kind','')
    if kind in Resource.Kind.values:
        rows = rows.filter(kind=kind)
    return render(request,'agents/resource_list.html',{'resources':rows,'kind':kind,'kinds':Resource.Kind.choices})


@login_required
@require_http_methods(['GET','POST'])
def resource_edit(request, pk=None):
    user = request.user
    if user.role not in (HEAD,MEMBER):
        raise PermissionDenied('只有部門人員可維護資源草稿')
    rows = resource_scope(user)
    instance = get_object_or_404(rows,pk=pk) if pk is not None else Resource(department_id=user.department_id,created_by=user)
    if instance.status != Resource.Status.DRAFT:
        raise PermissionDenied('只有草稿資源可編輯；修改已核准資源需另建新資料')
    form = ResourceForm(request.POST if request.method=='POST' else None,instance=instance)
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic():
                if pk is not None:
                    instance = get_object_or_404(rows.select_for_update(),pk=pk)
                    if instance.status != Resource.Status.DRAFT:
                        raise PermissionDenied('資源已送審')
                    old = resource_snapshot(instance)
                else:
                    old = {}
                for key in ('kind','name','description'):
                    setattr(instance,key,form.cleaned_data[key])
                instance.save()
                ResourceEvent.objects.create(resource=instance,actor=user,action='EDIT' if pk is not None else 'CREATE',old_value=old,new_value=resource_snapshot(instance))
            messages.success(request,'資源草稿已儲存。')
            return redirect('resource_list')
        except IntegrityError:
            form.add_error(None,'同部門已有相同資源定義。')
    return render(request,'agents/resource_form.html',{'form':form,'editing':pk is not None})


@login_required
@require_POST
def resource_transition(request, pk, action):
    user = request.user
    if action == 'submit' and user.role == HEAD:
        rows = resource_scope(user)
        source, target = Resource.Status.DRAFT, Resource.Status.IN_REVIEW
    elif action in ('approve','return') and user.role == CENTRAL:
        rows = Resource.objects.all()
        source = Resource.Status.IN_REVIEW
        target = Resource.Status.APPROVED if action == 'approve' else Resource.Status.DRAFT
    else:
        raise PermissionDenied('沒有資源審查權限')
    reason = request.POST.get('reason','').strip()
    if (action=='return' and not reason) or len(reason)>5000:
        return HttpResponseBadRequest('退回必須填寫原因，最多 5000 字')
    with transaction.atomic():
        r = get_object_or_404(rows.select_for_update(),pk=pk)
        if r.status != source:
            raise PermissionDenied('資源目前不符合此操作的狀態')
        if action!='return' and (not r.department.is_active or r.kind not in Resource.Kind.values or not r.name.strip() or not r.description.strip()):
            return HttpResponseBadRequest('部門或資源資料不完整，不能送審／核准')
        old = resource_snapshot(r)
        r.status=target
        r.save(update_fields=['status','updated_at'])
        ResourceEvent.objects.create(resource=r,actor=user,action=action.upper(),old_value=old,new_value=resource_snapshot(r),reason=reason)
    messages.success(request,'資源狀態已更新。')
    return redirect('resource_list')


class SuggestionForm(forms.Form):
    suggestion=forms.CharField(label='改善建議',max_length=5000,widget=forms.Textarea(attrs={'rows':3}))


@login_required
@require_http_methods(['GET','POST'])
def improvement_create(request, pk, version_pk):
    if request.user.role != CENTRAL:
        raise PermissionDenied('只有中央可提出改善建議')
    v=get_object_or_404(AgentVersion.objects.select_related('agent'),pk=version_pk,agent_id=pk,review_status__in=[AgentVersion.ReviewStatus.IN_REVIEW,AgentVersion.ReviewStatus.APPROVED])
    if v.agent.operational_status==Agent.OperationalStatus.DISABLED:
        raise PermissionDenied('停用 Agent 不再新增改善建議')
    form=SuggestionForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            a=get_object_or_404(Agent.objects.select_for_update(),pk=pk)
            v=get_object_or_404(AgentVersion.objects.select_for_update(),pk=version_pk,agent=a,review_status__in=[AgentVersion.ReviewStatus.IN_REVIEW,AgentVersion.ReviewStatus.APPROVED])
            if a.operational_status==Agent.OperationalStatus.DISABLED:
                raise PermissionDenied('Agent 已停用')
            i=Improvement.objects.create(source_version=v,reviewer=request.user,**form.cleaned_data)
            History.objects.create(agent=a,changed_by=request.user,action='SUGGEST_IMPROVEMENT',new_value={'improvement_id':i.pk,'source_version':v.version_number,'priority':i.priority},remark=i.suggestion)
        messages.success(request,'建議已建立，不會自動改變核准或啟用狀態。')
        return redirect('agent_detail',pk=pk)
    return render(request,'agents/improvement_form.html',{'form':form,'version':v})


@login_required
def governance_dashboard(request):
    user=request.user
    agents=scope(user)
    departments=Department.objects.all()
    if user.role!=CENTRAL:
        departments=departments.filter(pk=user.department_id)
    versions=AgentVersion.objects.filter(agent__in=agents,review_status=AgentVersion.ReviewStatus.IN_REVIEW)
    resources=resource_scope(user).filter(status=Resource.Status.IN_REVIEW)
    labels={'NOT_LAUNCHED':'尚未啟用','ACTIVE':'正式啟用','DISABLED':'已停用'}
    statuses=[{'label':labels[code],'count':agents.filter(operational_status=code).count()} for code in ('ACTIVE','NOT_LAUNCHED','DISABLED')]
    rows=departments.annotate(agent_count=Count('agents',filter=Q(agents__in=agents)),active_count=Count('agents',filter=Q(agents__in=agents,agents__operational_status=Agent.OperationalStatus.ACTIVE)),not_launched_count=Count('agents',filter=Q(agents__in=agents,agents__operational_status=Agent.OperationalStatus.NOT_LAUNCHED)),disabled_count=Count('agents',filter=Q(agents__in=agents,agents__operational_status=Agent.OperationalStatus.DISABLED))).order_by('name')
    return render(request,'agents/governance_dashboard.html',{'total':agents.count(),'statuses':statuses,'pending':versions.count(),'pending_knowledge':resources.filter(kind=Resource.Kind.KNOWLEDGE).count(),'pending_tools':resources.filter(kind=Resource.Kind.TOOL).count(),'departments':rows})
