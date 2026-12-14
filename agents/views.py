
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest
from .resource_logic import prepare_form, chosen_resources, snapshots, binding_errors
from django.db.models import Prefetch, Q, Max
from django.contrib import messages
from accounts.models import Department, User
from django.views.decorators.http import require_POST, require_http_methods
from django.utils import timezone

from .models import (
    Agent,
    AgentVersion,
    TestReport,
    Review,
    History, Improvement
)

from .forms import (
    AgentCreateForm,
    AgentEditForm,
    AgentVersionCreateForm,
    AgentVersionEditForm
)


@login_required
def agent_list(request):
    """顯示使用者有權查看的 Agent，支援搜尋及篩選"""

    # 1. 取得 Agent 資料
    agents = Agent.objects.select_related(
        "department",
        "owner"
    ).prefetch_related("versions")

    # 2. 角色權限限制
    if request.user.role in ("DEPARTMENT_HEAD", "DEPARTMENT_MEMBER"):

        agents = agents.filter(
            department=request.user.department, department__is_active=True
        )

    elif request.user.role == "CENTRAL_REVIEWER":
        agents = agents.prefetch_related(None).prefetch_related(Prefetch("versions", queryset=AgentVersion.objects.exclude(review_status=AgentVersion.ReviewStatus.DRAFT)))

    else:
        raise PermissionDenied("沒有查看 Agent 的權限")

    # 3. 關鍵字搜尋
    keyword = request.GET.get("q", "").strip()

    if keyword:
        agents = agents.filter(
            Q(name__icontains=keyword)
            | Q(owner__username__icontains=keyword)
            | Q(owner__first_name__icontains=keyword)
            | Q(owner__last_name__icontains=keyword)
        )

    # 4. 部門篩選（中央審查者限定）
    department_id = request.GET.get(
        "department", ""
    ).strip()

    if (
        request.user.role == "CENTRAL_REVIEWER"
        and department_id.isascii() and department_id.isdigit() and len(department_id) <= 10
    ):
        agents = agents.filter(
            department_id=int(department_id)
        )

    # 5. 運作狀態篩選
    status = request.GET.get(
        "status", ""
    ).strip()

    valid_statuses = [
        value for value, label
        in Agent.OperationalStatus.choices
    ]

    if status in valid_statuses:
        agents = agents.filter(
            operational_status=status
        )

    departments = Department.objects.all().order_by("name") if request.user.role == "CENTRAL_REVIEWER" else Department.objects.filter(pk=request.user.department_id)

    version_q = request.GET.get("version", "").strip()[:30]
    review_q = request.GET.get("review", "").strip()
    vf = AgentVersion.objects.all()
    if request.user.role == "CENTRAL_REVIEWER":
        vf = vf.exclude(review_status=AgentVersion.ReviewStatus.DRAFT)
    if version_q:
        vf = vf.filter(version_number__icontains=version_q)
    if review_q in AgentVersion.ReviewStatus.values:
        vf = vf.filter(review_status=review_q)
    if version_q or review_q in AgentVersion.ReviewStatus.values:
        agents = agents.filter(pk__in=vf.values("agent_id"))
    # 6. 排序
    agents = agents.annotate(last_review_at=Max("versions__reviews__reviewed_at")).order_by("-created_at")

    # 7. 傳送資料至前端
    return render(
        request,
        "agents/agent_list.html",
        {
            "agents": agents,
            "keyword": keyword,
            "selected_department": department_id,
            "selected_status": status,
            "status_choices": Agent.OperationalStatus.choices,
            "departments": departments,
            "version_q": version_q, "review_q": review_q, "review_choices": AgentVersion.ReviewStatus.choices,
        }
    )




@login_required
def agent_detail(request, pk):
    """顯示 Agent 詳細資料，依角色限制可查看的版本"""

    # 先確認使用者的角色
    if request.user.role in ("DEPARTMENT_HEAD", "DEPARTMENT_MEMBER"):

        # 部門主管只能查看自己部門的 Agent
        agents = Agent.objects.filter(
            department=request.user.department, department__is_active=True,
        )

        # 部門主管可以查看所有版本，包括草稿
        version_queryset = AgentVersion.objects.all()

    elif request.user.role == "CENTRAL_REVIEWER":

        # 中央審查者可以查看所有部門的 Agent
        agents = Agent.objects.all()

        # 中央審查者只能查看審查中及已核准版本
        version_queryset = AgentVersion.objects.exclude(
            review_status=AgentVersion.ReviewStatus.DRAFT
        )

    else:
        raise PermissionDenied("沒有查看 Agent 的權限")

    # 取得 Agent，並預先載入符合權限的版本
    agents = agents.select_related(
        "department",
        "owner"
    ).prefetch_related(
        Prefetch(
            "versions",
            queryset=version_queryset.order_by("-created_at")
        )
    )

    agent = get_object_or_404(agents.annotate(last_review_at=Max("versions__reviews__reviewed_at")), pk=pk)

    history = agent.history_records.select_related("changed_by")

    # 中央審查者只能查看已送審或已核准的資訊；
    # 草稿編輯紀錄可能包含尚未提交的內容，因此不向中央顯示。
    if request.user.role == "CENTRAL_REVIEWER":
        history = history.exclude(action="EDIT_DRAFT")

    return render(
        request,
        "agents/agent_detail.html",
        {"agent": agent, "history": history, "suggestions": Improvement.objects.filter(source_version__agent=agent).select_related("source_version", "reviewer").order_by("-created_at")} 
    )


