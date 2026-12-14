"""Django input forms; resource choices are attached with department scope in resource_logic.py."""
import re
from django import forms
from .models import Agent, AgentVersion
from accounts.models import User


class AgentNameForm(forms.Form):
    name = forms.CharField(max_length=150, label='Agent 名稱', widget=forms.TextInput(attrs={'placeholder':'例如：社群趨勢分析 Agent'}))

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        qs = Agent.objects.filter(name__iexact=name)
        if self.initial.get('agent_id'):
            qs = qs.exclude(pk=self.initial['agent_id'])
        if qs.exists():
            raise forms.ValidationError('此 Agent 名稱已存在，請使用其他名稱或建立新版本。')
        return name


class AgentCreateForm(AgentNameForm):
    owner = forms.ModelChoiceField(queryset=User.objects.none(), label='負責主管')
    purpose = forms.CharField(label='Agent 用途', max_length=5000, widget=forms.Textarea(attrs={'rows':4,'placeholder':'請說明 Agent 主要用途'}))
    resource_usage_reason = forms.CharField(label='不使用知識庫或工具的原因', required=False, max_length=3000, widget=forms.Textarea(attrs={'rows':3,'placeholder':'若不使用任何知識庫或工具，請說明原因；若有選用資源可留白。'}))


class AgentEditForm(AgentNameForm):
    pass


class AgentVersionCreateForm(forms.Form):
    version_number = forms.CharField(max_length=30, label='新版本號', widget=forms.TextInput(attrs={'placeholder':'例如：1.1.0'}))
    purpose = forms.CharField(label='Agent 用途', max_length=5000, widget=forms.Textarea(attrs={'rows':4}))
    change_description = forms.CharField(label='版本修改說明', max_length=5000, widget=forms.Textarea(attrs={'rows':3}))
    resource_usage_reason = forms.CharField(label='不使用知識庫或工具的原因', required=False, max_length=3000, widget=forms.Textarea(attrs={'rows':3,'placeholder':'若不使用任何知識庫或工具，請說明原因；若有選用資源可留白。'}))

    def clean_version_number(self):
        value = self.cleaned_data['version_number']
        if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', value):
            raise forms.ValidationError('版本號格式錯誤，請使用例如 1.1.0 的格式。')
        if self.initial.get('agent_id') and AgentVersion.objects.filter(agent_id=self.initial['agent_id'],version_number=value).exists():
            raise forms.ValidationError('此版本號已存在。')
        return value


class AgentVersionEditForm(forms.Form):
    purpose = forms.CharField(label='Agent 用途', max_length=5000, widget=forms.Textarea(attrs={'rows':4}))
    change_description = forms.CharField(label='版本修改說明', max_length=5000, required=False, widget=forms.Textarea(attrs={'rows':3}))
    resource_usage_reason = forms.CharField(label='不使用知識庫或工具的原因', required=False, max_length=3000, widget=forms.Textarea(attrs={'rows':3,'placeholder':'若不使用任何知識庫或工具，請說明原因；若有選用資源可留白。'}))
