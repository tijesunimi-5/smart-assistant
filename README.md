# Home Helper — Local Orphanage AI Assistant

An offline, private assistant built for your children's home to:
1. **Log donations & visits by voice note** (WhatsApp `.ogg`/`.opus`/`.m4a`/`.mp3`/`.wav` or microphone) into a real **SQLite** database.
2. **Generate clean reports** (Excel `.xlsx`, CSV, and AI narrative summaries) and track which donors still need thank-you letters.
3. **Draft Appreciation Letters, Request Letters, and Newsletters** from just a few spoken or typed words from the founder — matching his voice and exporting to Word (`.docx`) with letterhead.

## Quick Start

1. Double-click **`start.bat`** (keep the black terminal window open while using the app).
2. Your browser will open **`http://localhost:8000`**.
3. To use it from a **phone on the same Wi-Fi**, open the `Phone Wi-Fi` address shown in the top-right bar of the app (e.g. `http://192.168.x.x:8000`).

## Setting Up Ollama (for AI Extraction & Letter Writing)

After installing Ollama on Windows, open **Command Prompt** and pull the lightweight model recommended for 8 GB RAM laptops:

```cmd
ollama pull qwen2.5:3b
```

Once downloaded (~1.9 GB), click **Re-check Ollama Connection** in the app — the status pill at the top-right will turn green (**Ollama Ready**).

## Tips for Best Results
- **Teach the AI your uncle's voice:** Go to **4. Home Profile & Style**, fill in your home's details, and paste 2–5 past letters he likes.
- **Voice notes:** First time you transcribe a voice note, Whisper downloads its small offline speech model (~145 MB) once; after that, transcription works 100% offline.
- **Backups:** All your records and letters live in a single file: `data/orphanage.db`. Copy that file to a flash drive or Google Drive occasionally as a backup!
