from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Profile, User


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    extra = 0


@admin.register(User)
class TaqseemaUserAdmin(UserAdmin):
    inlines = [ProfileInline]
    list_display = ("phone", "email", "first_name", "last_name", "role", "is_active", "date_joined")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("username", "email", "first_name", "last_name", "phone")
    fieldsets = UserAdmin.fieldsets + (("بيانات تقسيمة", {"fields": ("role", "phone")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("بيانات تقسيمة", {"fields": ("phone", "email", "role")}),)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "city", "position", "skill_level", "updated_at")
    list_filter = ("position", "city")
    search_fields = ("user__phone", "user__email", "city")
