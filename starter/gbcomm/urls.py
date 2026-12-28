from django.urls import path

from . import views

urlpatterns = [
    path("api/health/", views.health, name="health"),
    path("api/leaders/", views.leader_list, name="leader-list"),
    path("api/commissions/", views.commission_list, name="commission-list"),
    path("api/commissions/summary/", views.commission_summary, name="commission-summary"),
    path("api/commissions/<str:leader_code>/detail/", views.commission_detail, name="commission-detail"),
    path("api/payout-adjustments/", views.payout_adjustment_create, name="payout-adjustment-create"),
]