@login_required
def agent_edit(request, pk):
    """編輯 Agent 基本資料"""

    # 1. 只有部門主管可以編輯
    if request.user.role != "DEPARTMENT_HEAD":
        raise PermissionDenied("只有部門主管可以編輯 Agent")

    # 2. 只能編輯自己部門、自己負責的 Agent
    agent = get_object_or_404(
        Agent,
        pk=pk,
        department=request.user.department,
        department__is_active=True,
        owner=request.user,
    )

    # 停用後只能查看，不允許修改基本資料

    if agent.operational_status == Agent.OperationalStatus.DISABLED:
        raise PermissionDenied("此 Agent 已停用，目前只能查看資料")

    # 3. 建立編輯表單
    form = AgentEditForm(
        request.POST or None,
        initial={
            "agent_id": agent.pk,
            "name": agent.name,
        }
    )

    # 4. 使用者提交表單
    if request.method == "POST" and form.is_valid():

        with transaction.atomic():

            # 重新取得並鎖定 Agent
            agent = get_object_or_404(
                Agent.objects.select_for_update(),
                pk=pk,
                department=request.user.department,
                department__is_active=True,
                owner=request.user,
            )

            # 再次檢查，避免編輯期間 Agent 被其他管理者停用

            if agent.operational_status == Agent.OperationalStatus.DISABLED:
                raise PermissionDenied("此 Agent 已停用，不能修改資料")

            # 保存修改前資料
            old_value = {
                "name": agent.name,
            }

            # 更新 Agent 名稱
            agent.name = form.cleaned_data["name"]

            agent.save(
                update_fields=["name", "updated_at"]
            )

            # 保存修改後資料
            new_value = {
                "name": agent.name,
            }

            # 建立操作歷史
            History.objects.create(
                agent=agent,
                changed_by=request.user,
                action="EDIT_AGENT",
                old_value=old_value,
                new_value=new_value,
                remark="修改 Agent 基本資料"
            )

        return redirect("agent_detail", pk=agent.pk)

    # 5. 顯示編輯頁面
    return render(
        request,
        "agents/agent_edit.html",
        {
            "agent": agent,
            "form": form
        }
    )


@login_required
def agent_create(request):
    """建立 Agent 及初始版本"""

    # 只有部門主管可以新增 Agent
    if request.user.role != "DEPARTMENT_HEAD":
        raise PermissionDenied("只有部門主管可以新增 Agent")

    # 確認使用者有隸屬部門
    department = request.user.department

    if department is None or not department.is_active:
        raise PermissionDenied("使用者沒有有效的所屬部門")

    form = prepare_form(AgentCreateForm(request.POST if request.method == "POST" else None), department)
    form.fields["owner"].queryset = User.objects.filter(
        department=department, role=User.Role.DEPARTMENT_HEAD, is_active=True
    ).order_by("username")
    if not request.method == "POST":
        form.initial["owner"] = request.user.pk

    if request.method == "POST" and form.is_valid():
        if not form.cleaned_data.get("knowledge_resources") and not form.cleaned_data.get("tool_resources") and not form.cleaned_data.get("resource_usage_reason", "").strip():
            form.add_error("resource_usage_reason", "若不使用知識庫及工具，請說明原因，供中央審查。")
            return render(request, "agents/agent_create.html", {"form": form})

        with transaction.atomic():

            selected = chosen_resources(form, department)
            kb, tools = snapshots(selected)
            # 1. 建立 Agent
            agent = Agent.objects.create(
                name=form.cleaned_data["name"],
                department=department,
                owner=form.cleaned_data["owner"],
                created_by=request.user
            )

            # 2. 建立初始版本
            version = AgentVersion.objects.create(
                agent=agent,
                version_number="1.0.0",
                purpose=form.cleaned_data["purpose"],
                knowledge_bases=kb,
                tools=tools,
                created_by=request.user,
                resource_usage_reason=form.cleaned_data.get("resource_usage_reason", "").strip()
            )

            version.resources.set(selected)
            # 3. 建立操作歷史紀錄
           
           
            History.objects.create(
                agent=agent,
                changed_by=request.user,
                action="CREATE",

                # 建立前沒有舊資料
                old_value=None,

                # 保存建立後的完整資料快照
                new_value={
                    "agent": {
                        "id": agent.pk,
                        "name": agent.name,
                        "department": department.name,
                        "owner": agent.owner.username,
                        "created_by": request.user.username,
                    },
                    "version": {
                        "version_number": version.version_number,
                        "purpose": version.purpose,
                        "knowledge_bases": version.knowledge_bases,
                        "tools": version.tools,
                        "test_status": version.test_status,
                        "review_status": version.review_status,
                        "is_current": version.is_current,
                    }
                },

                remark="建立 Agent 及初始版本，保存建立者、負責主管與初始設定"
            )


        # 建立完成後前往詳細資料頁面
        return redirect("agent_detail", pk=agent.pk)

    return render(
        request,
        "agents/agent_create.html",
        {"form": form}
    )



