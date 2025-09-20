"""
JWT Authentication Views for MCP Contrib

Provides simple JWT token issuance for MCP building server authentication.
"""

import jwt
from django.contrib.auth import authenticate
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny


class TokenIssueView(APIView):
    """
    Issue JWT tokens for MCP authentication.
    
    POST /mcp-auth/token/
    Request: {"username": "admin", "password": "secret"}
    Response: {"token": "jwt-token-here", "character_id": 123}
    """
    permission_classes = [AllowAny]
    
    def post(self, request):
        username = request.data.get('username')
        password = request.data.get('password')
        
        if not username or not password:
            return Response(
                {'error': 'Username and password required'}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Authenticate user
        user = authenticate(username=username, password=password)
        if not user:
            return Response(
                {'error': 'Invalid credentials'}, 
                status=status.HTTP_401_UNAUTHORIZED
            )
        
        # Get first character (assume single character per user for now)
        characters = list(user.characters)
        character = characters[0] if characters else None
        if not character:
            return Response(
                {'error': 'No character found for user'}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Create JWT payload (no expiration for now)
        payload = {
            'user_id': user.id,
            'character_id': character.id,
            'username': user.username
        }
        
        # Use simple secret key (not secure, but we don't care for now)
        secret_key = getattr(settings, 'MCP_JWT_SECRET_KEY', 'mcp-secret-key')
        token = jwt.encode(payload, secret_key, algorithm='HS256')
        
        return Response({
            'token': token,
            'character_id': character.id,
            'username': user.username
        })