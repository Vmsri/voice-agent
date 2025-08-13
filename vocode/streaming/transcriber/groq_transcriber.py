import asyncio
import io
import json
from typing import AsyncGenerator, Optional

import websockets
from groq import AsyncGroq
from loguru import logger
from pydub import AudioSegment

from vocode.streaming.models.audio import AudioEncoding
from vocode.streaming.models.transcriber import TranscriberConfig
from vocode.streaming.transcriber.base_transcriber import BaseTranscriber, Transcription
from vocode.streaming.utils.worker import InterruptibleWorker


class GroqTranscriberConfig(TranscriberConfig, type="transcriber_groq"):  # type: ignore
    model: str = "whisper-large-v3-turbo"
    api_key: Optional[str] = None
    language: str = "en"
    response_format: str = "verbose_json"
    temperature: float = 0.0


class GroqTranscriber(BaseTranscriber[GroqTranscriberConfig]):
    def __init__(
        self,
        transcriber_config: GroqTranscriberConfig,
        api_key: Optional[str] = None,
    ):
        super().__init__(transcriber_config)
        
        # Initialize Groq client
        self.api_key = api_key or transcriber_config.api_key
        if not self.api_key:
            raise ValueError("Groq API key must be provided")
            
        self.groq_client = AsyncGroq(api_key=self.api_key)
        
        # Audio processing settings
        self.audio_buffer = bytearray()
        self.buffer_size_seconds = 3  # Process audio in 3-second chunks
        self.min_audio_length = 1  # Minimum 1 second of audio before transcription
        
        logger.info("Groq transcriber initialized with Whisper Large v3 Turbo")

    def _convert_audio_to_wav(self, audio_chunk: bytes) -> bytes:
        """Convert audio chunk to WAV format for Groq API"""
        try:
            # Create AudioSegment from raw audio data
            audio_segment = AudioSegment(
                data=audio_chunk,
                sample_width=2 if self.transcriber_config.audio_encoding == AudioEncoding.LINEAR16 else 1,
                frame_rate=self.transcriber_config.sampling_rate,
                channels=1,
            )
            
            # Convert to WAV format
            wav_buffer = io.BytesIO()
            audio_segment.export(wav_buffer, format="wav")
            wav_buffer.seek(0)
            
            return wav_buffer.read()
        except Exception as e:
            logger.error(f"Error converting audio to WAV: {e}")
            return b""

    async def _transcribe_audio_chunk(self, audio_data: bytes) -> Optional[str]:
        """Transcribe a single audio chunk using Groq API"""
        try:
            # Convert audio to WAV format
            wav_data = self._convert_audio_to_wav(audio_data)
            if not wav_data:
                return None
            
            # Create a file-like object for the API
            audio_file = io.BytesIO(wav_data)
            audio_file.name = "audio.wav"
            
            # Call Groq transcription API
            transcription = await self.groq_client.audio.transcriptions.create(
                file=("audio.wav", audio_file.read()),
                model=self.transcriber_config.model,
                response_format=self.transcriber_config.response_format,
                language=self.transcriber_config.language,
                temperature=self.transcriber_config.temperature,
            )
            
            # Extract text from response
            if hasattr(transcription, 'text') and transcription.text.strip():
                return transcription.text.strip()
            elif isinstance(transcription, dict) and transcription.get('text', '').strip():
                return transcription['text'].strip()
            
            return None
            
        except Exception as e:
            logger.error(f"Error transcribing with Groq: {e}")
            return None

    def _should_process_buffer(self) -> bool:
        """Check if we have enough audio data to process"""
        buffer_duration = len(self.audio_buffer) / (
            self.transcriber_config.sampling_rate * 
            (2 if self.transcriber_config.audio_encoding == AudioEncoding.LINEAR16 else 1)
        )
        return buffer_duration >= self.min_audio_length

    def _get_audio_chunk_for_processing(self) -> bytes:
        """Get audio chunk from buffer for processing"""
        bytes_per_second = (
            self.transcriber_config.sampling_rate * 
            (2 if self.transcriber_config.audio_encoding == AudioEncoding.LINEAR16 else 1)
        )
        chunk_size = int(bytes_per_second * self.buffer_size_seconds)
        
        # Extract chunk from buffer
        if len(self.audio_buffer) >= chunk_size:
            audio_chunk = bytes(self.audio_buffer[:chunk_size])
            self.audio_buffer = self.audio_buffer[chunk_size:]
            return audio_chunk
        else:
            # Return all remaining audio if buffer is smaller
            audio_chunk = bytes(self.audio_buffer)
            self.audio_buffer.clear()
            return audio_chunk

    async def sender_impl(self, ws):
        """Send audio data to transcription processor"""
        # This implementation handles real-time audio streaming
        # The actual audio will come from the parent class's audio queue
        pass  # Audio is processed in _run_loop

    async def receiver_impl(self, ws) -> AsyncGenerator[Transcription, None]:
        """Process transcription results"""
        # This method is called by the parent class
        # We'll handle transcriptions in the _run_loop method
        while True:
            await asyncio.sleep(0.1)  # Prevent busy waiting
            yield  # This will be overridden by _run_loop

    def _run_loop(self):
        """Main transcription processing loop"""
        async def process_audio():
            while True:
                try:
                    # Get audio chunk from the queue (provided by parent class)
                    chunk = await self.input_queue.get()
                    
                    # Add to buffer
                    self.audio_buffer.extend(chunk)
                    
                    # Process if we have enough audio
                    if self._should_process_buffer():
                        audio_chunk = self._get_audio_chunk_for_processing()
                        
                        # Transcribe the audio chunk
                        transcription_text = await self._transcribe_audio_chunk(audio_chunk)
                        
                        if transcription_text:
                            # Create transcription object
                            transcription = Transcription(
                                message=transcription_text,
                                confidence=0.9,  # Groq doesn't provide confidence scores
                                is_final=True,
                            )
                            
                            # Send transcription to output queue
                            await self.output_queue.put(transcription)
                            logger.debug(f"Groq transcription: {transcription_text}")
                
                except Exception as e:
                    logger.error(f"Error in Groq transcription loop: {e}")
                    await asyncio.sleep(0.1)
        
        return process_audio()

    async def _run_loop_deprecated(self):
        """Legacy method for compatibility"""
        return self._run_loop()
