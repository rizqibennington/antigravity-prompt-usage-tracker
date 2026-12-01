# Antigravity Prompt Usage Tracker

Tracker otomatis, **In-Chat Usage Guard**, dan dashboard lokal ringan untuk memantau pemakaian token & efisiensi kerja setiap kali kamu mengirim prompt di **Google Antigravity** (**App, IDE, dan CLI**).

Menggunakan **Lifecycle Hooks (`hooks.json`)** resmi Antigravity tanpa dependensi eksternal (murni Python 3 stdlib + HTML/SVG ringan), dilengkapi **Work-Aware Efficiency Scoring**, **Per-Project Breakdown**, **Chart 30 Hari**, **Export CSV**, serta **analisa AI otomatis** (kombinasi **Groq + OpenRouter + Gemini**).

![Antigravity Prompt Usage Tracker Dashboard](assets/dashboard-preview.png)

---

## Fitur Utama

- **Otomatis di Semua Surface:** Sekali pasang di `~/.gemini/config/hooks.json`, langsung aktif di **Antigravity App**, **Antigravity IDE**, dan **CLI (`agy`)** + auto-sync cepat saat dashboard dibuka.
- **In-Chat Usage Guard (`PreInvocation` Hook):** Peringatan otomatis di chat (tampil di UI user saja, **0 token** ke model) ketika **Context Window > 60%** (mengingatkan `/compact`) atau **Budget 5-Jam > 80%**.
- **Penilaian Adil Berbasis Hasil Kerja (*Work-Aware Efficiency*):**
  - Tidak sekadar menilai boros dari total token mentah — menghitung **Unit Kerja Nyata** dari jumlah edit/tulis file, eksekusi command, riset kode, dan output.
  - 5 kelas transparan: `Sangat Efisien`, `Produktif (Tugas Besar)`, `Wajar`, `Overhead`, dan `Boros`.
- **Dashboard Lokal Super Ringan (`agy-usage`):**
  - **Tab Overview & AI Tips:** KPI 5-jam & harian, **Chart 30 Hari 3-Metrik** (Total Token, Jumlah Prompt, Biaya per Unit Kerja), Donut Chart Efisiensi, dan **Rekomendasi Model AI** (Tugas Harian, Tugas Sulit, Model Dihindari).
  - **Tab Model & Top Prompt:** *Work-Adjusted Value for Money Leaderboard*, Horizontal Bar Chart, Top 5 Paling Boros vs Top 5 Paling Produktif, serta **Biaya Token per Proyek/Folder**.
  - **Tab History:** Pagination 25/50/100 baris, sortir semua kolom, filter Surface / Model / Rentang Waktu / Efisiensi, pencarian *debounced*, modal detail prompt, dan **Export CSV** (siap buka di Excel).
  - **⚙ Pengaturan di UI:** Kalibrasi target budget & ambang peringatan langsung dari browser tanpa edit JSON manual.
- **Zero Dependencies & Privasi 100% Lokal:** Semua riwayat prompt dan API key hanya tersimpan di komputermu.

---

## Instalasi Cepat (1 Baris)

### Prasyarat
- **Python 3.10+** sudah terpasang dan ada di `PATH`
- **Google Antigravity** (App, IDE, atau CLI)

### Windows (PowerShell)
```powershell
irm https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main/install.ps1 | iex
```

### macOS / Linux (Bash)
```bash
curl -fsSL https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main/install.sh | bash
```

### Atau Install dari Clone Lokal (Bebas di Folder Mana Saja)
```bash
git clone https://github.com/rizqibennington/antigravity-prompt-usage-tracker.git
cd antigravity-prompt-usage-tracker

# Windows (PowerShell)
.\install.ps1

# macOS / Linux
chmod +x install.sh && ./install.sh
```

---

## Cara Menggunakan

Jalankan dari terminal (**PowerShell**, **CMD**, atau **Bash**) di folder mana saja:

```bash
# Buka dashboard lokal (http://127.0.0.1:8765/) + jalankan analisa AI terbaru
# (Tekan F5 di browser hanya menyegarkan data lokal agar hemat API key)
agy-usage

# Lihat ringkasan cepat di terminal saja (misal 20 prompt terakhir)
agy-usage --limit 20

# Update ke versi terbaru dari GitHub tanpa menghapus .env & history
agy-usage --update

# Impor ulang seluruh riwayat transcript lokal
agy-usage --scan-existing
```

---

## Mengaktifkan Analisa AI (Opsional)

Untuk mengaktifkan analisa otomatis **Tugas Harian vs Tugas Sulit vs Model Dihindari** & **Tips Prompt Hemat**, buat file `.env` di:
- Windows: `%USERPROFILE%\.gemini\config\prompt-usage-tracker\.env`
- macOS / Linux: `~/.gemini/config/prompt-usage-tracker/.env`

Isi minimal **satu** (atau kombinasikan ketiganya untuk hasil sintesis terbaik + fallback otomatis):

```env
GEMINI_API_KEY=your_gemini_api_key_here
OPENROUTER_API_KEY=your_openrouter_api_key_here
GROQ_API_KEY=your_groq_api_key_here
```

Jika tidak mengisi API key, dashboard tetap berjalan penuh dengan analisa lokal otomatis.

---

## Uninstall

### Windows (PowerShell)
```powershell
irm https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main/uninstall.ps1 | iex
```

### macOS / Linux (Bash)
```bash
curl -fsSL https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main/uninstall.sh | bash
```

Uninstaller hanya menghapus entry `prompt-usage-tracker` dari `hooks.json` tanpa mengganggu hook Antigravity lain milikmu.

---

## Struktur Proyek

```text
antigravity-prompt-usage-tracker/
├── assets/
│   └── dashboard-preview.png  # Preview dashboard (data demo)
├── src/
│   ├── tracker.py             # Stop Hook (token, work units, project, auto-sync)
│   ├── guard.py               # PreInvocation Hook (in-chat hemat warning)
│   ├── ai_analyzer.py         # Analisa AI gabungan (Groq + OpenRouter + Gemini)
│   ├── server.py              # Server lokal 127.0.0.1:8765 + Settings API
│   ├── view_history.py        # CLI viewer, backfill & --update
│   ├── dashboard.html         # Dashboard 3-tab, SVG charts, Settings & CSV export
│   └── settings.json          # Konfigurasi default budget & guard
├── install.ps1 / install.sh   # Installer otomatis (Windows / macOS / Linux)
├── uninstall.ps1 / uninstall.sh
├── .env.example
├── .gitignore
├── LICENSE
└── README.md
```

---

## Lisensi

[MIT License](LICENSE)
