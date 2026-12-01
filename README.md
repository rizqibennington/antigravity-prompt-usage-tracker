# Antigravity Prompt Usage Tracker

Tracker otomatis & dashboard lokal untuk memantau penggunaan token setiap kali kamu mengirim prompt di **Google Antigravity** (**App, IDE, dan CLI**).

Menggunakan fitur resmi **Lifecycle Hooks (`hooks.json`)** tanpa dependensi eksternal (murni Python 3 stdlib + HTML/JS ringan), dilengkapi **Value for Money Leaderboard**, **klasifikasi efisiensi per prompt**, serta **analisa AI otomatis** (kombinasi Gemini, Groq, dan OpenRouter).

---

## Fitur Utama

- **Otomatis di Semua Surface:** Sekali pasang di `~/.gemini/config/hooks.json`, langsung aktif di **Antigravity App**, **Antigravity IDE**, dan **CLI (`agy`)**.
- **Data Token Eksak:** Membaca langsung `input_tokens`, `cache_read_tokens`, `output_tokens`, dan nama model dari `transcript.jsonl`.
- **Dashboard Lokal Super Ringan (`agy-usage`):**
  - **Tab Overview & AI Tips:** Estimasi pemakaian rolling 5-jam & harian, efisiensi *prompt cache*, serta analisa AI otomatis saat dibuka lewat `agy-usage` (tekan `F5` hanya menyegarkan data lokal agar hemat API key).
  - **Tab Model & Top Boros:** Perbandingan model paling hemat vs paling boros (*Value for Money Leaderboard*) dan Top 5 prompt paling boros token.
  - **Tab History:** Tabel riwayat prompt lengkap dengan **pagination**, **sortir semua kolom**, **filter Surface / Model / Rentang Waktu / Efisiensi**, pencarian *debounced*, dan modal detail prompt.
- **Label Efisiensi per Prompt:**
  - `Sangat Hemat` (`< 15k` token baru)
  - `Hemat` (`15k–50k` token baru)
  - `Agak Boros` (`50k–150k` token baru)
  - `Boros` (`>= 150k` token baru)
- **Zero Dependencies & Privasi Aman:** Semua riwayat prompt dan API key disimpan **100% lokal** di komputermu.

---

## Instalasi Cepat (1 Command)

### Prasyarat
- **Python 3.10+** sudah terpasang dan tersedia di `PATH`
- **Google Antigravity** (App, IDE, atau CLI)

### Windows (PowerShell)
```powershell
irm https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main/install.ps1 | iex
```

### macOS / Linux (Bash)
```bash
curl -fsSL https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main/install.sh | bash
```

### Atau Install dari Clone Lokal
```bash
git clone https://github.com/rizqibennington/antigravity-prompt-usage-tracker.git
cd antigravity-prompt-usage-tracker

# Windows (PowerShell)
.\install.ps1

# macOS / Linux
chmod +x install.sh && ./install.sh
```

Installer otomatis akan:
1. Menyalin script tracker ke `~/.gemini/config/prompt-usage-tracker/`.
2. Mendaftarkan hook `Stop` secara aman ke `~/.gemini/config/hooks.json` (tanpa menimpa hook lain milikmu).
3. Memasang command global `agy-usage` di `~/.local/bin`.
4. Mengimpor riwayat prompt lokal yang sudah ada di perangkatmu.

---

## Cara Menggunakan

Buka terminal (**PowerShell**, **CMD**, atau **Bash**) dari folder mana saja, lalu jalankan:

```bash
# Buka dashboard lokal (http://127.0.0.1:8765/) + jalankan analisa AI terbaru
agy-usage

# Lihat ringkasan cepat di terminal saja (misal 20 prompt terakhir)
agy-usage --limit 20

# Impor ulang riwayat dari transcript lokal yang ada
agy-usage --scan-existing
```

---

## Mengaktifkan Analisa AI (Opsional)

Untuk mengaktifkan fitur analisa otomatis **Model Paling Boros vs Hemat**, **Best Value for Money**, dan **Tips & Trik Prompt Hemat**, buat file `.env` di:
- Windows: `%USERPROFILE%\.gemini\config\prompt-usage-tracker\.env`
- macOS / Linux: `~/.gemini/config/prompt-usage-tracker/.env`

Isi minimal **satu** (atau kombinasikan ketiganya untuk hasil terbaik & fallback otomatis):

```env
GEMINI_API_KEY=your_gemini_api_key_here
OPENROUTER_API_KEY=your_openrouter_api_key_here
GROQ_API_KEY=your_groq_api_key_here
```

Jika tidak mengisi API key, dashboard tetap berjalan normal dengan analisa lokal otomatis.

---

## Kustomisasi Budget & Context Window

Edit file `~/.gemini/config/prompt-usage-tracker/settings.json` sesuai paket Antigravity yang kamu gunakan:

```json
{
  "five_hour_token_budget": 5000000,
  "daily_token_budget": 20000000,
  "context_limits": {
    "gemini": 1000000,
    "claude": 200000,
    "gpt": 400000,
    "default": 1000000
  }
}
```

---

## Struktur Proyek

```text
antigravity-prompt-usage-tracker/
├── src/
│   ├── tracker.py        # Hook Stop Antigravity (mencatat token per prompt)
│   ├── ai_analyzer.py    # Analisa AI gabungan (Gemini + Groq + OpenRouter)
│   ├── server.py         # Server lokal 127.0.0.1:8765 untuk auto-refresh & analisa
│   ├── view_history.py   # CLI viewer & backfill transcript lama
│   ├── dashboard.html    # Dashboard visual interaktif (3 tab, sort & filter)
│   └── settings.json     # Konfigurasi default budget & context window
├── install.ps1           # Installer otomatis Windows
├── install.sh            # Installer otomatis macOS / Linux
├── .env.example          # Template konfigurasi API key
├── .gitignore
├── LICENSE
└── README.md
```

---

## Lisensi

[MIT License](LICENSE)
