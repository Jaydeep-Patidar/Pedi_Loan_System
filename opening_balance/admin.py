from django.contrib import admin

from .models import MemberOpeningBalance, OpeningBalanceAuditLog, SystemOpeningBalance


@admin.register(SystemOpeningBalance)
class SystemOpeningBalanceAdmin(admin.ModelAdmin):
    list_display = ['amount', 'opening_date', 'is_active', 'created_by', 'created_at']
    list_filter = ['is_active', 'opening_date']
    readonly_fields = ['created_at', 'updated_at', 'created_by', 'updated_by']
    search_fields = ['description']

    def save_model(self, request, obj, form, change):
        # Keep audit safe even if admin "Add" form doesn't submit created_by.
        if not change and not obj.created_by_id:
            obj.created_by = request.user
        if obj.updated_by_id is None:
            obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MemberOpeningBalance)
class MemberOpeningBalanceAdmin(admin.ModelAdmin):
    list_display = [
        'member',
        'opening_contribution_balance',
        'is_active',
        'created_at',
        'updated_at',
    ]
    list_filter = ['is_active']
    search_fields = ['member__user__username', 'member__user__first_name', 'opening_notes']
    readonly_fields = ['created_at', 'updated_at', 'created_by', 'updated_by']

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        # Keep audit safe even if admin "Add" form doesn't submit created_by.
        if not change and not obj.created_by_id:
            obj.created_by = request.user
        if obj.updated_by_id is None:
            obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(OpeningBalanceAuditLog)
class OpeningBalanceAuditLogAdmin(admin.ModelAdmin):
    list_display = ['record_type', 'record_id', 'action', 'member', 'performed_by', 'performed_at']
    list_filter = ['record_type', 'action', 'performed_at']
    readonly_fields = [
        'record_type', 'record_id', 'member', 'action',
        'old_values', 'new_values', 'performed_by', 'performed_at', 'notes',
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
