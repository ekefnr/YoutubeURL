# YouTube a MP4 (local)

Pequeña web local: pegas la URL de un vídeo de YouTube y la app lo descarga y lo entrega como archivo `.mp4`.

## Requisitos

- Python 3.9 o superior
- **ffmpeg** en el PATH (necesario para unir vídeo y audio y generar el MP4)
  - Windows: `winget install Gyan.FFmpeg`
  - macOS: `brew install ffmpeg`
  - Linux (Debian/Ubuntu): `sudo apt install ffmpeg`

## Instalación y uso

```bash
cd yt2mp4
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Abre <http://127.0.0.1:5000>, pega la URL y pulsa **Convertir**. Cuando termine, aparece el botón **Descargar MP4**.

Los archivos temporales se guardan en `downloads/` y se borran automáticamente tras una hora.

## Notas

- La app escucha solo en `127.0.0.1`, así que no es accesible desde otros equipos de la red.
- Si un vídeo falla de repente, actualiza yt-dlp: YouTube cambia con frecuencia y yt-dlp lo tiene que seguir.
  `pip install -U yt-dlp`
- Descarga solo vídeos que tengas derecho a descargar (tuyos, con licencia Creative Commons o con permiso del autor). Descargar contenido de YouTube sin permiso puede infringir sus Condiciones de servicio y los derechos de autor.
