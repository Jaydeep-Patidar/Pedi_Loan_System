from django.urls import path

from . import views

urlpatterns = [
    path('staff/opening-balance/', views.opening_dashboard, name='opening_dashboard'),
    path('staff/opening-balance/system/', views.system_opening_balance_list, name='opening_balance_list'),
    path(
        'staff/opening-balance/system/create/',
        views.create_system_opening_balance,
        name='create_system_opening_balance',
    ),
    path(
        'staff/opening-balance/system/<int:pk>/edit/',
        views.edit_system_opening_balance,
        name='edit_system_opening_balance',
    ),
    path(
        'staff/opening-balance/members/',
        views.member_opening_balance_list,
        name='member_opening_balance_list',
    ),
    path(
        'staff/opening-balance/members/create/',
        views.create_member_opening_balance,
        name='create_member_opening_balance',
    ),
    path(
        'staff/opening-balance/members/<int:pk>/edit/',
        views.edit_member_opening_balance,
        name='member_opening_edit',
    ),
    path(
        'staff/opening-balance/import/',
        views.import_opening_balances,
        name='import_opening_balances',
    ),
    path(
        'staff/opening-balance/import/template/',
        views.download_import_template,
        name='opening_balance_import_template',
    ),
    path('staff/opening-balance/history/', views.opening_history, name='opening_history'),
]
