# Panduan: Pindah Monitor TikTok & Instagram ke GitHub Actions

**Tujuan:** monitoring tetap jalan 24 jam tiap 30 menit, tapi tidak lagi memakai
token Lapis. **Nol rupiah, tanpa kartu** — GitHub Actions tidak minta kartu sama sekali.

**Yang tetap jalan di Lapis:** balasan bot Telegram (`/start`, `/ping`, `/status`,
`/help` tiap 5 menit) — itu murah, tidak ditandai pemakaian tinggi. Yang pindah
hanya monitor 30 menitannya.

## Langkah 1 — Buat akun GitHub (gratis, tanpa kartu)

1. Buka https://github.com/signup — daftar pakai email apa saja.
2. Tidak ada kartu, tidak ada trial, tidak ada tagihan.

## Langkah 2 — Buat repo PUBLIK

1. Di GitHub, klik `+` → **New repository**.
2. Nama bebas, misal `monitor-tiktok-ig`.
3. **Visibility: Public — ini WAJIB.** Repo privat cuma dapat 2.000 menit
   Actions per bulan, sedangkan monitor ini jalan 48x sehari × ~3 menit =
   ~4.300 menit/bulan, jadi bakal lewat batas. Repo publik gratis tanpa batas menit.
4. Isi repo ini cuma script + workflow — tidak ada token di dalamnya, jadi aman
   dibuka publik. Nama akun yang dipantau memang akun publik juga.

## Langkah 3 — Upload file-file ini ke repo

Upload 4 file ini (pertahankan strukturnya):

- `monitor.py`
- `.github/workflows/monitor.yml`
- `state/last_sassyluzie.json`
- `state/last_adelianandyla.json`

## Langkah 4 — Ambil token bot Telegram (dari BotFather, bukan dari Lapis)

Token bot tidak bisa disalin dari Lapis. Ambil sendiri:

1. Buka Telegram → cari `@BotFather` → `/mybots` → pilih bot kamu → **API Token**.
2. Salin token itu (bentuknya `123456:ABC...`).

## Langkah 5 — Simpan 2 Secrets di repo

Repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**:

| Nama Secret | Isi |
|---|---|
| `TELEGRAM_BOT_TOKEN` | token dari BotFather (Langkah 4) |
| `TELEGRAM_CHAT_ID` | `1276055706` |

## Langkah 6 — Uji jalan manual (PENTING, sebelum matikan monitor Lapis)

1. Repo → tab **Actions** → klik workflow **"Pantau TikTok & Instagram (mandiri)"**
   → **Run workflow**.
2. Tunggu ~2–4 menit, buka log run-nya. Yang benar:
   - Log menulis "TikTok: postingan terbaru masih 7717645922280279348 (dikenal)"
     dan "Instagram: postingan terbaru masih DgSDFLHGoXd (dikenal)" —
     **tidak ada yang dikirim ke Telegram**, karena state awal sudah berisi
     ID terakhir.
   - Log diakhiri "SELESAI. Ada yang dikirim: TIDAK".
3. Kalau log malah error (misal TikTok/PvGram kena bot-check), JANGAN matikan
   monitor Lapis dulu — kirim log error-nya ke Lapis, biar diperbaiki scriptnya.

## Langkah 7 — Baru matikan monitor Lapis

Kalau 1–2 run manual hasilnya cocok dengan cek Lapis di hari yang sama
(sama-sama "tidak ada yang baru"), bilang ke Lapis:

> "matikan cron tiktok-sassyluzie-monitor-30m, monitor sudah pindah ke GitHub Actions"

Lapis yang akan mematikannya. Jangan matikan sendiri dari tempat lain.
Setelah itu, jadwal otomatis `*/30` di workflow yang mengambil alih.

## Kalau ada konten baru

- Video/foto tetap masuk ke Telegram kamu seperti biasa, dengan caption
  "@sassyluzie ada story baru" / "@adelianandyla ada postingan baru".
- State terbaru otomatis tersimpan kembali ke repo (commit "update state monitor"),
  jadi tidak akan terkirim dua kali.

## Batasan yang jujur (baca dulu)

- **Belum diuji live end-to-end.** Script ini ditulis dari cara kerja monitor
  Lapis sekarang, dan bagian-bagiannya sudah dicek sebisa mungkin dari sini:
  postingan TikTok terbaru bisa diambil tanpa browser (`yt-dlp` berhasil
  menemukan postingan terbaru saat paket dibuat; per 10 Des 19:42 WIB
  postingan terbaru adalah 7717645922280279348, video 10 Des 19:08 WIB,
  sudah dikirim Lapis ke Telegram 19:14 WIB); PvGram bisa dibuka tanpa login
  (HTTP 200); tapi API PvGram menolak tanpa token Turnstile, jadi Instagram
  tetap butuh browser — makanya script ini pakai Chromium headless di Actions.
  Unduhan Chromium di lingkungan riset ini diblokir, jadi uji live pertama
  HARUS dilakukan di GitHub Actions (Langkah 6). Selama uji itu belum lolos,
  monitor Lapis tetap jalan — tidak ada yang hilang.
- **Story TikTok** dideteksi dari link avatar, tanpa klik dan tanpa memutar
  story — jadi kamu tetap tidak ketahuan melihat. Kalau cara ini ternyata
  tidak menangkap story baru di uji live, itu akan kelihatan di log dan
  diperbaiki sebelum Lapis dimatikan.
- **Tab Posts PvGram kadang gagal dimuat** — itu sudah terjadi di monitor Lapis
  juga; script ini melewati tab yang gagal dan mencoba lagi 30 menit kemudian.
- **Repo yang 60 hari tidak ada aktivitas** — GitHub menonaktifkan jadwal
  otomatisnya. Selama dipakai tiap hari, ini tidak terjadi. Kalau suatu hari
  berhenti sendiri, tinggal buka tab Actions dan jalankan manual sekali.
- Kalau TikTok/Instagram/PvGram mengubah tampilan halamannya, script bisa
  gagal baca — log akan menunjukkannya, dan Lapis bisa memperbaiki selectornya.
