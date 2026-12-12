import asyncio
import os
import re
import tempfile
from pathlib import Path

from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters
import yt_dlp

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
COOKIES_FILE = os.getenv("IG_COOKIES_FILE", "").strip()
MAX_FILE_BYTES = 50 * 1024 * 1024

INSTAGRAM_URL_RE = re.compile(
    r"https?://(?:www\.)?instagram\.com/(?:reel|reels|p|tv|stories)/[^\s?#]+",
    re.IGNORECASE,
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    await update.message.reply_text(
        "Hola. Envíame el enlace de un video o Reel público de Instagram y te lo envío aquí."
    )


def _download_sync(url: str, output_dir: str) -> Path:
    ydl_opts = {
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": os.path.join(output_dir, "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    if COOKIES_FILE and os.path.exists(COOKIES_FILE):
        ydl_opts["cookiefile"] = COOKIES_FILE

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        prepared = Path(ydl.prepare_filename(info))
        if prepared.exists():
            return prepared

        mp4_path = prepared.with_suffix(".mp4")
        if mp4_path.exists():
            return mp4_path

        files = [p for p in Path(output_dir).glob("*") if p.is_file()]
        if not files:
            raise FileNotFoundError("No se generó ningún archivo descargable.")
        return files[0]


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    match = INSTAGRAM_URL_RE.search(update.message.text)
    if not match:
        await update.message.reply_text(
            "Envía un enlace válido de Instagram (por ejemplo, un Reel o publicación de video)."
        )
        return

    ig_url = match.group(0)
    status_msg = await update.message.reply_text("Procesando enlace, espera un momento...")

    with tempfile.TemporaryDirectory() as tmp_dir:
        try:
            video_path = await asyncio.to_thread(_download_sync, ig_url, tmp_dir)

            file_size = video_path.stat().st_size
            if file_size > MAX_FILE_BYTES:
                await status_msg.edit_text(
                    "El video pesa más de 50 MB y supera el límite estándar de envío de un bot de Telegram."
                )
                return

            with open(video_path, "rb") as video_file:
                await update.message.reply_video(
                    video=video_file,
                    supports_streaming=True,
                    caption="Aquí tienes el video.",
                )

            await status_msg.delete()
        except Exception as exc:
            await status_msg.edit_text(
                f"No pude descargar el video. Puede ser privado, pedir inicio de sesión o haber cambiado Instagram.\nDetalle: {exc}"
            )


def main() -> None:
    if not TELEGRAM_TOKEN:
        raise RuntimeError("Falta configurar la variable de entorno TELEGRAM_BOT_TOKEN.")

    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("Bot en ejecución...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
