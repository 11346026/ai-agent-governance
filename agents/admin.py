
from django.contrib import admin

from .models import (
    Agent,
    AgentVersion,
    TestReport,
    Review,
    Improvement,
    History,
    Resource, ResourceEvent,
)


class GovernanceReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


@admin.register(Agent)
class AgentAdmin(GovernanceReadOnlyAdmin):
    list_display = (
        "name",
        "department",
        "owner",
        "operational_status",
        "created_at",
    )

    search_fields = ("name",)
    list_filter = ("operational_status", "department")


@admin.register(AgentVersion)
class AgentVersionAdmin(GovernanceReadOnlyAdmin):
    list_display = (
        "agent",
        "version_number",
        "test_status",
        "review_status",
        "is_current",
    )

    list_filter = ("test_status", "review_status")
    search_fields = ("agent__name", "version_number")


@admin.register(TestReport)
class TestReportAdmin(GovernanceReadOnlyAdmin):
    list_display = ("version", "tested_by", "result", "is_confirmed", "confirmed_by", "tested_at")
    list_filter = ("result", "is_confirmed")


@admin.register(Review)
class ReviewAdmin(GovernanceReadOnlyAdmin):
    list_display = ("version", "reviewer", "decision", "reviewed_at")
    list_filter = ("decision",)


@admin.register(Improvement)
class ImprovementAdmin(GovernanceReadOnlyAdmin):
    list_display = ("source_version", "priority", "status", "created_at")
    list_filter = ("priority", "status")


@admin.register(History)
class HistoryAdmin(GovernanceReadOnlyAdmin):
    list_display = ("agent", "changed_by", "action", "created_at")
    list_filter = ("action",)
    search_fields = ("agent__name", "action")

admin.site.register(Resource, GovernanceReadOnlyAdmin)
admin.site.register(ResourceEvent, GovernanceReadOnlyAdmin)
