from django.db import models
from django.conf import settings


class Agent(models.Model):
    """AI Agent 基本資料"""

    class OperationalStatus(models.TextChoices):
        NOT_LAUNCHED = "NOT_LAUNCHED", "尚未正式啟用"
        ACTIVE = "ACTIVE", "已啟用"
        DISABLED = "DISABLED", "已停用"

    name = models.CharField(
        max_length=150,
        verbose_name="Agent 名稱"
    )

    department = models.ForeignKey(
        "accounts.Department",
        on_delete=models.PROTECT,
        related_name="agents",
        verbose_name="所屬部門"
    )

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_agents",
        verbose_name="負責主管"
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_agents",
        verbose_name="建立者"
    )

    operational_status = models.CharField(
        max_length=20,
        choices=OperationalStatus.choices,
        default=OperationalStatus.NOT_LAUNCHED,
        verbose_name="整體運作狀態"
    )

    # 永久保留是否曾經正式啟用的紀錄
    ever_activated = models.BooleanField(
        default=False,
        verbose_name="是否曾正式啟用"
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="建立時間"
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="最後修改時間"
    )

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "AI Agent"
        verbose_name_plural = "AI Agents"
        ordering = ["-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                name="unique_agent_name"
            )
        ]


class AgentVersion(models.Model):
    """AI Agent 版本資料"""

    class ReviewStatus(models.TextChoices):
        DRAFT = "DRAFT", "草稿"
        IN_REVIEW = "IN_REVIEW", "審查中"
        APPROVED = "APPROVED", "已核准"

    class TestStatus(models.TextChoices):
        NOT_TESTED = "NOT_TESTED", "尚未測試"
        TESTING = "TESTING", "測試中"
        PASSED = "PASSED", "通過"
        FAILED = "FAILED", "未通過"

    agent = models.ForeignKey(
        Agent,
        on_delete=models.PROTECT,
        related_name="versions",
        verbose_name="所屬 Agent"
    )

    version_number = models.CharField(
        max_length=30,
        verbose_name="版本號"
    )

    purpose = models.TextField(
        verbose_name="Agent 用途"
    )

    knowledge_bases = models.JSONField(
        default=list,
        blank=True,
        verbose_name="使用的知識庫"
    )

    tools = models.JSONField(
        default=list,
        blank=True,
        verbose_name="使用的工具"
    )

    resources = models.ManyToManyField("Resource", blank=True, related_name="versions")

    test_status = models.CharField(
        max_length=20,
        choices=TestStatus.choices,
        default=TestStatus.NOT_TESTED,
        verbose_name="測試狀態"
    )

    review_status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.DRAFT,
        verbose_name="審查狀態"
    )

    is_current = models.BooleanField(
        default=False,
        verbose_name="是否為正式使用版本"
    )

    change_description = models.TextField(
        blank=True,
        verbose_name="版本修改說明"
    )

    resource_usage_reason = models.TextField(
        blank=True,
        verbose_name="不使用知識庫或工具的原因"
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_agent_versions",
        verbose_name="版本建立者"
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="建立時間"
    )

    class Meta:
        verbose_name = "Agent 版本"
        verbose_name_plural = "Agent 版本"
        ordering = ["-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["agent", "version_number"],
                name="unique_agent_version_number"
            ),
            models.UniqueConstraint(
                fields=["agent"],
                condition=models.Q(is_current=True),
                name="unique_current_version_per_agent"
            )
        ]

    def __str__(self):
        return f"{self.agent.name} - {self.version_number}"


class TestReport(models.Model):
    """Agent 版本測試報告"""

    class Result(models.TextChoices):
        PASSED = "PASSED", "通過"
        FAILED = "FAILED", "未通過"

    version = models.ForeignKey(
        AgentVersion,
        on_delete=models.PROTECT,
        related_name="test_reports",
        verbose_name="測試版本"
    )

    tested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="test_reports",
        verbose_name="測試人員"
    )

    result = models.CharField(
        max_length=20,
        choices=Result.choices,
        verbose_name="測試結果"
    )

    test_cases = models.JSONField(
        default=list,
        verbose_name="測試案例"
    )

    remark = models.TextField(
        blank=True,
        verbose_name="測試備註"
    )

    tested_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="測試時間"
    )

    is_confirmed = models.BooleanField(default=False, verbose_name="是否經負責主管確認")
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="confirmed_test_reports", verbose_name="確認主管"
    )
    confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name="主管確認時間")

    def __str__(self):
        return f"{self.version} - {self.get_result_display()}"

    class Meta:
        verbose_name = "測試報告"
        verbose_name_plural = "測試報告"
        ordering = ["-tested_at"]