@login_required
def agent_version_create(request, pk):
    """只有 Agent 負責人可以建立新版本"""

    # 1. 確認使用者是部門主管
    if request.user.role != "DEPARTMENT_HEAD":
        raise PermissionDenied("只有部門主管可以更新 Agent")

    # 2. 只能取得自己部門的 Agent
    agent = get_object_or_404(
        Agent,
        pk=pk,
        department=request.user.department,
        department__is_active=True,
    )

    # 3. 確認登入者是否為 Agent 負責人
    if agent.owner != request.user:
        raise PermissionDenied(
            "只有 Agent 負責人可以建立新版本"
        )


    # 停用後只能查看，不允許建立新版本
    if agent.operational_status == Agent.OperationalStatus.DISABLED:
        raise PermissionDenied("此 Agent 已停用，不能建立新版本")

    # 4. 取得最近建立的版本，作為新版本的預設資料
    latest_version = agent.versions.filter(is_current=True).first() or agent.versions.order_by("-created_at").first()

    if latest_version is None:
        raise PermissionDenied("此 Agent 尚無可更新的版本")

    # 5. 建立版本表單
    form = prepare_form(AgentVersionCreateForm(
        request.POST if request.method == "POST" else None,
        initial={
            "agent_id": agent.pk,
            "purpose": latest_version.purpose,
            "knowledge_bases": latest_version.knowledge_bases,
            "tools": latest_version.tools,
            "resource_usage_reason": latest_version.resource_usage_reason,
        }
    ), agent.department, latest_version)

    if request.method == "POST" and form.is_valid():
        if not form.cleaned_data.get("knowledge_resources") and not form.cleaned_data.get("tool_resources") and not form.cleaned_data.get("resource_usage_reason", "").strip():
            form.add_error("resource_usage_reason", "若不使用知識庫及工具，請說明原因，供中央審查。")
            return render(request, "agents/agent_version_create.html", {"agent": agent, "current_version": latest_version, "form": form})

        with transaction.atomic():

            # 鎖定 Agent，避免建立版本期間 Agent 被停用
            agent = get_object_or_404(
                Agent.objects.select_for_update(),
                pk=pk,
                department=request.user.department,
                department__is_active=True,
                owner=request.user,
            )


            if agent.operational_status == Agent.OperationalStatus.DISABLED:
                raise PermissionDenied("此 Agent 已停用，不能建立新版本")

            selected = chosen_resources(form, agent.department)
            kb, tools = snapshots(selected)
            # 建立新的版本資料
            new_version = AgentVersion.objects.create(
                agent=agent,
                version_number=form.cleaned_data["version_number"],
                purpose=form.cleaned_data["purpose"],
                knowledge_bases=kb,
                tools=tools,
                change_description=form.cleaned_data["change_description"],
                resource_usage_reason=form.cleaned_data.get("resource_usage_reason", "").strip(),
                created_by=request.user
            )

            new_version.resources.set(selected)
            # 記錄版本更新歷史
            History.objects.create(
                agent=agent,
                changed_by=request.user,
                action="CREATE_VERSION",
                old_value={
                    "version": latest_version.version_number
                },
                new_value={
                    "version": new_version.version_number,
                    "purpose": new_version.purpose,
                    "knowledge_bases": new_version.knowledge_bases,
                    "tools": new_version.tools,
                    "change_description": new_version.change_description,
                },
                remark="建立 Agent 新版本"
            )

        return redirect("agent_detail", pk=agent.pk)

    return render(
        request,
        "agents/agent_version_create.html",
        {
            "agent": agent,
            "current_version": latest_version,
            "form": form
        }
    )

