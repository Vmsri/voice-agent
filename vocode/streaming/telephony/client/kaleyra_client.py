import hashlib
import hmac
import json
from typing import Optional

import aiohttp
from loguru import logger
from pydantic import BaseModel

from vocode.streaming.models.telephony import KaleyraConfig
from vocode.streaming.telephony.client.abstract_telephony_client import AbstractTelephonyClient


class KaleyraCall(BaseModel):
    call_id: str
    to_phone: str
    from_phone: str
    status: str
    created_at: str


class KaleyraClient(AbstractTelephonyClient):
    def __init__(self, kaleyra_config: KaleyraConfig):
        super().__init__()
        self.kaleyra_config = kaleyra_config
        self.api_key = kaleyra_config.api_key
        self.api_secret = kaleyra_config.api_secret
        self.base_url = kaleyra_config.base_url or "https://api.kaleyra.io/v2"
        self.webhook_secret = kaleyra_config.webhook_secret
        
        if not self.api_key:
            raise ValueError("Kaleyra API key is required")
        if not self.api_secret:
            raise ValueError("Kaleyra API secret is required")
            
        logger.info("Kaleyra client initialized")

    def _generate_signature(self, body: str, timestamp: str) -> str:
        """Generate HMAC signature for webhook validation"""
        if not self.webhook_secret:
            return ""
        
        message = f"{timestamp}.{body}"
        signature = hmac.new(
            self.webhook_secret.encode(),
            message.encode(),
            hashlib.sha256
        ).hexdigest()
        
        return f"v1={signature}"

    def validate_webhook_signature(self, body: str, signature: str, timestamp: str) -> bool:
        """Validate webhook signature from Kaleyra"""
        if not self.webhook_secret:
            logger.warning("Webhook secret not configured, skipping signature validation")
            return True
        
        expected_signature = self._generate_signature(body, timestamp)
        return hmac.compare_digest(expected_signature, signature)

    async def create_call(
        self,
        conversation_id: str,
        to_phone: str,
        from_phone: str,
        record: bool = False,
        digits: Optional[str] = None,
    ) -> str:
        """Create an outbound call through Kaleyra"""
        try:
            headers = {
                "Content-Type": "application/json",
                "api-key": self.api_key,
                "Authorization": f"Bearer {self.api_secret}"
            }
            
            # Prepare call data
            call_data = {
                "to": to_phone,
                "from": from_phone,
                "webhook_url": f"{self.kaleyra_config.webhook_url}/webhooks/kaleyra",
                "conversation_id": conversation_id,
                "record": record,
            }
            
            if digits:
                call_data["digits"] = digits
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/calls",
                    headers=headers,
                    json=call_data,
                ) as response:
                    if response.status == 201:
                        response_data = await response.json()
                        call_id = response_data.get("call_id") or response_data.get("id")
                        logger.info(f"Kaleyra call created: {call_id}")
                        return call_id
                    else:
                        error_text = await response.text()
                        logger.error(f"Failed to create Kaleyra call: {response.status} - {error_text}")
                        raise Exception(f"Failed to create call: {error_text}")
        
        except Exception as e:
            logger.error(f"Error creating Kaleyra call: {e}")
            raise

    async def end_call(self, call_id: str) -> bool:
        """End an active call"""
        try:
            headers = {
                "api-key": self.api_key,
                "Authorization": f"Bearer {self.api_secret}"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.delete(
                    f"{self.base_url}/calls/{call_id}",
                    headers=headers,
                ) as response:
                    if response.status in [200, 204]:
                        logger.info(f"Kaleyra call ended: {call_id}")
                        return True
                    else:
                        error_text = await response.text()
                        logger.error(f"Failed to end Kaleyra call: {response.status} - {error_text}")
                        return False
        
        except Exception as e:
            logger.error(f"Error ending Kaleyra call: {e}")
            return False

    async def get_call_status(self, call_id: str) -> Optional[KaleyraCall]:
        """Get call status and details"""
        try:
            headers = {
                "api-key": self.api_key,
                "Authorization": f"Bearer {self.api_secret}"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.base_url}/calls/{call_id}",
                    headers=headers,
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        return KaleyraCall(
                            call_id=data.get("call_id", call_id),
                            to_phone=data.get("to", ""),
                            from_phone=data.get("from", ""),
                            status=data.get("status", "unknown"),
                            created_at=data.get("created_at", ""),
                        )
                    else:
                        logger.error(f"Failed to get call status: {response.status}")
                        return None
        
        except Exception as e:
            logger.error(f"Error getting call status: {e}")
            return None

    async def send_digits(self, call_id: str, digits: str) -> bool:
        """Send DTMF digits to an active call"""
        try:
            headers = {
                "Content-Type": "application/json",
                "api-key": self.api_key,
                "Authorization": f"Bearer {self.api_secret}"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/calls/{call_id}/digits",
                    headers=headers,
                    json={"digits": digits},
                ) as response:
                    if response.status == 200:
                        logger.info(f"Digits sent to call {call_id}: {digits}")
                        return True
                    else:
                        error_text = await response.text()
                        logger.error(f"Failed to send digits: {response.status} - {error_text}")
                        return False
        
        except Exception as e:
            logger.error(f"Error sending digits: {e}")
            return False

    async def transfer_call(self, call_id: str, to_phone: str) -> bool:
        """Transfer call to another number"""
        try:
            headers = {
                "Content-Type": "application/json",
                "api-key": self.api_key,
                "Authorization": f"Bearer {self.api_secret}"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/calls/{call_id}/transfer",
                    headers=headers,
                    json={"to": to_phone},
                ) as response:
                    if response.status == 200:
                        logger.info(f"Call {call_id} transferred to {to_phone}")
                        return True
                    else:
                        error_text = await response.text()
                        logger.error(f"Failed to transfer call: {response.status} - {error_text}")
                        return False
        
        except Exception as e:
            logger.error(f"Error transferring call: {e}")
            return False

    def get_telephony_config(self):
        return self.kaleyra_config