class Review(models.Model):
    """中央管理者審查紀錄"""

    class Decision(models.TextChoices):
        APPROVED = "APPROVED", "核准"
        RETURNED = "RETURNED", "退回"

    version = models.ForeignKey(
        AgentVersion,
        on_delete=models.PROTECT,
        related_name="reviews",
        verbose_name="審查版本"
    )

    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="agent_reviews",
        verbose_name="審查人員"
    )

    decision = models.CharField(
        max_length=20,
        choices=Decision.choices,
        verbose_name="審查結果"
    )

    reason = models.TextField(
        verbose_name="審查意見"
    )

    reviewed_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="審查時間"
    )

    def __str__(self):
        return f"{self.version} - {self.get_decision_display()}"

    class Meta:
        verbose_name = "Agent 審查紀錄"
        verbose_name_plural = "Agent 審查紀錄"
        ordering = ["-reviewed_at"]


class Improvement(models.Model):
    """Agent 改善建議"""

    class Priority(models.TextChoices):
        HIGH = "HIGH", "高"
        MEDIUM = "MEDIUM", "中"
        LOW = "LOW", "低"

    class Status(models.TextChoices):
        PENDING = "PENDING", "待改善"
        COMPLETED = "COMPLETED", "已完成"
        REJECTED = "REJECTED", "不採納"

    source_version = models.ForeignKey(
        AgentVersion,
        on_delete=models.PROTECT,
        related_name="source_improvements",
        verbose_name="建議來源版本"
    )

    target_version = models.ForeignKey(
        AgentVersion,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="target_improvements",
        verbose_name="預計改善版本"
    )

    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_improvements",
        verbose_name="建議提出者"
    )

    suggestion = models.TextField(
        verbose_name="改善建議"
    )

    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.MEDIUM,
        verbose_name="優先程度"
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="處理狀態"
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="建立時間"
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="完成時間"
    )

    def __str__(self):
        return f"{self.source_version} - 改善建議"

    class Meta:
        verbose_name = "Agent 改善建議"
        verbose_name_plural = "Agent 改善建議"
        ordering = ["-created_at"]


class History(models.Model):
    """Agent 重要操作操作紀錄"""

    agent = models.ForeignKey(
        Agent,
        on_delete=models.PROTECT,
        related_name="history_records",
        verbose_name="所屬 Agent"
    )

    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="agent_history",
        verbose_name="操作人員"
    )

    action = models.CharField(
        max_length=50,
        verbose_name="操作類型"
    )

    old_value = models.JSONField(
        null=True,
        blank=True,
        verbose_name="修改前資料"
    )

    new_value = models.JSONField(
        null=True,
        blank=True,
        verbose_name="修改後資料"
    )

    remark = models.TextField(
        blank=True,
        verbose_name="操作備註"
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="操作時間"
    )

    ACTION_LABELS = {
        "CREATE": "建立 Agent",
        "EDIT_AGENT": "修改基本資料",
        "CREATE_VERSION": "建立新版本",
        "UPDATE": "建立新版本",
        "EDIT_DRAFT": "修改版本設定",
        "SUBMIT_REVIEW": "提交中央審查",
        "APPROVE_VERSION": "中央核准版本",
        "RETURN_VERSION": "中央退回版本",
        "CREATE_TEST_REPORT": "新增測試報告",
        "CONFIRM_TEST_REPORT": "主管確認測試報告",
        "ACTIVATE_VERSION": "正式啟用版本",
        "SWITCH_CURRENT_VERSION": "切換正式版本",
        "DISABLE_BY_DEPARTMENT": "部門停用 Agent",
        "EMERGENCY_DISABLE": "中央緊急停用",
        "WITHDRAW_REVIEW_ON_DISABLE": "停用時撤回待審版本",
        "SUGGEST_IMPROVEMENT": "提出改善建議",
        "MIGRATE_DISABLED_FLAGS": "系統狀態資料整理",
        "DEMO_SEED": "建立版本紀錄",
    }

    def get_action_display(self):
        return self.ACTION_LABELS.get(self.action, self.action)

    def __str__(self):
        return f"{self.agent.name} - {self.action}"

    class Meta:
        verbose_name = "Agent 操作紀錄"
        verbose_name_plural = "Agent 操作紀錄"
        ordering = ["-created_at"]


class Resource(models.Model):
    """A department-owned knowledge base or tool; approved records are immutable."""
    class Kind(models.TextChoices):
        KNOWLEDGE = 'KNOWLEDGE', '知識庫'
        TOOL = 'TOOL', '工具'

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', '草稿'
        IN_REVIEW = 'IN_REVIEW', '審查中'
        APPROVED = 'APPROVED', '已核准'

    department = models.ForeignKey('accounts.Department', on_delete=models.PROTECT)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    name = models.CharField(max_length=150)
    description = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='registered_resources')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['kind', 'name', 'pk']
        constraints = [models.UniqueConstraint(fields=['department', 'kind', 'name', 'description'], name='unique_resource_definition')]

    def __str__(self):
        return f'{self.name}（{self.get_kind_display()}）'


class ResourceEvent(models.Model):
    resource = models.ForeignKey(Resource, on_delete=models.PROTECT, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=20)
    old_value = models.JSONField(default=dict)
    new_value = models.JSONField(default=dict)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