@login_required
def agent_version_edit(request, pk, version_pk):
    """編輯 Agent 尚未送審的草稿版本"""

    # 1. 確認使用者是部門主管
    if request.user.role not in ("DEPARTMENT_HEAD", "DEPARTMENT_MEMBER"):
        raise PermissionDenied("只有所屬部門人員可以維護草稿")

    # 同部門成員可維護草稿；主管仍須是負責人
    allowed = Agent.objects.filter(department=request.user.department, department__is_active=True)
    if request.user.role == "DEPARTMENT_HEAD":
        allowed = allowed.filter(owner=request.user)
    # 2. 確認 Agent 屬於登入者的部門
    agent = get_object_or_404(
        allowed,
        pk=pk,
    )


    # 停用後只能查看，不允許編輯草稿
    if agent.operational_status == Agent.OperationalStatus.DISABLED:
        raise PermissionDenied("此 Agent 已停用，不能編輯草稿")

    # 3. 取得指定版本，並確認屬於該 Agent
    version = get_object_or_404(
        AgentVersion,
        pk=version_pk,
        agent=agent
    )

    # 4. 只有草稿可以編輯
    if version.review_status != AgentVersion.ReviewStatus.DRAFT:
        raise PermissionDenied("只有草稿版本可以編輯")

    # 5. 建立編輯表單
    form = prepare_form(AgentVersionEditForm(
        request.POST if request.method == "POST" else None,
        initial={
            "purpose": version.purpose,
            "knowledge_bases": version.knowledge_bases,
            "tools": version.tools,
            "change_description": version.change_description,
            "resource_usage_reason": version.resource_usage_reason,
        }
    ), agent.department, version)

    if request.method == "POST" and form.is_valid():
        if not form.cleaned_data.get("knowledge_resources") and not form.cleaned_data.get("tool_resources") and not form.cleaned_data.get("resource_usage_reason", "").strip():
            form.add_error("resource_usage_reason", "若不使用知識庫及工具，請說明原因，供中央審查。")
            return render(request, "agents/agent_version_edit.html", {"agent": agent, "version": version, "form": form})

        with transaction.atomic():

            # 先鎖定 Agent，避免編輯期間 Agent 被停用
            agent = get_object_or_404(
                allowed.select_for_update(),
                pk=pk,
            )


            if agent.operational_status == Agent.OperationalStatus.DISABLED:
                raise PermissionDenied("此 Agent 已停用，不能編輯草稿")

            # 再鎖定版本，避免版本狀態同時被改變
            version = get_object_or_404(
                AgentVersion.objects.select_for_update(),
                pk=version_pk,
                agent=agent
            )

            # 再次確認版本狀態
            if version.review_status != AgentVersion.ReviewStatus.DRAFT:
                raise PermissionDenied("此版本已無法編輯")

            # 保存修改前資料。只要版本內容有變動，先前測試結果就不再有效。
            old_value = {
                "version_number": version.version_number,
                "purpose": version.purpose,
                "knowledge_bases": version.knowledge_bases,
                "tools": version.tools,
                "change_description": version.change_description,
                "resource_usage_reason": version.resource_usage_reason,
                "test_status": version.test_status,
            }

            selected = chosen_resources(form, agent.department)
            kb, tools = snapshots(selected)
            updated_fields = {
                "purpose": form.cleaned_data["purpose"],
                "knowledge_bases": kb,
                "tools": tools,
                "change_description": form.cleaned_data["change_description"],
                "resource_usage_reason": form.cleaned_data.get("resource_usage_reason", "").strip(),
            }
            content_changed = any(
                getattr(version, field) != value
                for field, value in updated_fields.items()
            )
            content_changed = content_changed or set(version.resources.values_list("pk", flat=True)) != {r.pk for r in selected}
            for field, value in updated_fields.items():
                setattr(version, field, value)

            fields_to_save = list(updated_fields.keys())
            if content_changed:
                version.test_status = AgentVersion.TestStatus.NOT_TESTED
                fields_to_save.append("test_status")

            version.save(update_fields=fields_to_save)
            version.resources.set(selected)

            # 保存修改後資料
            new_value = {
                "version_number": version.version_number,
                "purpose": version.purpose,
                "knowledge_bases": version.knowledge_bases,
                "tools": version.tools,
                "change_description": version.change_description,
                "resource_usage_reason": version.resource_usage_reason,
                "test_status": version.test_status,
            }

            # 建立操作歷史
            History.objects.create(
                agent=agent,
                changed_by=request.user,
                action="EDIT_DRAFT",
                old_value=old_value,
                new_value=new_value,
                remark=f"修改 Agent 草稿版本 {version.version_number}"
            )

        return redirect("agent_detail", pk=agent.pk)

    return render(
        request,
        "agents/agent_version_edit.html",
        {
            "agent": agent,
            "version": version,
            "form": form
        }
    )

@login_required
@require_POST
def agent_version_submit(request, pk, version_pk):
    """由 Agent 負責主管提交草稿審查"""

    # 1. 只有部門主管可以提交
    if request.user.role != "DEPARTMENT_HEAD":
        raise PermissionDenied("只有部門主管可以提交審查")

    # 2. 確認 Agent 是登入者負責的 Agent
    agent = get_object_or_404(
        Agent,
        pk=pk,
        department=request.user.department,
        department__is_active=True,
        owner=request.user,
    )

    with transaction.atomic():

        # 先鎖定 Agent，避免提交審查期間 Agent 被停用
        agent = get_object_or_404(
            Agent.objects.select_for_update(),
            pk=pk,
            department=request.user.department,
            department__is_active=True,
            owner=request.user
        )


        if agent.operational_status == Agent.OperationalStatus.DISABLED:
            raise PermissionDenied("此 Agent 已停用，不能提交審查")

        # 3. 鎖定指定版本，避免同時操作
        version = get_object_or_404(
            AgentVersion.objects.select_for_update(),
            pk=version_pk,
            agent=agent
        )

        # 4. 只有草稿可以送審
        if version.review_status != AgentVersion.ReviewStatus.DRAFT:
            raise PermissionDenied("只有草稿版本可以提交審查")

        # 送審前必須有最新且通過的測試報告。
        # FAILED、未測試，或測試狀態與最新報告不一致時，一律不得送審。
        latest_report = version.test_reports.order_by("-tested_at", "-pk").first()

        if latest_report is None:
            messages.error(request, "無法提交審查：尚未建立測試報告，請先完成測試。")
            return redirect("agent_detail", pk=agent.pk)
        if not latest_report.is_confirmed or latest_report.confirmed_by_id != agent.owner_id:
            messages.error(request, "無法提交審查：最新測試報告尚未由指定負責主管確認。")
            return redirect("agent_detail", pk=agent.pk)
        if version.test_status != AgentVersion.TestStatus.PASSED or latest_report.result != TestReport.Result.PASSED:
            messages.error(request, "無法提交審查：最新測試結果未通過。請修正並重新測試，通過後由負責主管確認。")
            return redirect("agent_detail", pk=agent.pk)
        if not version.resources.exists() and not version.resource_usage_reason.strip():
            messages.error(request, "無法提交審查：未使用知識庫或工具，請先補充原因。")
            return redirect("agent_detail", pk=agent.pk)

        errors = binding_errors(version)
        if errors:
            messages.error(request, "無法提交審查：" + "；".join(errors))
            return redirect("agent_detail", pk=agent.pk)

        # 5. 保存修改前狀態
        old_value = {
            "version_number": version.version_number,
            "review_status": version.review_status,
        }

        # 6. 更新為審查中
        version.review_status = AgentVersion.ReviewStatus.IN_REVIEW

        version.save(update_fields=["review_status"])

        # 7. 保存修改後狀態
        new_value = {
            "version_number": version.version_number,
            "review_status": version.review_status,
        }

        # 8. 建立操作歷史
        History.objects.create(
            agent=agent,
            changed_by=request.user,
            action="SUBMIT_REVIEW",
            old_value=old_value,
            new_value=new_value,
            remark=f"提交 Agent 版本 {version.version_number} 審查"
        )

    return redirect("agent_detail", pk=agent.pk)


