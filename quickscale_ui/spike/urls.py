"""URL configuration for the scratch UI kit comparison page."""

from __future__ import annotations

from django.urls import path

from spike import views

urlpatterns = [
    path("", views.comparison, name="comparison"),
]
