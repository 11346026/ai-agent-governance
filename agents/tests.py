"""Executable regression/security checks on an isolated database; never use demo data."""
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from accounts.models import Department
from .models import Agent, AgentVersion, TestReport, Review, History, Resource, ResourceEvent, Improvement
from .resource_logic import snapshots

User = get_user_model()


class GovernanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.mkt=Department.objects.create(name='行銷部',code='MKT')
        cls.fin=Department.objects.create(name='財務部',code='FIN')
        cls.head=User.objects.create_user('head',password='test-only-long-password',role='DEPARTMENT_HEAD',department=cls.mkt)
        cls.peer=User.objects.create_user('peer',role='DEPARTMENT_HEAD',department=cls.mkt)
        cls.member=User.objects.create_user('member',role='DEPARTMENT_MEMBER',department=cls.mkt)
        cls.other=User.objects.create_user('other',role='DEPARTMENT_HEAD',department=cls.fin)
        cls.reviewer=User.objects.create_user('reviewer',role='CENTRAL_REVIEWER')
        cls.invalid=User.objects.create_user('invalid',role='INVALID')
        cls.a=Agent.objects.create(name='Campaign Agent',department=cls.mkt,owner=cls.head,created_by=cls.head)
        cls.b=Agent.objects.create(name='Private Finance Agent',department=cls.fin,owner=cls.other,created_by=cls.other)
        cls.v=AgentVersion.objects.create(agent=cls.a,version_number='1.0.0',purpose='Marketing test purpose',created_by=cls.head,resource_usage_reason='此 Agent 使用內建規則，不需要外部資源。')
        cls.bv=AgentVersion.objects.create(agent=cls.b,version_number='1.0.0',purpose='Finance private purpose',created_by=cls.other,resource_usage_reason='此 Agent 使用內建規則，不需要外部資源。')
        cls.r=Resource.objects.create(department=cls.mkt,kind='KNOWLEDGE',name='Brand handbook',description='Fictional policies',status='APPROVED',created_by=cls.head)
        cls.tool=Resource.objects.create(department=cls.mkt,kind='TOOL',name='Mock search',description='No real connection',status='APPROVED',created_by=cls.head)
        cls.pending=Resource.objects.create(department=cls.mkt,kind='KNOWLEDGE',name='Pending knowledge',description='Not approved',status='IN_REVIEW',created_by=cls.member)
        cls.foreign=Resource.objects.create(department=cls.fin,kind='KNOWLEDGE',name='Finance private resource',description='Restricted',status='APPROVED',created_by=cls.other)

    def login(self,user): self.client.force_login(user)
    def vu(self,name,v=None,a=None): return reverse(name,args=[(a or self.a).pk,(v or self.v).pk])
    def au(self,name,a=None): return reverse(name,args=[(a or self.a).pk])
    def postv(self,name,data=None,v=None,a=None): return self.client.post(self.vu(name,v,a),data or {})
    def report(self,result='PASSED',v=None):
        v=v or self.v
        TestReport.objects.create(version=v,tested_by=self.head,result=result,test_cases=['mock case'],is_confirmed=True,confirmed_by=self.head,confirmed_at=timezone.now())
        v.test_status=result;v.save(update_fields=['test_status'])
    def state(self,review='DRAFT',test=None,v=None):
        v=v or self.v;v.review_status=review
        if test is not None:v.test_status=test
        v.save()
    def formdata(self,**extra):
        data=dict(name='New Agent',purpose='Marketing workflow',owner=self.head.pk,resource_usage_reason='此 Agent 使用內建規則，不需要外部知識庫或工具。');data.update(extra);return data
    def editdata(self,**extra):
        data=dict(purpose='Updated purpose',change_description='Change content',resource_usage_reason='此版本使用內建規則，不需要外部資源。');data.update(extra);return data
    def assertDenied(self,response): self.assertIn(response.status_code,[403,404])

    def test_root_redirects_and_anonymous_protected(self):
        self.assertRedirects(self.client.get('/'),reverse('agent_list'),fetch_redirect_response=False)
        for name in ['agent_list','governance_dashboard','resource_list','review_queue']:
            self.assertEqual(self.client.get(reverse(name)).status_code,302)
        self.assertEqual(self.postv('agent_version_approve').status_code,302)

    def test_real_login_and_logout(self):
        self.assertTrue(self.client.login(username='head',password='test-only-long-password'))
        self.assertEqual(self.client.get(reverse('agent_list')).status_code,200)
        self.assertEqual(self.client.post(reverse('logout')).status_code,302)
        self.assertEqual(self.client.get(reverse('agent_list')).status_code,302)

    def test_department_list_and_filters(self):
        self.login(self.head)
        page=self.client.get(reverse('agent_list'),{'q':'Campaign','version':'1.0','review':'DRAFT','status':'NOT_LAUNCHED','department':self.fin.pk})
        self.assertContains(page,self.a.name);self.assertNotContains(page,self.b.name)
        self.assertNotContains(self.client.get(reverse('agent_list'),{'q':'Private Finance'}),self.b.name)

    def test_invalid_department_filter_no_server_error(self):
        self.login(self.reviewer)
        for value in ['²','9'*5000,'abc']:
            self.assertEqual(self.client.get(reverse('agent_list'),{'department':value}).status_code,200)

    def test_central_cannot_see_unsubmitted_content(self):
        self.login(self.reviewer)
        History.objects.create(agent=self.a,changed_by=self.head,action='EDIT_DRAFT',remark='SECRET_DRAFT_TEXT')
        page=self.client.get(self.au('agent_detail'))
        self.assertNotContains(page,self.v.purpose);self.assertNotContains(page,'SECRET_DRAFT_TEXT')
        self.assertDenied(self.client.get(self.vu('test_report_list')))
        self.assertNotContains(self.client.get(reverse('agent_list'),{'review':'DRAFT'}),self.a.name)

    def test_cross_department_idor(self):
        self.login(self.other)
        for name in ['agent_detail','agent_edit','agent_version_create','agent_disable']:
            self.assertDenied(self.client.get(self.au(name)))
        for name in ['agent_version_edit','test_report_create','test_report_list']:
            self.assertDenied(self.client.get(self.vu(name)))
        for name in ['agent_version_submit','agent_version_activate']:
            self.assertDenied(self.postv(name))
        self.assertDenied(self.client.post(self.au('agent_disable'),{'reason':'forged'}))
        self.a.refresh_from_db();self.assertEqual(self.a.operational_status,'NOT_LAUNCHED')

    def test_same_department_nonowner_cannot_edit(self):
        self.login(self.peer)
        self.assertEqual(self.client.get(self.au('agent_detail')).status_code,200)
        for name in ['agent_edit','agent_version_create','agent_disable']:
            self.assertDenied(self.client.get(self.au(name)))
        self.assertDenied(self.client.get(self.vu('agent_version_edit')))
        self.assertDenied(self.postv('agent_version_submit'))

    def test_member_can_maintain_draft_but_not_govern(self):
        self.login(self.member)
        self.assertEqual(self.client.get(self.au('agent_detail')).status_code,200)
        self.assertEqual(self.client.get(self.vu('agent_version_edit')).status_code,200)
        self.assertEqual(self.postv('agent_version_edit',self.editdata()).status_code,302)
        self.v.refresh_from_db();self.assertEqual(self.v.purpose,'Updated purpose')
        self.assertTrue(History.objects.filter(agent=self.a,changed_by=self.member,action='EDIT_DRAFT').exists())
        self.assertDenied(self.client.get(reverse('agent_create')))
        self.assertDenied(self.client.get(self.au('agent_version_create')))
        self.assertEqual(self.client.get(self.vu('test_report_create')).status_code,200)
        report_response=self.postv('test_report_create',{'result':'PASSED','test_cases':'member test report'})
        self.assertEqual(report_response.status_code,302)
        pending_report=self.v.test_reports.order_by('-tested_at','-pk').first()
        self.assertFalse(pending_report.is_confirmed)
        self.assertEqual(self.v.test_status,'NOT_TESTED')
        self.assertDenied(self.client.post(reverse('test_report_confirm',args=[self.a.pk,self.v.pk,pending_report.pk])))
        for name in ['agent_version_submit','agent_version_approve','agent_version_return','agent_version_activate']:
            self.assertDenied(self.postv(name,{'reason':'x'}))
        self.assertDenied(self.client.post(self.au('agent_disable'),{'reason':'x'}))
        self.assertDenied(self.client.get(self.au('agent_detail',self.b)))
        self.state('IN_REVIEW');self.assertDenied(self.postv('agent_version_edit',self.editdata()))

    def test_invalid_role_rejected(self):
        self.login(self.invalid)
        for name in ['agent_list','governance_dashboard','resource_list','review_queue']:
            self.assertDenied(self.client.get(reverse(name)))

    def test_inactive_department_rejects(self):
        self.mkt.is_active=False;self.mkt.save()
        self.login(self.member)
        self.assertDenied(self.client.get(self.au('agent_detail')))
        self.assertDenied(self.client.get(reverse('resource_list')))
        self.login(self.head);self.assertDenied(self.client.get(reverse('agent_create')))
        self.assertDenied(self.postv('agent_version_submit'))

    def test_create_requires_name_and_purpose(self):
        self.login(self.head)
        response=self.client.post(reverse('agent_create'),{'name':' ','purpose':' '})
        self.assertEqual(response.status_code,200);self.assertFalse(Agent.objects.filter(name='').exists())

    def test_create_bind_approved_resources_and_history(self):
        self.login(self.head)
        response=self.client.post(reverse('agent_create'),self.formdata(knowledge_resources=[self.r.pk],tool_resources=[self.tool.pk]))
        self.assertEqual(response.status_code,302)
        a=Agent.objects.get(name='New Agent');v=a.versions.get()
        self.assertEqual(a.owner,self.head);self.assertEqual(v.review_status,'DRAFT')
        self.assertEqual(set(v.resources.values_list('pk',flat=True)),{self.r.pk,self.tool.pk})
        self.assertEqual(v.knowledge_bases[0]['resource_id'],self.r.pk)
        self.assertTrue(a.history_records.filter(action='CREATE').exists())


    def test_agent_creation_can_assign_another_department_head(self):
        self.login(self.head)
        response=self.client.post(reverse('agent_create'),self.formdata(name='Assigned Agent',owner=self.peer.pk))
        self.assertEqual(response.status_code,302)
        assigned=Agent.objects.get(name='Assigned Agent')
        self.assertEqual(assigned.owner,self.peer)
        self.assertTrue(assigned.history_records.filter(action='CREATE',changed_by=self.head).exists())
        self.login(self.head)
        self.assertDenied(self.client.get(reverse('agent_version_create',args=[assigned.pk])))
        self.login(self.peer)
        self.assertEqual(self.client.get(reverse('agent_version_create',args=[assigned.pk])).status_code,200)


    def test_agent_without_resources_requires_reason(self):
        self.login(self.head)
        data={'name':'No Resource Agent','purpose':'Internal text formatting','owner':self.head.pk}
        response=self.client.post(reverse('agent_create'),data)
        self.assertEqual(response.status_code,200)
        self.assertFalse(Agent.objects.filter(name='No Resource Agent').exists())
        data['resource_usage_reason']='僅使用固定規則進行文字格式整理，不需外部資料或工具。'
        response=self.client.post(reverse('agent_create'),data)
        self.assertEqual(response.status_code,302)
        v=Agent.objects.get(name='No Resource Agent').versions.get()
        self.assertTrue(v.resource_usage_reason)

    def test_resource_binding_rejects_pending_foreign_wrong_kind(self):
        self.login(self.head)
        for r in (self.pending,self.foreign,self.tool):
            response=self.client.post(reverse('agent_create'),self.formdata(knowledge_resources=[r.pk]))
            self.assertEqual(response.status_code,200)
            self.assertFalse(Agent.objects.filter(name='New Agent').exists())
        self.assertNotContains(self.client.get(reverse('agent_create')),self.foreign.name)

    def test_legacy_json_cannot_forge_resource_binding(self):
        self.login(self.head)
        response=self.client.post(reverse('agent_create'),self.formdata(resource_usage_reason='此 Agent 不需要外部資源。',knowledge_bases='[{"name":"forged","description":"unapproved"}]'))
        self.assertEqual(response.status_code,302)
        v=Agent.objects.get(name='New Agent').versions.get()
        self.assertEqual(v.knowledge_bases,[]);self.assertFalse(v.resources.exists())

    def test_duplicate_name_case_insensitive(self):
        self.login(self.head)
        response=self.client.post(reverse('agent_create'),{'name':self.a.name.lower(),'purpose':'test'})
        self.assertEqual(response.status_code,200);self.assertEqual(Agent.objects.count(),2)

    def test_edit_agent_and_version_number_validation(self):
        self.login(self.head)
        self.assertEqual(self.client.post(self.au('agent_edit'),{'name':'Renamed'}).status_code,302)
        self.a.refresh_from_db();self.assertEqual(self.a.name,'Renamed')
        for version in ['abc','1.0.0']:
            response=self.client.post(self.au('agent_version_create'),dict(version_number=version,purpose='next',change_description='new',resource_usage_reason='此版本不需要外部資源。'))
            self.assertEqual(response.status_code,200)
        self.assertEqual(self.a.versions.count(),1)

    def test_version_creation_keeps_old_current_and_copies_bindings(self):
        self.state('APPROVED','PASSED');self.v.is_current=True;self.v.save();self.a.operational_status='ACTIVE';self.a.save()
        self.login(self.head)
        response=self.client.post(self.au('agent_version_create'),{'version_number':'1.1.0','purpose':'next','change_description':'new','knowledge_resources':[self.r.pk]})
        self.assertEqual(response.status_code,302)
        self.v.refresh_from_db();self.assertTrue(self.v.is_current)
        v2=self.a.versions.get(version_number='1.1.0');self.assertFalse(v2.is_current);self.assertEqual(v2.review_status,'DRAFT')
        self.assertEqual(v2.resources.get(),self.r)

    def test_test_report_failure_then_pass_submit_and_history(self):
        self.login(self.head)
        for result in ['FAILED','PASSED']:
            response=self.postv('test_report_create',{'result':result,'test_cases':'one\ntwo','remark':'test note'})
            self.assertEqual(response.status_code,302)
            self.v.refresh_from_db();self.assertEqual(self.v.test_status,'NOT_TESTED')
            report=self.v.test_reports.order_by('-tested_at','-pk').first()
            self.assertFalse(report.is_confirmed)
            self.postv('agent_version_submit')
            self.v.refresh_from_db();self.assertEqual(self.v.review_status,'DRAFT')
            response=self.client.post(reverse('test_report_confirm',args=[self.a.pk,self.v.pk,report.pk]))
            self.assertEqual(response.status_code,302)
            self.v.refresh_from_db();self.assertEqual(self.v.test_status,result)
            self.postv('agent_version_submit')
            self.v.refresh_from_db();self.assertEqual(self.v.review_status,'DRAFT' if result=='FAILED' else 'IN_REVIEW')
        self.assertEqual(self.v.test_reports.count(),2)
        self.assertEqual(self.a.history_records.filter(action='CREATE_TEST_REPORT').count(),2)
        self.assertEqual(self.a.history_records.filter(action='CONFIRM_TEST_REPORT').count(),2)

    def test_member_report_requires_confirmation_from_assigned_owner(self):
        self.login(self.member)
        response=self.postv('test_report_create',{'result':'PASSED','test_cases':'check data scope'})
        self.assertEqual(response.status_code,302)
        report=self.v.test_reports.order_by('-tested_at','-pk').first()
        self.login(self.peer)
        self.assertDenied(self.client.post(reverse('test_report_confirm',args=[self.a.pk,self.v.pk,report.pk])))
        self.login(self.head)
        self.assertEqual(self.client.post(reverse('test_report_confirm',args=[self.a.pk,self.v.pk,report.pk])).status_code,302)
        report.refresh_from_db();self.assertTrue(report.is_confirmed);self.assertEqual(report.confirmed_by,self.head)
        self.v.refresh_from_db();self.assertEqual(self.v.test_status,'PASSED')
        self.assertEqual(self.postv('agent_version_submit').status_code,302)
        self.v.refresh_from_db();self.assertEqual(self.v.review_status,'IN_REVIEW')

    def test_invalid_report_result_and_empty_cases_rejected(self):
        self.login(self.head)
        for data in [{'result':'BOGUS','test_cases':'one'},{'result':'PASSED','test_cases':' '}]:
            self.assertEqual(self.postv('test_report_create',data).status_code,200)
        self.assertFalse(self.v.test_reports.exists())

    def test_submit_without_report_and_legacy_unbound_resources(self):
        self.login(self.head);self.postv('agent_version_submit');self.v.refresh_from_db();self.assertEqual(self.v.review_status,'DRAFT')
        self.report();self.v.knowledge_bases=[{'name':'old','description':'not bound'}];self.v.save()
        response=self.postv('agent_version_submit',{});self.assertEqual(response.status_code,302)
        self.v.refresh_from_db();self.assertEqual(self.v.review_status,'DRAFT')

    def test_draft_edit_resets_test_preserves_evidence(self):
        self.report();self.login(self.member)
        self.assertEqual(self.postv('agent_version_edit',self.editdata(knowledge_resources=[self.r.pk])).status_code,302)
        self.v.refresh_from_db();self.assertEqual(self.v.test_status,'NOT_TESTED');self.assertEqual(self.v.test_reports.count(),1)
        self.login(self.head);self.postv('agent_version_submit');self.v.refresh_from_db();self.assertEqual(self.v.review_status,'DRAFT')

    def test_approve_blocks_incomplete_data_and_shows_reason(self):
        self.report();self.state('IN_REVIEW');self.v.purpose=' ';self.v.save()
        self.login(self.reviewer)
        page=self.postv('agent_version_approve');self.assertContains(page,'Agent 用途不可空白',status_code=400)
        self.v.refresh_from_db();self.assertEqual(self.v.review_status,'IN_REVIEW');self.assertFalse(self.v.reviews.exists())

    def test_approve_rejects_latest_failed_and_missing_reports(self):
        self.state('IN_REVIEW','PASSED');self.login(self.reviewer)
        self.assertContains(self.postv('agent_version_approve'),'尚無測試報告',status_code=400)
        self.report('PASSED');self.report('FAILED');self.state('IN_REVIEW','PASSED')
        self.assertContains(self.postv('agent_version_approve'),'最新一份測試報告未通過',status_code=400)
        self.v.refresh_from_db();self.assertEqual(self.v.review_status,'IN_REVIEW')

    def test_central_approve_separate_from_owner_activation(self):
        self.report();self.state('IN_REVIEW');self.login(self.head);self.assertDenied(self.postv('agent_version_approve'))
        self.login(self.reviewer);self.assertEqual(self.postv('agent_version_approve').status_code,302)
        self.v.refresh_from_db();self.a.refresh_from_db();self.assertEqual(self.v.review_status,'APPROVED');self.assertFalse(self.v.is_current);self.assertEqual(self.a.operational_status,'NOT_LAUNCHED')
        self.assertEqual(self.v.reviews.get().decision,'APPROVED')
        self.assertDenied(self.postv('agent_version_activate'))
        self.login(self.head);self.assertEqual(self.postv('agent_version_activate').status_code,302)
        self.v.refresh_from_db();self.a.refresh_from_db();self.assertTrue(self.v.is_current);self.assertTrue(self.a.ever_activated);self.assertEqual(self.a.operational_status,'ACTIVE')
        self.assertContains(self.client.get(self.au('agent_detail')),'最後審查日')

    def test_version_switch_preserves_history_only_one_current(self):
        self.report();self.state('APPROVED');self.login(self.head);self.postv('agent_version_activate')
        v2=AgentVersion.objects.create(agent=self.a,version_number='1.1.0',purpose='next',created_by=self.head,resource_usage_reason='此版本不需要外部資源。')
        self.report(v=v2);self.state('IN_REVIEW',v=v2);self.login(self.reviewer);self.postv('agent_version_approve',v=v2)
        self.v.refresh_from_db();self.assertTrue(self.v.is_current)
        self.login(self.head);self.postv('agent_version_activate',v=v2)
        self.v.refresh_from_db();v2.refresh_from_db();self.assertFalse(self.v.is_current);self.assertTrue(v2.is_current)
        self.assertEqual(self.a.versions.filter(is_current=True).count(),1);self.assertTrue(self.a.history_records.filter(action='SWITCH_CURRENT_VERSION').exists())
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.v.is_current=True;self.v.save(update_fields=['is_current'])

    def test_return_requires_reason_and_keeps_review_history(self):
        self.state('IN_REVIEW');self.login(self.reviewer)
        self.assertEqual(self.postv('agent_version_return',{'reason':' '}).status_code,400)
        self.assertEqual(self.postv('agent_version_return',{'reason':'Improve coverage'}).status_code,302)
        self.v.refresh_from_db();self.assertEqual(self.v.review_status,'DRAFT');self.assertEqual(self.v.reviews.get().reason,'Improve coverage')
        self.assertTrue(self.a.history_records.filter(action='RETURN_VERSION').exists())

    def test_disable_clears_current_withdraws_pending_and_blocks_writes(self):
        self.report();self.state('APPROVED');self.login(self.head);self.postv('agent_version_activate')
        v2=AgentVersion.objects.create(agent=self.a,version_number='1.1.0',purpose='next',created_by=self.head,review_status='IN_REVIEW')
        self.assertEqual(self.client.post(self.au('agent_disable'),{'reason':'retired'}).status_code,302)
        self.a.refresh_from_db();self.v.refresh_from_db();v2.refresh_from_db()
        self.assertEqual(self.a.operational_status,'DISABLED');self.assertFalse(self.v.is_current);self.assertEqual(v2.review_status,'DRAFT')
        self.assertTrue(self.a.history_records.filter(action='WITHDRAW_REVIEW_ON_DISABLE').exists())
        self.assertDenied(self.postv('agent_version_activate'))
        for name in ['agent_edit','agent_version_create']:
            self.assertDenied(self.client.get(self.au(name)))
        self.assertDenied(self.postv('test_report_create',{'result':'PASSED','test_cases':'x'},v=v2))
        self.assertDenied(self.postv('agent_version_submit',v=v2));self.assertEqual(self.client.get(self.au('agent_detail')).status_code,200)
        self.login(self.member);self.assertDenied(self.postv('agent_version_edit',self.editdata(),v=v2))

    def test_central_emergency_disable_and_legacy_return(self):
        self.state('IN_REVIEW');self.a.operational_status='DISABLED';self.a.save()
        self.login(self.reviewer)
        self.assertContains(self.client.get(reverse('review_queue')),'此 Agent 已停用')
        self.assertDenied(self.postv('agent_version_approve'))
        self.assertEqual(self.postv('agent_version_return',{'reason':'legacy cleanup'}).status_code,302)
        self.v.refresh_from_db();self.assertEqual(self.v.review_status,'DRAFT')
        self.assertEqual(self.client.post(self.au('agent_disable',self.b),{'reason':'risk'}).status_code,302)
        self.b.refresh_from_db();self.assertEqual(self.b.operational_status,'DISABLED')
        self.assertTrue(self.b.history_records.filter(action='EMERGENCY_DISABLE').exists())

    def test_wrong_version_agent_pair_rejected(self):
        self.login(self.head);self.assertDenied(self.postv('agent_version_submit',v=self.bv))
        self.login(self.reviewer);self.assertDenied(self.postv('agent_version_approve',v=self.bv))

    def test_mutating_get_requests_rejected_or_read_only(self):
        self.login(self.reviewer)
        for name in ['agent_version_approve','agent_version_return','agent_version_activate','agent_version_submit']:
            self.assertEqual(self.client.get(self.vu(name)).status_code,405)
        self.assertEqual(self.client.get(self.au('agent_disable')).status_code,200)
        self.a.refresh_from_db();self.assertEqual(self.a.operational_status,'NOT_LAUNCHED')
        self.assertEqual(self.client.get(reverse('resource_transition',args=[self.pending.pk,'approve'])).status_code,405)

    def test_csrf_missing_token_rejected(self):
        self.state('IN_REVIEW');client=Client(enforce_csrf_checks=True);client.force_login(self.reviewer)
        self.assertEqual(client.post(self.vu('agent_version_approve')).status_code,403)
        self.assertEqual(client.post(reverse('resource_transition',args=[self.pending.pk,'approve'])).status_code,403)
        self.v.refresh_from_db();self.assertEqual(self.v.review_status,'IN_REVIEW')

    def test_xss_escaped_in_resource_and_agent_views(self):
        payload='<script>alert(123)</script>';self.a.name=payload;self.a.save();self.r.description=payload;self.r.save()
        self.login(self.head)
        for url in [self.au('agent_detail'),reverse('resource_list')]:
            page=self.client.get(url);self.assertContains(page,'&lt;script&gt;alert(123)&lt;/script&gt;');self.assertNotContains(page,payload)

    def test_resource_member_register_head_submit_central_approve(self):
        self.login(self.member)
        self.assertEqual(self.client.post(reverse('resource_create'),{'kind':'TOOL','name':'New tool','description':'No network'}).status_code,302)
        r=Resource.objects.get(name='New tool');self.assertEqual(r.status,'DRAFT')
        url=lambda action:reverse('resource_transition',args=[r.pk,action])
        self.assertDenied(self.client.post(url('submit')))
        self.login(self.reviewer);self.assertDenied(self.client.post(url('approve')));self.assertNotContains(self.client.get(reverse('resource_list')),r.name)
        self.login(self.head);self.assertEqual(self.client.post(url('submit')).status_code,302)
        self.login(self.reviewer);self.assertContains(self.client.get(reverse('resource_list')),r.name);self.assertEqual(self.client.post(url('approve')).status_code,302)
        r.refresh_from_db();self.assertEqual(r.status,'APPROVED');self.assertEqual(r.events.count(),3)
        self.login(self.head);self.assertDenied(self.client.post(reverse('resource_edit',args=[r.pk]),{'kind':'TOOL','name':'Tampered','description':'x'}))

    def test_resource_cross_department_and_return_reason(self):
        self.login(self.other)
        self.assertDenied(self.client.get(reverse('resource_edit',args=[self.pending.pk])))
        self.assertDenied(self.client.post(reverse('resource_transition',args=[self.pending.pk,'submit'])))
        self.assertNotContains(self.client.get(reverse('resource_list')),self.pending.name)
        self.login(self.reviewer)
        u=reverse('resource_transition',args=[self.pending.pk,'return'])
        self.assertEqual(self.client.post(u,{'reason':' '}).status_code,400)
        self.assertEqual(self.client.post(u,{'reason':'Missing info'}).status_code,302)
        self.pending.refresh_from_db();self.assertEqual(self.pending.status,'DRAFT');self.assertEqual(self.pending.events.get().reason,'Missing info')

    def test_approval_rejects_tampered_binding(self):
        self.report();self.state('IN_REVIEW');self.v.resources.add(self.foreign);self.login(self.reviewer)
        self.assertContains(self.postv('agent_version_approve'),'不屬於 Agent 所在部門',status_code=400)
        self.v.refresh_from_db();self.assertEqual(self.v.review_status,'IN_REVIEW')

    def test_improvement_advisory_does_not_interrupt_old_version(self):
        self.report();self.state('APPROVED');self.login(self.head);self.postv('agent_version_activate')
        self.login(self.reviewer);url=self.vu('improvement_create')
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertRedirects(self.client.post(url,{'suggestion':'Add safe checks'}),self.au('agent_detail'))
        i=Improvement.objects.get();self.assertIsNone(i.target_version_id)
        self.a.refresh_from_db();self.v.refresh_from_db();self.assertTrue(self.v.is_current);self.assertEqual(self.a.operational_status,'ACTIVE')
        self.login(self.head);self.assertContains(self.client.get(self.au('agent_detail')),i.suggestion)
        self.login(self.member);self.assertContains(self.client.get(self.au('agent_detail')),i.suggestion)
        self.assertTrue(History.objects.filter(agent=self.a,action='SUGGEST_IMPROVEMENT').exists())

    def test_improvement_cross_department_and_role(self):
        self.state('IN_REVIEW');self.login(self.head);self.assertDenied(self.client.post(self.vu('improvement_create'),{'suggestion':'x'}))
        i=Improvement.objects.create(source_version=self.v,reviewer=self.reviewer,suggestion='private suggestion')
        self.login(self.other);self.assertDenied(self.client.get(self.au('agent_detail')))
        self.login(self.member);self.assertDenied(self.client.post(self.vu('improvement_create'),{'suggestion':'x'}))
        self.assertEqual(Improvement.objects.count(),1)

    def test_removed_improvement_workflow_cannot_be_called(self):
        i=Improvement.objects.create(source_version=self.v,reviewer=self.reviewer,suggestion='old suggestion')
        self.login(self.reviewer)
        prefix=reverse('agent_list')+'improvements/'
        self.assertEqual(self.client.get(prefix).status_code,404)
        for action in ('link','complete','reject'):
            self.assertEqual(self.client.post(f'{prefix}{i.pk}/{action}/',{'reason':'x'}).status_code,404)
        i.refresh_from_db();self.assertEqual(i.status,'PENDING')

    def test_dashboard_scopes_counts_and_renders(self):
        self.login(self.head);page=self.client.get(reverse('governance_dashboard'));self.assertEqual(page.status_code,200);self.assertEqual(page.context['total'],1);self.assertNotContains(page,self.fin.name)
        self.assertEqual(page.context['pending_knowledge'],1);self.assertEqual(page.context['pending_tools'],0)
        self.assertContains(page,'已核准但尚未正式啟用');self.assertNotContains(page,'部門覆蓋率');self.assertNotContains(page,'版本測試通過率')
        self.login(self.reviewer);page=self.client.get(reverse('governance_dashboard'));self.assertEqual(page.status_code,200);self.assertEqual(page.context['total'],2);self.assertContains(page,self.fin.name)
        self.assertEqual(sum(r['count'] for r in page.context['statuses']),2)
        self.assertEqual(sum(r.agent_count for r in page.context['departments']),2)

    def test_production_context_hides_demo_password(self):
        with override_settings(DEBUG=False):
            self.assertNotContains(self.client.get(reverse('login')),'Aa12345678')
        with override_settings(DEBUG=True):
            self.assertContains(self.client.get(reverse('login')),'本機測試帳號提醒')

    def test_admin_cannot_bypass_business_state_machine(self):
        admin=User.objects.create_superuser('technical',password='secure-test-password',email='demo@example.invalid',role='CENTRAL_REVIEWER')
        self.login(admin)
        self.assertDenied(self.client.get(reverse('admin:agents_agent_add')))
        self.assertDenied(self.client.post(reverse('admin:agents_agent_change',args=[self.a.pk]),{'name':'forged','operational_status':'ACTIVE'}))
        self.a.refresh_from_db();self.assertEqual(self.a.operational_status,'NOT_LAUNCHED')

    def test_review_date_visible_even_after_return(self):
        self.state('IN_REVIEW');self.login(self.reviewer)
        self.postv('agent_version_return',{'reason':'needs work'})
        for url in [reverse('agent_list'),self.au('agent_detail')]:
            self.assertContains(self.client.get(url),'最後審查日')
            self.assertNotContains(self.client.get(url),'尚無審查') if url==self.au('agent_detail') else None

    def test_resource_form_and_version_forms_render(self):
        self.login(self.head)
        for url in [reverse('resource_create'),reverse('resource_edit',args=[self.pending.pk]),reverse('agent_create'),self.au('agent_version_create'),self.vu('agent_version_edit')]:
            response=self.client.get(url)
            self.assertIn(response.status_code,[200,403])
        self.assertContains(self.client.get(reverse('agent_create')),self.r.name)
        self.assertContains(self.client.get(self.au('agent_version_create')),self.tool.name)

    def test_demo_password_notice_hidden_off_loopback(self):
        with override_settings(DEBUG=True):
            self.assertNotContains(self.client.get(reverse('login'),REMOTE_ADDR='192.0.2.8'),'Aa12345678')

    def test_valid_csrf_allows_permitted_action(self):
        self.report();self.state('IN_REVIEW');client=Client(enforce_csrf_checks=True);client.force_login(self.reviewer)
        response=client.get(reverse('review_queue'));self.assertEqual(response.status_code,200)
        token=client.cookies['csrftoken'].value
        self.assertEqual(client.post(self.vu('agent_version_approve'),{'csrfmiddlewaretoken':token}).status_code,302)
        self.v.refresh_from_db();self.assertEqual(self.v.review_status,'APPROVED')
