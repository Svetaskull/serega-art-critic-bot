import asyncio
import os
import subprocess
import tempfile

import imageio_ffmpeg


MAX_VOICE_DURATION = 600
MAX_VOICE_SIZE = 20 * 1024 * 1024
MAX_WAV_SIZE = 24 * 1024 * 1024


def convert_voice_to_wav(source_path, wav_path):
    try:
        result = subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-nostdin",
                "-y",
                "-i", source_path,
                "-vn",
                "-map", "0:a:0",
                "-ac", "1",
                "-ar", "16000",
                "-c:a", "pcm_s16le",
                "-t", str(MAX_VOICE_DURATION),
                wav_path,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
        )

        if result.returncode != 0:
            return False

        return (
            os.path.isfile(wav_path)
            and 44 < os.path.getsize(wav_path) <= MAX_WAV_SIZE
        )

    except Exception:
        return False


def transcribe_private_voice(client, wav_path):
    try:
        with open(wav_path, "rb") as audio_file:
            result = client.audio.transcriptions.create(
                model="gpt-transcribe",
                file=audio_file,
                prompt=(
                    "Transcribe only clearly audible human speech. "
                    "Preserve the original language, slang, profanity "
                    "and grammatical errors. Do not invent words. "
                    "Do not interpret or describe non-speech sounds."
                ),
            )

        transcript = (result.text or "").strip()

        if not transcript:
            return "no_speech", ""

        return "success", transcript

    except Exception:
        return "error", ""


async def process_private_voice(bot, client, voice):
    if voice.duration > MAX_VOICE_DURATION:
        return "too_long", ""

    if voice.file_size and voice.file_size > MAX_VOICE_SIZE:
        return "too_large", ""

    try:
        with tempfile.TemporaryDirectory(
            prefix="mark_voice_"
        ) as temp_dir:

            source_path = os.path.join(temp_dir, "voice.ogg")
            wav_path = os.path.join(temp_dir, "voice.wav")

            telegram_file = await bot.get_file(voice.file_id)

            if not telegram_file.file_path:
                return "download_error", ""

            await bot.download_file(
                telegram_file.file_path,
                destination=source_path,
                timeout=60,
            )

            if os.path.getsize(source_path) > MAX_VOICE_SIZE:
                return "too_large", ""

            converted = await asyncio.to_thread(
                convert_voice_to_wav,
                source_path,
                wav_path,
            )

            if not converted:
                return "conversion_error", ""

            return await asyncio.to_thread(
                transcribe_private_voice,
                client,
                wav_path,
            )

    except Exception:
        return "error", ""
