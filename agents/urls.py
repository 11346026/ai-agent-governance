
from django.urls import path
from . import views, governance_views as governance

urlpatterns = [
    path("dashboard/", governance.governance_dashboard, name="governance_dashboard"),
    path("resources/", governance.resource_list, name="resource_list"),
    path("resources/create/", governance.resource_edit, name="resource_create"),
    path("resources/<int:pk>/edit/", governance.resource_edit, name="resource_edit"),
    path("resources/<int:pk>/<str:action>/", governance.resource_transition, name="resource_transition"),
    path("<int:pk>/versions/<int:version_pk>/improvements/create/", governance.improvement_create, name="improvement_create"),
    path("", views.agent_list, name="agent_list"),

    path(
    "<int:pk>/edit/",
    views.agent_edit,
    name="agent_edit"
    ),

    path(
    "<int:pk>/disable/",
    views.agent_disable,
    name="agent_disable"
    ),
        
    path("create/", views.agent_create, name="agent_create"),

    path(
        "<int:pk>/",
        views.agent_detail,
        name="agent_detail"
    ),

    path(
        "<int:pk>/versions/create/",
        views.agent_version_create,
        name="agent_version_create"
    ),

    path(
    "<int:pk>/versions/<int:version_pk>/edit/",
    views.agent_version_edit,
    name="agent_version_edit"
    ),

    path(
    "<int:pk>/versions/<int:version_pk>/submit/",
    views.agent_version_submit,
    name="agent_version_submit"
    ),

    path(
    "review/",
    views.review_queue,
    name="review_queue"
    ),

    path(
        "<int:pk>/versions/<int:version_pk>/test-reports/create/",
        views.test_report_create,
        name="test_report_create"
    ),
    path(
        "<int:pk>/versions/<int:version_pk>/test-reports/",
        views.test_report_list,
        name="test_report_list"
    ),
    path(
        "<int:pk>/versions/<int:version_pk>/test-reports/<int:report_pk>/confirm/",
        views.test_report_confirm,
        name="test_report_confirm"
    ),

    path(
        "<int:pk>/versions/<int:version_pk>/activate/",
        views.agent_version_activate,
        name="agent_version_activate"
    ),

    path(
    "<int:pk>/versions/<int:version_pk>/approve/",
    views.agent_version_approve,
    name="agent_version_approve"
    ),

    path(
        "<int:pk>/versions/<int:version_pk>/return/",
        views.agent_version_return,
        name="agent_version_return"
    ),
]
