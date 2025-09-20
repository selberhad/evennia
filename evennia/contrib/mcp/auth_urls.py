"""
URL routing for MCP JWT authentication endpoints.

To use in your game, add to mygame/web/urls.py:
    path("mcp-auth/", include("evennia.contrib.mcp.auth_urls")),
"""

from django.urls import path
from . import auth_views

urlpatterns = [
    path("token/", auth_views.TokenIssueView.as_view(), name="mcp-token"),
]