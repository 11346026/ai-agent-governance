"""Create local workflow sample accounts and records without overwriting user data."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from accounts.models import Department, User
from agents.models import Agent, AgentVersion, Resource, ResourceEvent, TestReport, Review, History, Improvement
from agents.resource_logic import snapshots


class Command(BaseCommand):
    help = '建立本機流程測試帳號與案例，不覆寫既有資料。'

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('此指令僅允許在本機 DEBUG 模式建立帳號及流程案例。')
        departments = {}
        for code, name in [('MKT', '行銷部'), ('FIN', '財務部'), ('HR', '人資部'), ('IT', '資訊部')]:
            d, _ = Department.objects.get_or_create(code=code, defaults={'name': name})
            if not d.is_active:
                raise CommandError(f'{code} 部門已停用，不會更改既有資料。')
            departments[code] = d

        def account(username, role, department=None):
            u, new = User.objects.get_or_create(username=username, defaults={'role': role, 'department': department})
            if u.role != role or u.department_id != (department.pk if department else None) or not u.is_active:
                raise CommandError(f'既有 {username} 的角色／部門不符，不會覆寫。')
            if new:
                u.set_password('Aa12345678')
                u.save(update_fields=['password'])
            return u

        central = account('central_admin', 'CENTRAL_REVIEWER')
        for code in departments:
            account(code.lower() + '_manager', 'DEPARTMENT_HEAD', departments[code])
        head = User.objects.get(username='mkt_manager')
        peer = account('mkt_manager2', 'DEPARTMENT_HEAD', departments['MKT'])
        member = account('mkt_member', 'DEPARTMENT_MEMBER', departments['MKT'])
        mkt = departments['MKT']

        selected = []
        resource_specs = [
            ('KNOWLEDGE', '品牌用語手冊', '品牌用語、標示方式及文案規範。'),
            ('TOOL', '文案格式檢查工具', '檢查文案格式是否符合既定規則。'),
        ]
        for kind, name, description in resource_specs:
            r, new = Resource.objects.get_or_create(
                department=mkt, kind=kind, name=name, description=description,
                defaults={'created_by': member, 'status': 'APPROVED'},
            )
            if new:
                for actor, action, before, after in [
                    (member, 'CREATE', '', 'DRAFT'),
                    (head, 'SUBMIT', 'DRAFT', 'IN_REVIEW'),
                    (central, 'APPROVE', 'IN_REVIEW', 'APPROVED'),
                ]:
                    ResourceEvent.objects.create(resource=r, actor=actor, action=action,
                        old_value={'status': before}, new_value={'status': after},
                        reason='資源登錄、送審及核准流程紀錄。')
            if r.status != 'APPROVED':
                raise CommandError('同名資源尚未核准；不會覆寫其狀態。')
            selected.append(r)

        kb, tools = snapshots(selected)
        agent, new = Agent.objects.get_or_create(
            name='品牌文案治理 Agent',
            defaults={'department': mkt, 'owner': head, 'created_by': head,
                      'operational_status': 'ACTIVE', 'ever_activated': True},
        )
        if new:
            History.objects.create(agent=agent, changed_by=head, action='CREATE',
                new_value={'agent_id': agent.pk, 'name': agent.name, 'department': mkt.name,
                           'owner': head.username, 'created_by': head.username},
                remark='建立 Agent 及初始版本。')

            def create_version(number, purpose, status, current=False, change=''):
                v = AgentVersion.objects.create(
                    agent=agent, version_number=number, purpose=purpose,
                    knowledge_bases=kb, tools=tools, test_status='PASSED',
                    review_status=status, is_current=current,
                    change_description=change, created_by=head,
                )
                v.resources.set(selected)
                report = TestReport.objects.create(
                    version=v, tested_by=head, result='PASSED',
                    test_cases=['檢查必填資料完整性', '檢查品牌格式規則'],
                    remark='依測試項目完成流程檢核。', is_confirmed=True,
                    confirmed_by=head, confirmed_at=timezone.now(),
                )
                History.objects.create(agent=agent, changed_by=head, action='CREATE_VERSION',
                    new_value={'version_number': number, 'report_id': report.pk},
                    remark=f'建立版本 {number}。')
                return v

            v1 = create_version('1.0.0', '產出符合品牌規範的宣傳文案。', 'APPROVED', True, '初始版本。')
            Review.objects.create(version=v1, reviewer=central, decision='APPROVED',
                                  reason='已依送審資料完成審查。')
            History.objects.create(agent=agent, changed_by=central, action='APPROVE_VERSION',
                new_value={'version_number': '1.0.0'}, remark='核准版本 1.0.0。')
            History.objects.create(agent=agent, changed_by=head, action='ACTIVATE_VERSION',
                new_value={'current_version': '1.0.0'}, remark='正式啟用版本 1.0.0。')
            v2 = create_version('1.1.0', '新增品牌敏感用詞檢查。', 'IN_REVIEW', False, '新增敏感用詞檢查。')
            History.objects.create(agent=agent, changed_by=head, action='SUBMIT_REVIEW',
                new_value={'version_number': '1.1.0', 'review_status': 'IN_REVIEW'},
                remark='提交版本 1.1.0 進行中央審查。')
            Improvement.objects.create(source_version=v1, reviewer=central,
                suggestion='建議後續版本增加敏感用詞檢查，供部門參考。')

        pending_agent, new = Agent.objects.get_or_create(
            name='待修正 Agent',
            defaults={'department': mkt, 'owner': head, 'created_by': head},
        )
        if new:
            History.objects.create(agent=pending_agent, changed_by=head, action='CREATE',
                new_value={'agent_id': pending_agent.pk, 'name': pending_agent.name,
                           'department': mkt.name, 'owner': head.username},
                remark='建立 Agent 及初始版本。')
            v = AgentVersion.objects.create(
                agent=pending_agent, version_number='1.0.0',
                purpose='檢查測試失敗時的送審阻擋流程。', created_by=head,
                test_status='FAILED',
                resource_usage_reason='此案例只驗證治理流程，不使用外部資源。',
            )
            TestReport.objects.create(
                version=v, tested_by=head, result='FAILED',
                test_cases=['檢查輸出格式是否符合規範'],
                remark='測試結果未通過。', is_confirmed=True,
                confirmed_by=head, confirmed_at=timezone.now(),
            )
            History.objects.create(agent=pending_agent, changed_by=head, action='CREATE_VERSION',
                new_value={'version_number': '1.0.0', 'test_status': 'FAILED'},
                remark='建立初始版本，測試結果未通過。')

        peer_agent, new = Agent.objects.get_or_create(
            name='市場資訊整理 Agent',
            defaults={'department': mkt, 'owner': peer, 'created_by': peer},
        )
        if new:
            AgentVersion.objects.create(agent=peer_agent, version_number='1.0.0',
                purpose='整理公開市場資訊的流程示例。', created_by=peer,
                resource_usage_reason='僅展示治理流程，不使用外部資源。')
            History.objects.create(agent=peer_agent, changed_by=peer, action='CREATE',
                new_value={'agent_id': peer_agent.pk, 'owner': peer.username},
                remark='建立 Agent 及初始版本。')

        self.stdout.write(self.style.SUCCESS('本機流程帳號與案例已就緒；既有帳號密碼及業務資料未覆寫。'))