@login_required
@require_http_methods(["GET", "POST"])
def test_report_create(request, pk, version_pk):
    """同部門主管及成員皆可提交草稿測試報告；僅負責主管可確認結果。"""
    if request.user.role not in ("DEPARTMENT_HEAD", "DEPARTMENT_MEMBER"):
        raise PermissionDenied("只有部門人員可以新增測試報告")

    # 僅限制在登入者所屬的有效部門，不限 Agent 是否由該主管負責。
    # 直接以 Agent 主查詢搭配 department_id 篩選，避免先建立部門 QuerySet 再追加條件。
    agent = get_object_or_404(
        Agent.objects.select_related("department", "owner"),
        pk=pk,
        department_id=request.user.department_id,
        department__is_active=True,
    )
    if agent.operational_status == Agent.OperationalStatus.DISABLED:
        raise PermissionDenied("此 Agent 已停用，不能新增測試報告")

    version = get_object_or_404(AgentVersion, pk=version_pk, agent=agent)
    if version.review_status != AgentVersion.ReviewStatus.DRAFT:
        raise PermissionDenied("只有草稿版本可以新增測試報告；審查中的版本需先退回")

    errors = []
    if request.method == "POST":
        result = request.POST.get("result", "").strip()
        cases_text = request.POST.get("test_cases", "").strip()
        remark = request.POST.get("remark", "").strip()
        if result not in TestReport.Result.values:
            errors.append("請選擇有效的測試結果")
        cases = [line.strip() for line in cases_text.splitlines() if line.strip()]
        if not cases:
            errors.append("至少需要填寫一項測試案例或測試項目")
        if len(cases_text) > 10000 or len(remark) > 5000:
            errors.append("測試案例或備註過長")
        if not errors:
            with transaction.atomic():
                locked_agent = get_object_or_404(
                    Agent.objects.select_for_update(),
                    pk=agent.pk,
                    department_id=request.user.department_id,
                    department__is_active=True,
                )
                locked_version = get_object_or_404(AgentVersion.objects.select_for_update(), pk=version.pk, agent=locked_agent)
                if locked_agent.operational_status == Agent.OperationalStatus.DISABLED:
                    raise PermissionDenied("此 Agent 已停用，不能新增測試報告")
                if locked_version.review_status != AgentVersion.ReviewStatus.DRAFT:
                    raise PermissionDenied("版本已送審，不能再修改測試報告")
                old_status = locked_version.test_status
                report = TestReport.objects.create(
                    version=locked_version, tested_by=request.user, result=result,
                    test_cases=cases, remark=remark, is_confirmed=False,
                )
                # 新報告尚未經負責主管確認，先將版本測試狀態重設，避免沿用舊 PASSED。
                locked_version.test_status = AgentVersion.TestStatus.NOT_TESTED
                locked_version.save(update_fields=["test_status"])
                History.objects.create(
                    agent=locked_agent, changed_by=request.user, action="CREATE_TEST_REPORT",
                    old_value={"test_status": old_status},
                    new_value={"report_id": report.pk, "reported_result": report.result, "confirmed": False},
                    remark=f"{request.user.username} 新增版本 {locked_version.version_number} 測試報告，待負責主管確認",
                )
            messages.success(request, "測試報告已提交，待指定負責主管確認結果。")
            return redirect("test_report_list", pk=agent.pk, version_pk=version.pk)

    return render(request, "agents/test_report_create.html", {
        "agent": agent, "version": version, "errors": errors,
        "result_choices": TestReport.Result.choices,
    })


