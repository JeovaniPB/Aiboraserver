import asyncio
import websockets
import logging
import os
import wave
import requests
import io
from pydub import AudioSegment
from dataclasses import dataclass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

@dataclass
class ServerConfig:
    HOST: str = "0.0.0.0"
    PORT: int = 8888
    SAMPLE_RATE: int = 16000
    API_URL: str = "https://jeovanipb-aibora-voice-ai.hf.space/process_audio"
    CHUNK_SIZE: int = 1024  # EXACTO al ESP32

config = ServerConfig()

# Si Render define PORT, lo usamos
config.PORT = int(os.environ.get("PORT", config.PORT))
config.HOST = "0.0.0.0"

# Render tiene filesystem efímero: usamos /tmp para persistencia temporal
OUTPUT_DIR = os.path.join("/tmp", "grabaciones")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# --------------------------------------------------------------
# RAW → WAV
# --------------------------------------------------------------
def raw_to_wav(raw_path, wav_path):
    try:
        with open(raw_path, "rb") as rf:
            data = rf.read()

        if len(data) == 0:
            return False

        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(config.SAMPLE_RATE)
            wf.writeframes(data)

        return True
    except Exception as e:
        logging.error(f"raw_to_wav ERROR: {e}")
        return False

# --------------------------------------------------------------
# PROCESAR AUDIO CON IA
# --------------------------------------------------------------
async def process_with_ai(wav_path, out_raw):
    logging.info("🧠 Enviando a IA...")

    try:
        def req():
            with open(wav_path, "rb") as f:
                return requests.post(
                    config.API_URL,
                    files={"file": ("audio.wav", f, "audio/wav")},
                    timeout=120
                )

        resp = await asyncio.to_thread(req)

        if resp.status_code != 200:
            logging.error(f"IA falló, status: {resp.status_code}")
            return False

        audio = AudioSegment.from_file(io.BytesIO(resp.content))
        audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)
        # Evita subir ganancia demasiado alta en producción
        audio = audio.normalize() + 10

        with open(out_raw, "wb") as f:
            f.write(audio.raw_data)

        return True
    except Exception as e:
        logging.error(f"IA ERROR: {e}")
        return False

# --------------------------------------------------------------
# WEBSOCKET HANDLER PRINCIPAL
# --------------------------------------------------------------
async def handler(ws):
    logging.info("🔗 ESP32 conectado")

    recording = False
    raw_path = os.path.join(OUTPUT_DIR, "last_in.raw")

    f = None

    try:
        async for msg in ws:

            # ----------------------
            # START (comienza grabación)
            # ----------------------
            if isinstance(msg, str):

                if msg == "START":
                    logging.info("🎙 Iniciando grabación...")
                    f = open(raw_path, "wb")
                    recording = True
                    continue

                if msg == "STOP":
                    logging.info("🛑 Fin de grabación")
                    recording = False
                    if f:
                        f.close()
                        f = None

                    wav_in = raw_path.replace(".raw", ".wav")
                    out_raw = raw_path.replace("_in.raw", "_out.raw")
                    out_raw = os.path.join(OUTPUT_DIR, "last_out.raw")

                    if raw_to_wav(raw_path, wav_in):
                        if await process_with_ai(wav_in, out_raw):
                            # Avisar inicio audio
                            await ws.send("AUDIO_START:16000:0")

                            # Enviar binario puro
                            with open(out_raw, "rb") as audiof:
                                while True:
                                    chunk = audiof.read(config.CHUNK_SIZE)
                                    if not chunk:
                                        break
                                    await ws.send(chunk)

                            # Fin
                            await ws.send("AUDIO_END")
                    continue

            # ----------------------
            # Audio binario del ESP32
            # ----------------------
            if isinstance(msg, bytes) and recording:
                f.write(msg)

    except Exception as e:
        logging.error(f"Error WS: {e}")

    finally:
        if f:
            f.close()
        logging.info("❌ ESP32 desconectado")

# --------------------------------------------------------------
# MAIN
# --------------------------------------------------------------
async def main():
    logging.info(f"🚀 SERVER RUNNING on {config.HOST}:{config.PORT}")
    async with websockets.serve(handler, config.HOST, config.PORT, max_size=2**24):
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())
