import asyncio
from dataclasses import dataclass
from amazon_transcribe.client import TranscribeStreamingClient
from amazon_transcribe.handlers import TranscriptResultStreamHandler
from amazon_transcribe.model import TranscriptEvent
from backend.src.shared.utils import logger, AppConfig

@dataclass
class TranscriptionResult:
    text: str
    avg_confidence: float

class AudioValidator:
    """
    Security Gate: Checks Magic Numbers.
    """
    MAGIC_NUMBERS = {
        "mp3": [b'\xFF\xFB', b'\xFF\xF3', b'\xFF\xF2', b'\x49\x44\x33'],
        "wav": [b'\x52\x49\x46\x46'],
        "ogg": [b'\x4F\x67\x67\x53'] # Opus
    }

    @staticmethod
    def validate(audio_bytes: bytes, format: str) -> bool:
        if not audio_bytes or len(audio_bytes) < 4:
            return False
        
        check_key = 'ogg' if 'ogg' in format else format
        allowed = AudioValidator.MAGIC_NUMBERS.get(check_key, [])
        prefix = audio_bytes[:4]
        
        for sig in allowed:
            if prefix.startswith(sig):
                return True
        
        logger.warning(f"Invalid Magic Number: {prefix.hex()} for {format}")
        return False

class InMemoryEventHandler(TranscriptResultStreamHandler):
    def __init__(self, transcript_result_stream):
        super().__init__(transcript_result_stream)
        self.final_transcript = []
        self.confidences = []

    async def handle_transcript_event(self, transcript_event: TranscriptEvent):
        results = transcript_event.transcript.results
        for result in results:
            if not result.is_partial:
                for alt in result.alternatives:
                    self.final_transcript.append(alt.transcript)
                    if alt.items:
                        for item in alt.items:
                            if item.confidence:
                                self.confidences.append(item.confidence)

class StreamingTranscriber:
    def __init__(self, vocabulary_name: str = None):
        self.client = TranscribeStreamingClient(region=AppConfig.REGION)
        self.vocab_name = vocabulary_name

    async def _stream_generator(self, audio_bytes: bytes, chunk_size=1024 * 4):
        offset = 0
        while offset < len(audio_bytes):
            yield audio_bytes[offset:offset + chunk_size]
            offset += chunk_size

    async def _write_chunks(self, stream, audio_bytes):
        async for chunk in self._stream_generator(audio_bytes):
            await stream.input_stream.send_audio_event(audio_chunk=chunk)
        await stream.input_stream.end_stream()

    async def transcribe(self, audio_bytes: bytes, format: str = 'ogg-opus') -> TranscriptionResult:
        # Map format to AWS Encoding
        encoding_map = {'mp3': 'mp3', 'wav': 'pcm', 'ogg-opus': 'ogg-opus'}
        media_encoding = encoding_map.get(format)
        
        if not media_encoding:
            raise ValueError(f"Unsupported format: {format}")

        if not AudioValidator.validate(audio_bytes, format):
            raise ValueError("Invalid Audio File Signature")

        stream = await self.client.start_stream_transcription(
            language_code="en-US",
            media_sample_rate_hz=48000 if 'opus' in format else 44100,
            media_encoding=media_encoding,
            vocabulary_name=self.vocab_name
        )

        handler = InMemoryEventHandler(stream.output_stream)
        
        await asyncio.gather(
            self._write_chunks(stream, audio_bytes),
            handler.handle_events()
        )
        
        full_text = " ".join(handler.final_transcript)
        avg_conf = sum(handler.confidences)/len(handler.confidences) if handler.confidences else 0.0
        
        return TranscriptionResult(text=full_text, avg_confidence=avg_conf)