@login_required
@require_POST
def test_report_confirm(request, pk, version_pk, report_pk):
    """僅指定負責主管可確認最新測試報告。"""
    if request.user.role != "DEPARTMENT_HEAD":
        raise PermissionDenied("只有部門主管可以確認測試報告")
    agent = get_object_or_404(
        Agent.objects.filter(department=request.user.department, department__is_active=True, owner=request.user),
        pk=pk,
    )
    with transaction.atomic():
        agent = get_object_or_404(Agent.objects.select_for_update(), pk=agent.pk, owner=request.user)
        if agent.operational_status == Agent.OperationalStatus.DISABLED:
            raise PermissionDenied("已停用的 Agent 不可確認測試報告")
        version = get_object_or_404(AgentVersion.objects.select_for_update(), pk=version_pk, agent=agent, review_status=AgentVersion.ReviewStatus.DRAFT)
        report = get_object_or_404(TestReport.objects.select_for_update(), pk=report_pk, version=version)
        latest = version.test_reports.order_by("-tested_at", "-pk").first()
        if latest.pk != report.pk:
            raise PermissionDenied("只能確認最新一份測試報告；請以最新結果重新測試")
        if report.is_confirmed:
            messages.info(request, "此測試報告已確認。")
            return redirect("test_report_list", pk=agent.pk, version_pk=version.pk)
        report.is_confirmed = True
        report.confirmed_by = request.user
        report.confirmed_at = timezone.now()
        report.save(update_fields=["is_confirmed", "confirmed_by", "confirmed_at"])
        version.test_status = report.result
        version.save(update_fields=["test_status"])
        History.objects.create(
            agent=agent, changed_by=request.user, action="CONFIRM_TEST_REPORT",
            old_value={"test_status": AgentVersion.TestStatus.NOT_TESTED},
            new_value={"report_id": report.pk, "result": report.result, "confirmed": True},
            remark=f"負責主管確認版本 {version.version_number} 測試報告：{report.get_result_display()}",
        )
    messages.success(request, f"已確認測試結果：{report.get_result_display()}。")
    return redirect("test_report_list", pk=agent.pk, version_pk=version.pk)


@login_required
def test_report_list(request, pk, version_pk):
    """查看指定版本的測試報告。"""
    version = get_object_or_404(
        AgentVersion.objects.select_related("agent", "agent__department", "agent__owner"),
        pk=version_pk, agent_id=pk
    )
    agent = version.agent
    if request.user.role in ("DEPARTMENT_HEAD", "DEPARTMENT_MEMBER"):
        if agent.department_id != request.user.department_id or not agent.department.is_active:
            raise PermissionDenied("不能查看其他部門的測試報告")
    elif request.user.role == "CENTRAL_REVIEWER":
        if version.review_status == AgentVersion.ReviewStatus.DRAFT:
            raise PermissionDenied("中央審查者不能查看尚未提交的草稿測試報告")
    else:
        raise PermissionDenied("沒有查看測試報告的權限")

    reports = version.test_reports.select_related("tested_by", "confirmed_by").all()
    latest_report = reports.first()
    return render(request, "agents/test_report_list.html", {
        "agent": agent, "version": version, "reports": reports, "latest_report": latest_report,
    })


@login_required
def review_queue(request):
    """中央審查者查看所有待審版本"""

    # 1. 只有中央審查者可以查看
    if request.user.role != "CENTRAL_REVIEWER":
        raise PermissionDenied("只有中央審查者可以查看待審清單")

    # 2. 找出所有正在審查中的版本
    pending_versions = AgentVersion.objects.filter(
        review_status=AgentVersion.ReviewStatus.IN_REVIEW,
    ).select_related(
        "agent",
        "agent__department",
        "agent__owner"
    ).prefetch_related("test_reports").order_by("created_at")

    # 3. 顯示待審版本
    return render(
        request,
        "agents/review_queue.html",
        {
            "pending_versions": pending_versions
        }
    )

@login_required
@require_POST
def agent_version_approve(request, pk, version_pk):
    """中央審查者核准 Agent 版本"""

    if request.user.role != "CENTRAL_REVIEWER":
        raise PermissionDenied("只有中央審查者可以核准版本")

    with transaction.atomic():

        # 鎖定 Agent，避免審查期間被停用
        agent = get_object_or_404(
            Agent.objects.select_for_update(),
            pk=pk
        )

        if agent.operational_status == Agent.OperationalStatus.DISABLED:
            raise PermissionDenied("此 Agent 已停用，不能核准版本")

        # 鎖定指定版本
        version = get_object_or_404(
            AgentVersion.objects.select_for_update(),
            pk=version_pk,
            agent=agent
        )

        if version.review_status != AgentVersion.ReviewStatus.IN_REVIEW:
            raise PermissionDenied("此版本目前不在審查中")

        # 核准前資料完整性檢查
        errors = []

        if not agent.name.strip():
            errors.append("Agent 名稱不可空白")
        if not agent.owner_id or not agent.owner.is_active or agent.owner.role != "DEPARTMENT_HEAD" or agent.owner.department_id != agent.department_id:
            errors.append("負責主管不存在、已停用或部門／角色不符")
        if not agent.department_id or not agent.department.is_active:
            errors.append("所屬部門不存在或已停用")
        if not version.version_number.strip():
            errors.append("版本號不可空白")
        if not version.purpose.strip():
            errors.append("Agent 用途不可空白")

        for label, resources in (("知識庫", version.knowledge_bases), ("工具", version.tools)):
            if not isinstance(resources, list):
                errors.append(f"{label}資料格式錯誤")
                continue
            for item in resources:
                if (not isinstance(item, dict)
                        or not isinstance(item.get("name"), str)
                        or not item["name"].strip()
                        or not isinstance(item.get("description"), str)
                        or not item["description"].strip()):
                    errors.append(f"{label}名稱及說明必須完整")
                    break

        errors.extend(binding_errors(version))

        if version.test_status != AgentVersion.TestStatus.PASSED:
            errors.append("測試狀態必須為通過")

        latest_report = version.test_reports.order_by("-tested_at", "-pk").first()
        if latest_report is None:
            errors.append("尚無測試報告")
        elif not latest_report.is_confirmed or latest_report.confirmed_by_id != agent.owner_id:
            errors.append("最新測試報告尚未由指定負責主管確認")
        elif latest_report.result != TestReport.Result.PASSED:
            errors.append("最新一份測試報告未通過，不能核准")
        if not version.resources.exists() and not version.resource_usage_reason.strip():
            errors.append("未使用知識庫或工具，必須填寫原因")

        if errors:
            return render(
                request,
                "agents/review_queue.html",
                {
                    "pending_versions": AgentVersion.objects.filter(
                        review_status=AgentVersion.ReviewStatus.IN_REVIEW,
                    ).select_related(
                        "agent",
                        "agent__department",
                        "agent__owner"
                    ).prefetch_related("test_reports"),
                    "error": "無法核准：" + "；".join(errors)
                },
                status=400
            )

        old_status = version.review_status

        # 更新版本狀態
        version.review_status = AgentVersion.ReviewStatus.APPROVED

        version.save(update_fields=["review_status"])

        # 建立正式審查紀錄
        Review.objects.create(
            version=version,
            reviewer=request.user,
            decision=Review.Decision.APPROVED,
            reason="審查通過"
        )

        # 建立操作歷史
        History.objects.create(
            agent=agent,
            changed_by=request.user,
            action="APPROVE_VERSION",
            old_value={
                "version_number": version.version_number,
                "review_status": old_status
            },
            new_value={
                "version_number": version.version_number,
                "review_status": version.review_status
            },
            remark=f"核准 Agent 版本 {version.version_number}"
        )

    return redirect("review_queue")



