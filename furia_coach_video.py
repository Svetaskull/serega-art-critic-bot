import asyncio
import base64
import math
import tempfile
from pathlib import Path

import cv2

MAX_BYTES = 20 * 1024 * 1024
MAX_SECONDS = 30
MAX_FRAMES = 16


class CoachVideoError(ValueError):
    pass


def extract_frames(path):
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise CoachVideoError("Не удалось открыть видео.")
        fps = capture.get(cv2.CAP_PROP_FPS)
        count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if not math.isfinite(fps) or not math.isfinite(count) or fps <= 0 or count < 2:
            raise CoachVideoError("Не удалось определить длительность видео.")
        if count / fps > MAX_SECONDS:
            raise CoachVideoError("Пришли видео не длиннее 30 секунд.")
        count = int(count)
        n = min(MAX_FRAMES, count)
        frames = []
        for i in range(n):
            index = round(i * (count - 1) / (n - 1))
            capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = capture.read()
            if not ok:
                continue
            h, w = frame.shape[:2]
            scale = min(1, 960 / max(h, w))
            if scale < 1:
                frame = cv2.resize(frame, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                frames.append((index / fps, "data:image/jpeg;base64," + base64.b64encode(encoded.tobytes()).decode("ascii")))
        if len(frames) < 2:
            raise CoachVideoError("Недостаточно читаемых кадров для анализа.")
        return frames
    finally:
        capture.release()


async def video_content(bot, video, caption=""):
    if video.file_size and video.file_size > MAX_BYTES:
        raise CoachVideoError("Видео больше 20 МБ. Сожми или обрежь его.")
    if video.duration and video.duration > MAX_SECONDS:
        raise CoachVideoError("Пришли видео не длиннее 30 секунд.")
    with tempfile.TemporaryDirectory(prefix="furia_coach_") as folder:
        path = Path(folder) / "exercise.mp4"
        remote = await bot.get_file(video.file_id)
        if not remote.file_path:
            raise CoachVideoError("Telegram не предоставил файл.")
        await bot.download_file(remote.file_path, destination=path)
        if path.stat().st_size > MAX_BYTES:
            raise CoachVideoError("Видео больше 20 МБ.")
        frames = await asyncio.to_thread(extract_frames, path)
    content = [{"type": "input_text", "text": "Проанализируй технику по последовательности кадров. Временные отметки приблизительные. Комментарий пользователя: " + (caption or "Без комментария")[:2000]}]
    for seconds, url in frames:
        content.extend([
            {"type": "input_text", "text": f"Кадр около {seconds:.2f} с"},
            {"type": "input_image", "image_url": url},
        ])
    return content
