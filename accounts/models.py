
from django.db import models
from django.contrib.auth.models import AbstractUser


class Department(models.Model):
    """企業部門資料"""

    name = models.CharField(
        max_length=100,
        unique=True,
        verbose_name="部門名稱"
    )

    code = models.CharField(
        max_length=20,
        unique=True,
        verbose_name="部門代碼"
    )

    description = models.TextField(
        blank=True,
        verbose_name="部門說明"
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name="是否啟用"
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="建立時間"
    )

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "部門"
        verbose_name_plural = "部門"


class User(AbstractUser):
    """系統自訂使用者"""

    REQUIRED_FIELDS = ["email", "role"]

    class Role(models.TextChoices):
        DEPARTMENT_HEAD = "DEPARTMENT_HEAD", "部門主管"
        CENTRAL_REVIEWER = "CENTRAL_REVIEWER", "中央審查者"
        DEPARTMENT_MEMBER = "DEPARTMENT_MEMBER", "部門成員"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        verbose_name="使用者角色"
    )

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="users",
        verbose_name="所屬部門"
    )

    class Meta:
        verbose_name = "使用者"
        verbose_name_plural = "使用者"

    
    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"