@login_required
@require_POST
def agent_version_return(request, pk, version_pk):
    """中央審查者退回 Agent 版本"""

    if request.user.role != "CENTRAL_REVIEWER":
        raise PermissionDenied("只有中央審查者可以退回版本")

    reason = request.POST.get("reason", "").strip()

    if not reason or len(reason) > 5000:
        return HttpResponseBadRequest("退回原因必填，最多 5000 字")

    with transaction.atomic():

        # 鎖定 Agent
        agent = get_object_or_404(
            Agent.objects.select_for_update(),
            pk=pk
        )

        # 已停用 Agent 的舊待審版本仍可由中央退回，以清除待審狀態；核准仍一律禁止。

        # 鎖定指定版本
        version = get_object_or_404(
            AgentVersion.objects.select_for_update(),
            pk=version_pk,
            agent=agent
        )

        if version.review_status != AgentVersion.ReviewStatus.IN_REVIEW:
            raise PermissionDenied("此版本目前不在審查中")

        old_status = version.review_status

        # 退回後恢復草稿狀態
        version.review_status = AgentVersion.ReviewStatus.DRAFT

        version.save(update_fields=["review_status"])

        # 建立審查紀錄
        Review.objects.create(
            version=version,
            reviewer=request.user,
            decision=Review.Decision.RETURNED,
            reason=reason
        )

        # 建立操作歷史
        History.objects.create(
            agent=agent,
            changed_by=request.user,
            action="RETURN_VERSION",
            old_value={
                "version_number": version.version_number,
                "review_status": old_status
            },
            new_value={
                "version_number": version.version_number,
                "review_status": version.review_status,
                "reason": reason
            },
            remark=f"退回 Agent 版本 {version.version_number}：{reason}"
        )

    return redirect("review_queue")


@login_required
@require_POST
def agent_version_activate(request, pk, version_pk):
    """由負責該 Agent 的部門主管正式啟用已核准版本，並原子化切換目前使用版本。"""
    if request.user.role != "DEPARTMENT_HEAD":
        raise PermissionDenied("只有部門主管可以正式啟用 Agent")

    # 僅允許有效部門中、由目前登入主管負責的 Agent。
    # 先做範圍限制，避免透過修改 URL 啟用其他部門的 Agent。
    allowed_agents = Agent.objects.filter(
        department=request.user.department,
        department__is_active=True,
        owner=request.user,
    )

    with transaction.atomic():
        agent = get_object_or_404(
            allowed_agents.select_for_update(),
            pk=pk,
        )
        if agent.operational_status == Agent.OperationalStatus.DISABLED:
            raise PermissionDenied("已停用的 Agent 不可重新啟用")

        version = get_object_or_404(
            AgentVersion.objects.select_for_update(), pk=version_pk, agent=agent
        )
        if version.review_status != AgentVersion.ReviewStatus.APPROVED:
            raise PermissionDenied("只有已核准的版本可以正式啟用")
        if version.test_status != AgentVersion.TestStatus.PASSED:
            raise PermissionDenied("版本測試必須通過才能正式啟用")
        latest_report = version.test_reports.order_by("-tested_at", "-pk").first()
        if latest_report is None or latest_report.result != TestReport.Result.PASSED or not latest_report.is_confirmed or latest_report.confirmed_by_id != agent.owner_id:
            raise PermissionDenied("找不到最新且經指定負責主管確認的通過測試報告，不能正式啟用")
        if not agent.name.strip() or not version.purpose.strip() or not agent.owner_id:
            raise PermissionDenied("Agent 名稱、用途及負責人資料必須完整")

        errors = binding_errors(version)
        if errors:
            messages.error(request, "無法啟用：" + "；".join(errors))
            return redirect("agent_detail", pk=agent.pk)

        current_version = AgentVersion.objects.filter(
            agent=agent, is_current=True
        ).first()
        if current_version and current_version.pk == version.pk and agent.operational_status == Agent.OperationalStatus.ACTIVE:
            messages.info(request, "此版本已經是目前正式使用版本。")
            return redirect("agent_detail", pk=agent.pk)

        previous_state = {
            "operational_status": agent.operational_status,
            "current_version": current_version.version_number if current_version else None,
        }

        # 先解除舊版 current，再設定新版本，整個操作位於同一筆交易。
        AgentVersion.objects.filter(agent=agent, is_current=True).update(is_current=False)
        version.is_current = True
        version.save(update_fields=["is_current"])

        agent.operational_status = Agent.OperationalStatus.ACTIVE
        agent.ever_activated = True
        agent.save(update_fields=["operational_status", "ever_activated", "updated_at"])

        History.objects.create(
            agent=agent,
            changed_by=request.user,
            action="ACTIVATE_VERSION" if current_version is None else "SWITCH_CURRENT_VERSION",
            old_value=previous_state,
            new_value={
                "operational_status": agent.operational_status,
                "current_version": version.version_number,
                "version_id": version.pk,
            },
            remark=(
                f"正式啟用 Agent 版本 {version.version_number}"
                if current_version is None
                else f"正式版本由 {current_version.version_number} 切換為 {version.version_number}"
            ),
        )

    messages.success(request, f"已正式啟用 {agent.name}（版本 {version.version_number}）。")
    return redirect("agent_detail", pk=agent.pk)


