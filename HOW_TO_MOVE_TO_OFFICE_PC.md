# Moving Home Helper to Your Uncle's Office PC (Zero Re-Download + Zero-Touch!)

Follow this checklist to move everything onto the office computer using a **USB flash drive** so you **do NOT waste data re-downloading `qwen2.5:3b` (1.9 GB) or Whisper** — and so your uncle **never has to touch the computer**!

---

## Step 1: Copy These 3 Folders onto a USB Flash Drive (From Your PC)

1. **The App + Database + Letterhead + Style Samples:**
   - `C:\Users\Admin\.gemini\antigravity\scratch\orphanage-assistant`
   - *(Tip: You can skip the `.venv` folder if the USB is small, or keep it if Python 3.13 is installed in the same path; easiest is to install Python 3.13 on the office PC and copy the whole folder or run `pip install -r requirements.txt`.)*
2. **Your Already-Downloaded `qwen2.5:3b` AI Model (saves 1.9 GB!):**
   - `C:\Users\Admin\.ollama`
3. **Your Already-Downloaded Whisper Voice Model (saves ~145 MB!):**
   - `C:\Users\Admin\.cache\huggingface` *(if it exists after your first voice note)*

---

## Step 2: Set Up the Office Computer (One-Time Setup)

1. Copy `orphanage-assistant` to `C:\HomeHelper\` (or Documents).
2. Install **Ollama for Windows** on the office PC, then paste your `.ollama` folder into `C:\Users\<OfficeUser>\.ollama`.
   - Verify with `ollama list` — you will immediately see `qwen2.5:3b` with **0 MB downloaded!**
3. Paste `huggingface` into `C:\Users\<OfficeUser>\.cache\huggingface`.
4. Install **Python 3.13** (check *"Add Python to PATH"*), then run `start.bat` once to confirm `http://localhost:8000` works!
5. **Make it Zero-Touch (Auto-Start on Boot):**
   - Right-click **`allow_phone_wifi.bat`** -> **Run as administrator** (allows phones on Wi-Fi).
   - Double-click **`enable_autostart.bat`** (starts Home Helper silently whenever the office PC turns on — no black windows, your uncle never touches the PC!).
   - In Windows Power Settings, set **Sleep = Never** when plugged in so the PC stays awake for his phone.

---

## Step 3: Connect Your Uncle's Phone Privately from ANYWHERE (Best Option: Tailscale)

**Why Tailscale is the best private tunnel for a busy founder:**
- **100% Free** (personal plan supports up to 100 devices).
- **Permanent private address** that NEVER changes (unlike free quick tunnels that expire on reboot!).
- **Truly private:** Only devices signed into your Tailscale account (the office PC + your uncle's phone + your phone) can even see Home Helper — nobody else on the internet can reach it!
- **Auto-starts on Windows boot** and runs silently in the background.
- **Supports HTTPS** (`tailscale serve https / http://localhost:8000`), which enables **full Mobile PWA install** AND **live phone microphone recording**!

### 3-Minute Tailscale Setup:
1. Create a free Tailscale account at `https://tailscale.com` (you can use the orphanage's email).
2. Install **Tailscale** on the **Office PC** and sign in (leave "Run unattended" / auto-start enabled).
3. Install the **Tailscale** app on your **Uncle's Phone** (Play Store / App Store), sign in, and turn it **ON** (it stays connected automatically in the background).
4. In the Tailscale admin page, enable **MagicDNS** + **HTTPS Certificates**, then run this ONE command once on the Office PC:
   ```cmd
   tailscale serve --bg http://localhost:8000
   ```
   Tailscale prints a permanent **`https://office-pc.tailXXXX.ts.net`** URL!
5. Open that URL in Chrome/Safari on your uncle's phone -> tap **"Install App"** (or browser menu -> **Add to Home Screen**).
6. Set a **4-digit PIN** in Tab 4 (`Home Profile & Style`) for extra peace of mind.

From that day on, even when you are away:
- As long as the office PC is powered on, your uncle just taps the **Home Helper** icon on his phone from anywhere!
- **0 monthly cost. 0 API limits. 100% private. 100% your own model.**
