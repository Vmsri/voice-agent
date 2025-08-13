import asyncio
import json
from typing import Optional

from fastapi import WebSocket
from loguru import logger

from vocode.streaming.models.audio import AudioEncoding
from vocode.streaming.models.telephony import KaleyraConfig
from vocode.streaming.output_device.kaleyra_output_device import KaleyraOutputDevice
from vocode.streaming.telephony.client.kaleyra_client import KaleyraClient
from vocode.streaming.telephony.conversation.abstract_phone_conversation import AbstractPhoneConversation
from vocode.streaming.telephony.constants import (
    KALEYRA_AUDIO_ENCODING,
    KALEYRA_CHUNK_SIZE,
    KALEYRA_SAMPLING_RATE,
)
from vocode.streaming.utils.events_manager import EventsManager


class KaleyraPhoneConversation(AbstractPhoneConversation[KaleyraOutputDevice]):
    def __init__(
        self,
        direction: str,
        from_phone: str,
        to_phone: str,
        kaleyra_config: KaleyraConfig,
        conversation_id: Optional[str] = None,
        transcriber_config: Optional[object] = None,
        agent_config: Optional[object] = None,
        synthesizer_config: Optional[object] = None,
        events_manager: Optional[EventsManager] = None,
        **kwargs,
    ):
        kaleyra_client = KaleyraClient(kaleyra_config)
        output_device = KaleyraOutputDevice(
            kaleyra_client=kaleyra_client,
            conversation_id=conversation_id or f"kaleyra-{from_phone}-{to_phone}",
        )
        
        super().__init__(
            direction=direction,
            from_phone=from_phone,
            to_phone=to_phone,
            output_device=output_device,
            telephony_client=kaleyra_client,
            conversation_id=conversation_id,
            transcriber_config=transcriber_config,
            agent_config=agent_config,
            synthesizer_config=synthesizer_config,
            events_manager=events_manager,
            **kwargs,
        )
        
        self.kaleyra_config = kaleyra_config
        self.call_id: Optional[str] = None
        self.websocket: Optional[WebSocket] = None
        logger.info(f"Kaleyra conversation initialized: {self.conversation_id}")

    def create_ws_app(self):
        """Create WebSocket application for real-time audio streaming"""
        from fastapi import FastAPI, WebSocket
        from fastapi.websockets import WebSocketDisconnect
        
        app = FastAPI()
        
        @app.websocket("/ws/{call_id}")
        async def websocket_endpoint(websocket: WebSocket, call_id: str):
            await websocket.accept()
            self.websocket = websocket
            self.call_id = call_id
            
            try:
                await self.handle_websocket_connection(websocket, call_id)
            except WebSocketDisconnect:
                logger.info(f"WebSocket disconnected for call {call_id}")
            except Exception as e:
                logger.error(f"WebSocket error for call {call_id}: {e}")
            finally:
                self.websocket = None
                await self.cleanup_call()
        
        return app

    async def handle_websocket_connection(self, websocket: WebSocket, call_id: str):
        """Handle real-time audio streaming over WebSocket"""
        logger.info(f"WebSocket connected for call {call_id}")
        
        # Start the conversation
        await self.start()
        
        # Handle incoming audio data
        async def audio_receiver():
            try:
                while True:
                    # Receive audio data from Kaleyra
                    data = await websocket.receive_text()
                    
                    if isinstance(data, str):
                        try:
                            message = json.loads(data)
                            if message.get("type") == "audio":
                                # Decode base64 audio data
                                import base64
                                audio_data = base64.b64decode(message.get("data", ""))
                                if audio_data:
                                    # Send audio to the conversation input
                                    self.receive_audio(audio_data)
                            elif message.get("type") == "event":
                                # Handle call events
                                await self.handle_call_event(message)
                        except json.JSONDecodeError:
                            logger.warning(f"Invalid JSON received: {data}")
                    
            except Exception as e:
                logger.error(f"Error in audio receiver: {e}")
        
        # Start audio receiving task
        audio_task = asyncio.create_task(audio_receiver())
        
        # Keep connection alive
        try:
            await audio_task
        except asyncio.CancelledError:
            logger.info(f"Audio receiver cancelled for call {call_id}")
        except Exception as e:
            logger.error(f"Error in WebSocket handler: {e}")

    async def handle_call_event(self, event: dict):
        """Handle call events from Kaleyra"""
        event_type = event.get("event_type")
        call_id = event.get("call_id")
        
        logger.info(f"Received call event: {event_type} for call {call_id}")
        
        if event_type == "call_answered":
            logger.info(f"Call {call_id} answered")
            # Start the conversation if not already started
            if not self.is_active():
                await self.start()
                
        elif event_type == "call_ended":
            logger.info(f"Call {call_id} ended")
            await self.terminate()
            
        elif event_type == "call_failed":
            logger.warning(f"Call {call_id} failed: {event.get('reason', 'Unknown')}")
            await self.terminate()
            
        elif event_type == "dtmf":
            digits = event.get("digits", "")
            logger.info(f"DTMF received on call {call_id}: {digits}")
            # Handle DTMF input if needed
            
    async def cleanup_call(self):
        """Clean up call resources"""
        if self.call_id and self.telephony_client:
            try:
                await self.telephony_client.end_call(self.call_id)
            except Exception as e:
                logger.error(f"Error ending call during cleanup: {e}")

    async def start_outbound_call(self) -> str:
        """Start an outbound call through Kaleyra"""
        try:
            self.call_id = await self.telephony_client.create_call(
                conversation_id=self.conversation_id,
                to_phone=self.to_phone,
                from_phone=self.from_phone,
                record=True,  # Enable call recording for compliance
            )
            
            logger.info(f"Outbound call started: {self.call_id}")
            return self.call_id
            
        except Exception as e:
            logger.error(f"Failed to start outbound call: {e}")
            raise

    async def send_audio_to_kaleyra(self, audio_data: bytes):
        """Send synthesized audio back to Kaleyra"""
        if self.websocket:
            try:
                # Encode audio as base64 for WebSocket transmission
                import base64
                encoded_audio = base64.b64encode(audio_data).decode('utf-8')
                
                message = {
                    "type": "audio",
                    "data": encoded_audio,
                    "encoding": KALEYRA_AUDIO_ENCODING.value,
                    "sample_rate": KALEYRA_SAMPLING_RATE,
                }
                
                await self.websocket.send_text(json.dumps(message))
                
            except Exception as e:
                logger.error(f"Error sending audio to Kaleyra: {e}")

    def get_audio_config(self):
        """Get audio configuration for Kaleyra"""
        return {
            "sampling_rate": KALEYRA_SAMPLING_RATE,
            "audio_encoding": KALEYRA_AUDIO_ENCODING,
            "chunk_size": KALEYRA_CHUNK_SIZE,
        }

    async def terminate(self):
        """Terminate the conversation and call"""
        try:
            # End the call if active
            if self.call_id and self.telephony_client:
                await self.telephony_client.end_call(self.call_id)
            
            # Close WebSocket connection
            if self.websocket:
                await self.websocket.close()
            
            # Call parent terminate
            await super().terminate()
            
            logger.info(f"Kaleyra conversation terminated: {self.conversation_id}")
            
        except Exception as e:
            logger.error(f"Error terminating conversation: {e}")
