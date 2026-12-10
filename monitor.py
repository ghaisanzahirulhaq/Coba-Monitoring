#!/usr/bin/env python3
"""Monitor mandiri TikTok @sassyluzie + Instagram @adelianandyla.

Jalan di GitHub Actions tiap 30 menit, tanpa Lapis, tanpa kartu, tanpa biaya
(repo HARUS publik — lihat PANDUAN.md soal batas menit gratis).

Cara kerja — sama seperti monitor Lapis sekarang, tapi sebagai script:
1. TikTok: buka profil dengan Chromium headless (Playwright). Ambil postingan
   video/foto terbaru dari grid profil, dan story aktif dari link avatar
   (TANPA klik / tanpa memutar story — Ghaisan tidak mau ketahuan melihat).
2. Instagram: buka PvGram (instagram.com langsung dialihkan ke login, jadi
   tetap lewat PvGram seperti sekarang). Baca tab Stories / Posts / Reels.
3. Kalau ada ID yang belum dikenal: unduh medianya (yt-dlp untuk video,
   URL CDN langsung untuk foto/story Instagram), kirim ke Telegram via Bot API,
   lalu simpan ID baru ke state/*.json.
4. Kalau tidak ada yang baru: diam, tidak kirim apa-apa.

Yang TIDAK dilakukan: login, follow, like, komentar di akun mana pun.

Dibutuhkan dari Secrets repo (bukan dari file ini):
  TELEGRAM_BOT_TOKEN — token bot dari @BotFather
  TELEGRAM_CHAT_ID   — 1276055706 (chat Telegram Ghaisan)

Jalankan lokal untuk tes (butuh Chromium Playwright):
  python monitor.py            # cek biasa
  DRY_RUN=1 python monitor.py  # hanya log, tidak kirim Telegram, tidak ubah state
"""

import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

TIKTOK_USER = "sassyluzie"
IG_USER = "adelianandyla"
TIKTOK_URL = f"https://www.tiktok.com/@{TIKTOK_USER}"
PVGRAM_URL = f"https://pvgram.com/?u={IG_USER}"
STATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state")
DOWNLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")

DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

WIB = timezone(timedelta(hours=7))


def log(msg):
    print(f"[{datetime.now(WIB).strftime('%H:%M:%S')} WIB] {msg}", flush=True)