@login_required
def agent_disable(request, pk):
    """部門主管一般停用，中央審查者緊急停用 Agent"""

    # 1. 確認使用者角色
    if request.user.role not in [
        "DEPARTMENT_HEAD",
        "CENTRAL_REVIEWER"
    ]:
        raise PermissionDenied("沒有停用 Agent 的權限")

    # 2. 取得有權限操作的 Agent
    agents = Agent.objects.all()

    if request.user.role == "DEPARTMENT_HEAD":
        agents = agents.filter(
            department=request.user.department,
            department__is_active=True,
            owner=request.user
        )

    agent = get_object_or_404(agents, pk=pk)

    # 3. 已停用的 Agent 不可重複停用
    if agent.operational_status == Agent.OperationalStatus.DISABLED:
        raise PermissionDenied("此 Agent 已經停用")

    # 4. GET：顯示停用確認頁面
    if request.method == "GET":
        return render(
            request,
            "agents/agent_disable_confirm.html",
            {"agent": agent}
        )

    # 5. 只允許 POST 修改狀態
    if request.method != "POST":
        raise PermissionDenied("不允許的操作方式")

    # 6. 必須填寫停用原因
    reason = request.POST.get("reason", "").strip()

    if not reason or len(reason) > 5000:
        return render(
            request,
            "agents/agent_disable_confirm.html",
            {
                "agent": agent,
                "error": "請填寫停用原因。"
            }
        )

    # 7. 使用資料庫交易及資料鎖
    with transaction.atomic():

        agent = get_object_or_404(
            Agent.objects.select_for_update(),
            pk=pk,
        )


        # 再次確認權限
        if request.user.role == "DEPARTMENT_HEAD":
            if (
                agent.department_id != request.user.department_id
                or agent.owner_id != request.user.id
                or not agent.department.is_active
            ):
                raise PermissionDenied("沒有停用此 Agent 的權限")

            action = "DISABLE_BY_DEPARTMENT"

        else:
            action = "EMERGENCY_DISABLE"

        # 再次確認狀態，避免重複操作
        if agent.operational_status == Agent.OperationalStatus.DISABLED:
            raise PermissionDenied("此 Agent 已經停用")

        old_status = agent.operational_status
        previous_current = agent.versions.filter(is_current=True).first()
        agent.versions.filter(is_current=True).update(is_current=False)

        # 更新為停用狀態
        agent.operational_status = Agent.OperationalStatus.DISABLED

        agent.save(update_fields=[
            "operational_status",
            "updated_at"
        ])

        # 建立 Agent 停用操作歷史
        History.objects.create(
            agent=agent,
            changed_by=request.user,
            action=action,
            old_value={
                "operational_status": old_status,
                "current_version": previous_current.version_number if previous_current else None,
            },
            new_value={
                "operational_status": agent.operational_status,
                "current_version": None,
                "reason": reason
            },
            remark=reason
        )

        # 停用時自動撤回尚在中央審查中的版本，避免待審案件被隱藏或卡住。
        pending_versions = AgentVersion.objects.select_for_update().filter(
            agent=agent,
            review_status=AgentVersion.ReviewStatus.IN_REVIEW,
        )
        for pending_version in pending_versions:
            old_review_status = pending_version.review_status
            pending_version.review_status = AgentVersion.ReviewStatus.DRAFT
            pending_version.save(update_fields=["review_status"])
            History.objects.create(
                agent=agent,
                changed_by=request.user,
                action="WITHDRAW_REVIEW_ON_DISABLE",
                old_value={
                    "version_number": pending_version.version_number,
                    "review_status": old_review_status,
                },
                new_value={
                    "version_number": pending_version.version_number,
                    "review_status": pending_version.review_status,
                },
                remark=(
                    f"Agent 停用，系統自動撤回版本 "
                    f"{pending_version.version_number} 的待審流程"
                ),
            )

    return redirect("agent_detail", pk=agent.pk)
