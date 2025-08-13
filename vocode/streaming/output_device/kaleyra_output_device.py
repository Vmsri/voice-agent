import asyncio
from typing import Optional

from loguru import logger

from vocode.streaming.models.audio import AudioEncoding
from vocode.streaming.output_device.abstract_output_device import AbstractOutputDevice
from vocode.streaming.telephony.client.kaleyra_client import KaleyraClient
from vocode.streaming.telephony.constants import (
    KALEYRA_AUDIO_ENCODING,
    KALEYRA_CHUNK_SIZE,
    KALEYRA_SAMPLING_RATE,
)


class KaleyraOutputDevice(AbstractOutputDevice):
    def __init__(
        self,
        kaleyra_client: KaleyraClient,
        conversation_id: str,
        audio_encoding: AudioEncoding = KALEYRA_AUDIO_ENCODING,
        sampling_rate: int = KALEYRA_SAMPLING_RATE,
        chunk_size: int = KALEYRA_CHUNK_SIZE,
    ):
        super().__init__(
            sampling_rate=sampling_rate,
            audio_encoding=audio_encoding,
            chunk_size=chunk_size,
        )
        
        self.kaleyra_client = kaleyra_client
        self.conversation_id = conversation_id
        self.call_id: Optional[str] = None
        self.websocket = None
        self.audio_queue = asyncio.Queue()
        self.is_playing = False
        
        logger.info(f"Kaleyra output device initialized for conversation {conversation_id}")

    def set_call_id(self, call_id: str):
        """Set the call ID for this output device"""
        self.call_id = call_id
        logger.info(f"Call ID set for output device: {call_id}")

    def set_websocket(self, websocket):
        """Set the WebSocket connection for streaming audio"""
        self.websocket = websocket
        logger.info("WebSocket connection set for output device")

    async def play(self, chunk: bytes) -> None:
        """Queue audio chunk for playback through Kaleyra"""
        await self.audio_queue.put(chunk)

    async def start_playback_worker(self):
        """Start the audio playback worker"""
        self.is_playing = True
        
        async def playback_worker():
            """Worker that sends audio chunks to Kaleyra"""
            while self.is_playing:
                try:
                    # Get audio chunk from queue with timeout
                    chunk = await asyncio.wait_for(self.audio_queue.get(), timeout=1.0)
                    
                    if chunk and self.websocket:
                        await self.send_audio_to_kaleyra(chunk)
                    
                except asyncio.TimeoutError:
                    # Continue if no audio in queue
                    continue
                except Exception as e:
                    logger.error(f"Error in playback worker: {e}")
                    await asyncio.sleep(0.1)
        
        # Start the worker task
        self.playback_task = asyncio.create_task(playback_worker())
        logger.info("Audio playback worker started")

    async def send_audio_to_kaleyra(self, audio_data: bytes):
        """Send audio data to Kaleyra through WebSocket"""
        if not self.websocket:
            logger.warning("No WebSocket connection available for audio output")
            return
        
        try:
            import base64
            import json
            
            # Encode audio as base64
            encoded_audio = base64.b64encode(audio_data).decode('utf-8')
            
            # Create audio message
            message = {
                "type": "audio_output",
                "call_id": self.call_id,
                "conversation_id": self.conversation_id,
                "data": encoded_audio,
                "encoding": self.audio_encoding.value,
                "sample_rate": self.sampling_rate,
                "chunk_size": len(audio_data),
            }
            
            # Send through WebSocket
            await self.websocket.send_text(json.dumps(message))
            
        except Exception as e:
            logger.error(f"Error sending audio to Kaleyra: {e}")

    async def stop(self):
        """Stop audio playback"""
        self.is_playing = False
        
        # Cancel playback task if it exists
        if hasattr(self, 'playback_task') and not self.playback_task.done():
            self.playback_task.cancel()
            try:
                await self.playback_task
            except asyncio.CancelledError:
                pass
        
        logger.info("Kaleyra output device stopped")

    def get_telephony_config(self):
        """Get telephony configuration"""
        return self.kaleyra_client.get_telephony_config()

    async def flush(self):
        """Flush any remaining audio in the queue"""
        while not self.audio_queue.empty():
            try:
                chunk = self.audio_queue.get_nowait()
                if chunk and self.websocket:
                    await self.send_audio_to_kaleyra(chunk)
            except asyncio.QueueEmpty:
                break
            except Exception as e:
                logger.error(f"Error flushing audio queue: {e}")
                break

    def is_active(self) -> bool:
        """Check if the output device is active"""
        return self.is_playing and self.websocket is not None

    def interrupt(self):
        """Interrupt current audio playback"""
        # Clear the audio queue
        while not self.audio_queue.empty():
            try:
                self.audio_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        
        logger.info("Audio playback interrupted")
