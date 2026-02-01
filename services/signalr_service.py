"""SignalR service for real-time message broadcasting."""

import hashlib
import hmac
import json
import logging
import os
import time
from base64 import b64decode, b64encode
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from ..models.stream_events import StreamEvent

logger = logging.getLogger(__name__)


class SignalRService:
    """Service for sending real-time updates via Azure SignalR Service."""

    def __init__(self):
        """Initialize SignalR service with connection string."""
        connection_string = os.environ.get("AzureSignalRConnectionString")
        if not connection_string:
            raise ValueError("AzureSignalRConnectionString environment variable is required")

        # Parse connection string
        self.endpoint, self.access_key = self._parse_connection_string(connection_string)
        self.hub_name = os.environ.get("SIGNALR_HUB_NAME", "research")
        self._client = httpx.AsyncClient()

    def _parse_connection_string(self, connection_string: str) -> tuple[str, str]:
        """Parse Azure SignalR connection string to extract endpoint and key."""
        parts = {}
        for part in connection_string.split(";"):
            if "=" in part:
                key, value = part.split("=", 1)
                parts[key.lower()] = value

        endpoint = parts.get("endpoint", "").rstrip("/")
        access_key = parts.get("accesskey", "")

        if not endpoint or not access_key:
            raise ValueError("Invalid SignalR connection string: missing Endpoint or AccessKey")

        return endpoint, access_key

    def _generate_access_token(self, url: str, user_id: str | None = None, ttl_seconds: int = 3600) -> str:
        """Generate a JWT access token for SignalR authentication."""
        expire_time = int(time.time()) + ttl_seconds

        # Build claims
        claims = {
            "aud": url,
            "exp": expire_time,
        }
        if user_id:
            claims["nameid"] = user_id

        # Create JWT (simplified - using HS256)
        header = b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).decode().rstrip("=")
        payload = b64encode(json.dumps(claims).encode()).decode().rstrip("=")

        signature_input = f"{header}.{payload}"
        signature = hmac.new(
            self.access_key.encode(),
            signature_input.encode(),
            hashlib.sha256,
        ).digest()
        signature_b64 = b64encode(signature).decode().rstrip("=")

        return f"{header}.{payload}.{signature_b64}"

    def get_negotiate_response(self, user_id: str) -> dict:
        """Generate negotiate response for client connection."""
        client_url = f"{self.endpoint}/client/?hub={self.hub_name}"
        access_token = self._generate_access_token(client_url, user_id)

        return {
            "url": client_url,
            "accessToken": access_token,
        }

    async def send_to_user(self, user_id: str, event: StreamEvent) -> bool:
        """Send a message to a specific user."""
        url = f"{self.endpoint}/api/v1/hubs/{self.hub_name}/users/{quote(user_id)}"
        access_token = self._generate_access_token(url)

        payload = {
            "target": "researchUpdate",
            "arguments": [event.model_dump()],
        }

        try:
            response = await self._client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
            )
            response.raise_for_status()
            logger.debug(f"Sent {event.type} to user {user_id}")
            return True
        except httpx.HTTPError as e:
            logger.error(f"Failed to send message to user {user_id}: {e}")
            return False

    async def send_to_group(self, group_name: str, event: StreamEvent) -> bool:
        """Send a message to all users in a group."""
        url = f"{self.endpoint}/api/v1/hubs/{self.hub_name}/groups/{quote(group_name)}"
        access_token = self._generate_access_token(url)

        payload = {
            "target": "researchUpdate",
            "arguments": [event.model_dump()],
        }

        try:
            response = await self._client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
            )
            response.raise_for_status()
            return True
        except httpx.HTTPError as e:
            logger.error(f"Failed to send message to group {group_name}: {e}")
            return False

    async def broadcast(self, event: StreamEvent) -> bool:
        """Broadcast a message to all connected clients."""
        url = f"{self.endpoint}/api/v1/hubs/{self.hub_name}"
        access_token = self._generate_access_token(url)

        payload = {
            "target": "researchUpdate",
            "arguments": [event.model_dump()],
        }

        try:
            response = await self._client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
            )
            response.raise_for_status()
            return True
        except httpx.HTTPError as e:
            logger.error(f"Failed to broadcast message: {e}")
            return False

    async def add_user_to_group(self, user_id: str, group_name: str) -> bool:
        """Add a user to a group (e.g., for job-specific updates)."""
        url = f"{self.endpoint}/api/v1/hubs/{self.hub_name}/groups/{quote(group_name)}/users/{quote(user_id)}"
        access_token = self._generate_access_token(url)

        try:
            response = await self._client.put(
                url,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            response.raise_for_status()
            return True
        except httpx.HTTPError as e:
            logger.error(f"Failed to add user {user_id} to group {group_name}: {e}")
            return False

    async def close(self):
        """Close the HTTP client."""
        await self._client.aclose()