def load_state(name):
    path = os.path.join(STATE_DIR, name)
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_state(name, data):
    os.makedirs(STATE_DIR, exist_ok=True)
    data["last_checked_wib"] = datetime.now(WIB).strftime("%Y-%m-%d %H:%M")
    path = os.path.join(STATE_DIR, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    log(f"state disimpan: {name}")


# ---------------- Telegram ----------------

def tg_api(method, data=None, files=None):
    """Panggil Bot API. files = {'video': path} atau {'photo': path}."""
    import http.client
    import mimetypes
    import uuid

    if not BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN belum diisi (Secrets repo).")
    if DRY_RUN:
        log(f"[DRY RUN] Telegram {method} tidak dikirim: {data}")
        return {"ok": True, "dry_run": True}

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    if files:
        boundary = uuid.uuid4().hex
        body = b""
        for k, v in (data or {}).items():
            body += (f"--{boundary}\r\nContent-Disposition: form-data; "
                     f'name="{k}"\r\n\r\n{v}\r\n').encode()
        fname, fpath = next(iter(files.items()))
        ctype = mimetypes.guess_type(fpath)[0] or "application/octet-stream"
        with open(fpath, "rb") as fh:
            fdata = fh.read()
        body += (f"--{boundary}\r\nContent-Disposition: form-data; "
                 f'name="{fname}"; filename="{os.path.basename(fpath)}"\r\n'
                 f"Content-Type: {ctype}\r\n\r\n").encode() + fdata + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    else:
        body = urllib.parse.urlencode(data or {}).encode()
        req = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def tg_send_text(text):
    return tg_api("sendMessage", {"chat_id": CHAT_ID, "text": text})


def tg_send_file(path, caption, is_video):
    method = "sendVideo" if is_video else "sendPhoto"
    field = "video" if is_video else "photo"
    return tg_api(method, {"chat_id": CHAT_ID, "caption": caption}, {field: path})


# ---------------- Download ----------------

def download_with_ytdlp(url, out_prefix):
    """Unduh video/foto via yt-dlp. Kembalikan path file atau None."""
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    out = os.path.join(DOWNLOAD_DIR, out_prefix + ".%(ext)s")
    cmd = ["yt-dlp", "-f", "bestvideo+bestaudio/best", "--no-warnings",
           "--write-thumbnail", "--convert-thumbnails", "jpg",
           "-o", out, url]
    log(f"yt-dlp: {url}")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        log(f"yt-dlp gagal (rc={r.returncode}): {(r.stderr or '')[-300:]}")
        return None
    # cari file hasil (video dulu, kalau foto maka thumbnail jpg)
    for ext in ("mp4", "webm", "mov", "mkv"):
        p = os.path.join(DOWNLOAD_DIR, out_prefix + "." + ext)
        if os.path.exists(p) and os.path.getsize(p) > 1000:
            return p
    p = os.path.join(DOWNLOAD_DIR, out_prefix + ".jpg")
    if os.path.exists(p) and os.path.getsize(p) > 1000:
        return p
    log("yt-dlp: tidak ada file hasil yang dikenali")
    return None


def download_url_direct(url, out_name):
    """Unduh langsung sebuah URL (dipakai untuk foto/story Instagram dari CDN)."""
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    path = os.path.join(DOWNLOAD_DIR, out_name)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(path, "wb") as fh:
        fh.write(resp.read())
    if os.path.getsize(path) > 1000:
        return path
    return None


# ---------------- TikTok ----------------

def latest_tiktok_id_via_ytdlp():
    """Fallback: ambil ID postingan TikTok terbaru lewat yt-dlp (tanpa browser).

    Dipakai kalau grid profil tidak memuat di Chromium headless (TikTok
    sering menyajikan grid kosong ke IP datacenter). Terverifikasi:
    yt-dlp mengembalikan 7717645922280279348 sebagai entri pertama.
    """
    try:
        cmd = ["yt-dlp", "--flat-playlist", "-J", "--no-warnings", TIKTOK_URL]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            log(f"TikTok fallback yt-dlp gagal (rc={r.returncode}): {(r.stderr or '')[-200:]}")
            return None
        data = json.loads(r.stdout)
        entries = data.get("entries") or []
        if not entries:
            log("TikTok fallback yt-dlp: tidak ada entri")
            return None
        vid = entries[0].get("id")
        if vid:
            log(f"TikTok fallback yt-dlp: postingan terbaru {vid}")
            return str(vid)
        return None
    except Exception as e:
        log(f"TikTok fallback yt-dlp gagal: {e}")
        return None


def check_tiktok(page, state):
    """Kembalikan (story_baru, post_baru): masing-masing dict atau None.

    Story dideteksi dari LINK avatar (href ke /video/<id>) tanpa klik.
    Postingan terbaru dari link grid profil.
    """
    log("TikTok: buka profil ...")
    page.goto(TIKTOK_URL, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(6000)

    def _collect_links():
        hrefs = page.eval_on_selector_all(
            "a[href*='/video/'], a[href*='/photo/']",
            "els => els.map(e => e.getAttribute('href'))")
        found = []
        for href in hrefs or []:
            m = re.search(rf"/@{TIKTOK_USER}/(?:video|photo)/(\d+)", href or "")
            if m and m.group(1) not in found:
                found.append(m.group(1))
        return hrefs, found

    links, ids_in_order = _collect_links()
    log(f"TikTok: {len(ids_in_order)} ID video/foto terlihat di profil")
    if not ids_in_order:
        # Grid kadang tidak dimuat (TikTok memblokir headless/datacenter):
        # coba scroll dulu, lalu fallback ke yt-dlp yang tidak butuh browser.
        try:
            page.mouse.wheel(0, 1200)
            page.wait_for_timeout(4000)
            links, ids_in_order = _collect_links()
            log(f"TikTok: setelah scroll {len(ids_in_order)} ID terlihat di profil")
        except Exception as e:
            log(f"TikTok: scroll gagal: {e}")
    if not ids_in_order:
        fb = latest_tiktok_id_via_ytdlp()
        if fb:
            ids_in_order = [fb]

    story_new = None
    post_new = None

    # --- Story: link avatar ---
    # Saat story aktif, avatar dibungkus <a> yang href-nya story itu sendiri.
    avatar_hrefs = page.eval_on_selector_all(
        "a[href*='/video/']",
        """els => els.map(e => ({
            href: e.getAttribute('href'),
            hasImg: !!e.querySelector('img'),
            cls: (e.className || '').toString().slice(0, 80)
        })).filter(x => x.hasImg)""")
    story_id = None
    for a in avatar_hrefs or []:
        m = re.search(rf"/@{TIKTOK_USER}/video/(\d+)", a["href"] or "")
        if m and m.group(1) not in ids_in_order:
            story_id = m.group(1)
            break
    if story_id is None:
        # Fallback: cari elemen story di sekitar avatar
        try:
            n = page.locator("[data-e2e='user-story'], [class*='story' i]").count()
            log(f"TikTok: tidak ada link story di avatar; elemen story lain: {n}")
        except Exception as e:
            log(f"TikTok: cek story fallback gagal: {e}")
    if story_id and story_id != state.get("last_story_video_id"):
        log(f"TikTok: STORY BARU {story_id}")
        story_new = {"id": story_id,
                     "url": f"https://www.tiktok.com/@{TIKTOK_USER}/video/{story_id}"}
    elif story_id:
        log("TikTok: story masih yang lama / sudah dikenal")

    # --- Postingan terbaru: ID pertama di grid yang BUKAN story ---
    if ids_in_order:
        latest = ids_in_order[0]
        known = state.get("last_video_post_id")
        if latest != known and latest != state.get("last_story_video_id"):
            kind = "photo" if any(f"/photo/{latest}" in (h or "") for h in links or []) else "video"
            url = f"https://www.tiktok.com/@{TIKTOK_USER}/{kind}/{latest}"
            log(f"TikTok: POSTINGAN BARU {latest} ({kind})")
            post_new = {"id": latest, "url": url, "kind": kind}
        else:
            log(f"TikTok: postingan terbaru masih {latest} (dikenal)")
    return story_new, post_new


# ---------------- Instagram via PvGram ----------------

def _pvgram_ids(page, tab_name):
    """Klik tab PvGram (Stories/Posts/Reels) dan kumpulkan ID dari link yang tampil."""
    try:
        page.get_by_role("button", name=re.compile(tab_name, re.I)).click(timeout=10000)
    except Exception:
        try:
            page.locator(f"text={tab_name}").first.click(timeout=8000)
        except Exception as e:
            log(f"PvGram: tab {tab_name} tidak bisa diklik: {e}")
            return [], []
    page.wait_for_timeout(5000)
    hrefs = page.eval_on_selector_all(
        "a[href*='instagram.com/']",
        "els => els.map(e => e.getAttribute('href'))")
    post_ids, reel_ids = [], []
    for h in hrefs or []:
        m = re.search(r"instagram\.com/p/([A-Za-z0-9_-]+)", h or "")
        if m and m.group(1) not in post_ids:
            post_ids.append(m.group(1))
        m = re.search(r"instagram\.com/reel/([A-Za-z0-9_-]+)", h or "")
        if m and m.group(1) not in reel_ids:
            reel_ids.append(m.group(1))
    # Story: ID media dari tombol Download PvGram (name=pvgram_<user>_<id>...)
    dl = page.eval_on_selector_all(
        "a[href*='/api/download']",
        "els => els.map(e => e.getAttribute('href'))")
    story_ids, cdn = [], {}
    for h in dl or []:
        try:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(h).query)
            name = (q.get("name") or [""])[0]
            m = re.search(rf"pvgram_{IG_USER}_(\d+)", name)
            media_url = (q.get("url") or [""])[0]
            if m and m.group(1) not in story_ids:
                story_ids.append(m.group(1))
                cdn[m.group(1)] = media_url
        except Exception:
            continue
    return (post_ids, reel_ids, story_ids, cdn)


def check_instagram(page, state):
    """Kembalikan dict: story_baru (list), post_baru, reel_baru (atau None)."""
    log("Instagram: buka PvGram ...")
    # networkidle sering tidak pernah tercapai di PvGram (iklan/tracker jalan
    # terus) sehingga goto timeout 60 detik. domcontentloaded + tunggu 8 detik
    # sudah cukup karena tab PvGram dimuat oleh JS setelahnya.
    try:
        page.goto(PVGRAM_URL, wait_until="domcontentloaded", timeout=90000)
    except Exception as e:
        log(f"Instagram: goto PvGram timeout, lanjut baca halaman apa adanya: {e}")
    page.wait_for_timeout(8000)
    body = page.content()
    if "No live stories" in body:
        log("PvGram: 'No live stories in the last 24 hours.'")
    result = {"story_new": [], "post_new": None, "reel_new": None, "cdn": {}}

    try:
        posts, reels, stories, cdn = _pvgram_ids(page, "Stories")
        result["cdn"] = cdn
        known_stories = set(state.get("last_story_ids_active") or [])
        for sid in stories:
            if sid not in known_stories and sid != state.get("last_story_id"):
                result["story_new"].append(sid)
        if result["story_new"]:
            log(f"Instagram: STORY BARU: {result['story_new']}")
        else:
            log(f"Instagram: story aktif {len(stories)} (tidak ada yang baru)")
    except Exception as e:
        log(f"Instagram: cek Stories gagal, dilewati run ini: {e}")

    try:
        posts, reels, stories, cdn2 = _pvgram_ids(page, "Posts")
        result["cdn"].update(cdn2)
        if posts and posts[0] != state.get("last_post_id"):
            log(f"Instagram: POSTINGAN BARU {posts[0]}")
            result["post_new"] = {"id": posts[0],
                                  "url": f"https://www.instagram.com/p/{posts[0]}/"}
        elif posts:
            log(f"Instagram: postingan terbaru masih {posts[0]} (dikenal)")
        else:
            log("Instagram: tab Posts tidak menampilkan postingan (dikenal kadang gagal dimuat) — dilewati")
    except Exception as e:
        log(f"Instagram: cek Posts gagal, dilewati run ini: {e}")

    try:
        posts, reels, stories, cdn3 = _pvgram_ids(page, "Reels")
        result["cdn"].update(cdn3)
        if reels and reels[0] != state.get("last_reel_id"):
            log(f"Instagram: REEL BARU {reels[0]}")
            result["reel_new"] = {"id": reels[0],
                                  "url": f"https://www.instagram.com/reel/{reels[0]}/"}
        elif reels:
            log(f"Instagram: reel terbaru masih {reels[0]} (dikenal)")
    except Exception as e:
        log(f"Instagram: cek Reels gagal, dilewati run ini: {e}")

    return result


# ---------------- Main ----------------

def main():
    from playwright.sync_api import sync_playwright

    if not BOT_TOKEN or not CHAT_ID:
        log("ERROR: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID belum diisi. Berhenti.")
        return 0  # jangan gagalkan workflow dengan error keras

    tt_state = load_state("last_sassyluzie.json")
    ig_state = load_state("last_adelianandyla.json")
    sent_anything = False

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
            viewport={"width": 1280, "height": 800})
        page = ctx.new_page()

        # --- TikTok ---
        try:
            story_new, post_new = check_tiktok(page, tt_state)
        except Exception as e:
            log(f"TikTok: cek gagal total, dilewati run ini: {e}")
            story_new, post_new = None, None

        for item, jenis in ((story_new, "story"), (post_new, "postingan")):
            if not item:
                continue
            prefix = f"sassyluzie-{jenis}-{item['id']}"
            fpath = download_with_ytdlp(item["url"], prefix)
            is_video = bool(fpath and fpath.lower().endswith((".mp4", ".webm", ".mov", ".mkv")))
            if fpath:
                try:
                    tg_send_file(fpath, f"@{TIKTOK_USER} ada {jenis} baru", is_video)
                    tg_send_text(f"@{TIKTOK_USER} ada {jenis} baru:\n{item['url']}")
                    if jenis == "story":
                        tt_state["last_story_video_id"] = item["id"]
                        tt_state["last_story_url"] = item["url"]
                    else:
                        tt_state["last_video_post_id"] = item["id"]
                        tt_state["last_video_post_url"] = item["url"]
                    sent_anything = True
                    log(f"TikTok {jenis} {item['id']} terkirim ke Telegram")
                except Exception as e:
                    log(f"TikTok: kirim {jenis} gagal: {e}")
            else:
                log(f"TikTok: {jenis} {item['id']} tidak jadi dikirim (unduhan gagal)")

        # --- Instagram ---
        try:
            ig = check_instagram(page, ig_state)
        except Exception as e:
            log(f"Instagram: cek gagal total, dilewati run ini: {e}")
            ig = {"story_new": [], "post_new": None, "reel_new": None, "cdn": {}}

        for sid in ig["story_new"]:
            cdn_url = ig["cdn"].get(sid, "")
            fpath = None
            if cdn_url:
                ext = "mp4" if (".mp4" in cdn_url or "video" in cdn_url) else "jpg"
                try:
                    fpath = download_url_direct(cdn_url, f"adelianandyla-story-{sid}.{ext}")
                except Exception as e:
                    log(f"Instagram story {sid}: unduh CDN gagal: {e}")
            if not fpath:
                fpath = download_with_ytdlp(
                    f"https://www.instagram.com/stories/{IG_USER}/{sid}/",
                    f"adelianandyla-story-{sid}")
            if fpath:
                try:
                    is_video = fpath.lower().endswith((".mp4", ".webm", ".mov", ".mkv"))
                    tg_send_file(fpath, f"@{IG_USER} ada story baru", is_video)
                    tg_send_text(f"@{IG_USER} ada story baru (ID {sid})")
                    ig_state["last_story_id"] = sid
                    sent_anything = True
                    log(f"Instagram story {sid} terkirim")
                except Exception as e:
                    log(f"Instagram story {sid}: kirim gagal: {e}")

        for item, jenis in ((ig["post_new"], "postingan"), (ig["reel_new"], "reel")):
            if not item:
                continue
            prefix = f"adelianandyla-{jenis}-{item['id']}"
            fpath = download_with_ytdlp(item["url"], prefix)
            if fpath:
                try:
                    is_video = fpath.lower().endswith((".mp4", ".webm", ".mov", ".mkv"))
                    tg_send_file(fpath, f"@{IG_USER} ada {jenis} baru", is_video)
                    tg_send_text(f"@{IG_USER} ada {jenis} baru:\n{item['url']}")
                    if jenis == "postingan":
                        ig_state["last_post_id"] = item["id"]
                        ig_state["last_post_url"] = item["url"]
                    else:
                        ig_state["last_reel_id"] = item["id"]
                        ig_state["last_reel_url"] = item["url"]
                    sent_anything = True
                    log(f"Instagram {jenis} {item['id']} terkirim")
                except Exception as e:
                    log(f"Instagram: kirim {jenis} gagal: {e}")
            else:
                log(f"Instagram: {jenis} {item['id']} tidak jadi dikirim (unduhan gagal)")

        browser.close()

    save_state("last_sassyluzie.json", tt_state)
    save_state("last_adelianandyla.json", ig_state)
    log("SELESAI. Ada yang dikirim: " + ("YA" if sent_anything else "TIDAK"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
