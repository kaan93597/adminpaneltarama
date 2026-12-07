#!/usr/bin/env python3
"""admin_bul.py — admin panel kesfi (async)"""
import argparse, asyncio, random, re, string, sys, time
from urllib.parse import urljoin, urlparse
import httpx

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

YOL = """admin administrator adminpanel admin-panel panel cpanel whm webmail
yonetim yönetim yonetim-paneli admin/login admin/giris login signin dashboard
console backend manage management control cp portal wp-admin wp-login.php
administrator/index.php admin/index.php admin.php admin.html admin/ panel/
adminarea admin_area adminpanel/ sysadmin superadmin root staff siteadmin
moderator mod cp.php user/login account/login auth login.php index.php
phpmyadmin pma mysql dbadmin db sqladmin server-status server-info
cms/manage cms/admin system settings/config config.php setup install
robots.txt sitemap.xml .git/config .env backup admin/backup
administrator admin1 admin2 admin_area/admin.php manager admin-console
""".split()

ANAHTAR = re.compile(r"(admin|yonetim|yönetim|panel|login|signin|giris|giriş|"
                     r"dashboard|console|backend|manage|auth)", re.I)
SIFRE = re.compile(r'<input[^>]+type=["\']?password', re.I)

def renk(p):
    return "\033[92m" if p >= 8 else "\033[93m" if p >= 6 else "\033[0m"

async def taban(c, kok):
    """soft-404 parmak izi: rastgele yollar ne dönüyor?"""
    olcum = []
    for _ in range(3):
        u = urljoin(kok, "".join(random.choices(string.ascii_lowercase, k=14)))
        try:
            r = await c.get(u)
            olcum.append((r.status_code, len(r.text)))
        except Exception:
            pass
    if not olcum:
        return None
    olcum.sort(key=lambda x: x[1])
    return olcum[len(olcum) // 2]

async def baglanti_topla(c, kok):
    """ana sayfa + robots + sitemap'ten admin izi sür"""
    bulunan = set()
    for yol in ("", "robots.txt", "sitemap.xml"):
        try:
            r = await c.get(urljoin(kok, yol))
        except Exception:
            continue
        for h in re.findall(r'[=:"\'](/[A-Za-z0-9_\-./]{2,80})["\']', r.text):
            if ANAHTAR.search(h):
                bulunan.add(h.lstrip("/"))
        for h in re.findall(r'href=["\']([^"\']+)["\']', r.text, re.I):
            if ANAHTAR.search(h) and len(h) < 120:
                p = urlparse(urljoin(kok, h)).path
                if p and p != "/":
                    bulunan.add(p.lstrip("/"))
    return sorted(bulunan)[:40]

async def dene(c, kok, yol, taban_iz, sonuc, sem, sayac, esik):
    async with sem:
        url = urljoin(kok, yol)
        try:
            r = await c.get(url)
        except Exception:
            return
        sayac[0] += 1
        st, ln = r.status_code, len(r.text)
        puan, sebep = 0, []

        benzer = (taban_iz and st == taban_iz[0]
                  and abs(ln - taban_iz[1]) <= max(40, taban_iz[1] * 0.03))

        if st in (401, 403):
            puan += 4; sebep.append(f"{st} korumali")
        elif st in (301, 302, 303, 307, 308):
            loc = r.headers.get("location", "")
            if loc and ANAHTAR.search(loc) and \
               urlparse(loc).path.rstrip("/") != urlparse(url).path.rstrip("/"):
                puan += 4; sebep.append(f"-> {loc[:60]}")
            else:
                return
        elif st == 200:
            puan += 2
        else:
            return

        if benzer:
            puan -= 3; sebep.append("soft-404 benzeri")

        govde = r.text[:5000]
        if SIFRE.search(govde):
            puan += 4; sebep.append("sifre formu")
        if ANAHTAR.search(govde[:2000]):
            puan += 1
        if puan >= esik:
            sonuc.append((puan, url, st, ln, ", ".join(sebep)))

async def main():
    ap = argparse.ArgumentParser(description="admin panel kesfi")
    ap.add_argument("url")
    ap.add_argument("-w", "--wordlist")
    ap.add_argument("-t", "--threads", type=int, default=20)
    ap.add_argument("-e", "--esik", type=int, default=5)
    ap.add_argument("--timeout", type=float, default=10.0)
    a = ap.parse_args()

    kok = a.url if a.url.startswith(("http://", "https://")) else "https://" + a.url
    kok = kok.rstrip("/") + "/"
    yollar = list(YOL)
    if a.wordlist:
        with open(a.wordlist, encoding="utf-8", errors="ignore") as f:
            yollar += [s.strip() for s in f if s.strip() and not s.startswith("#")]

    basliklar = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "tr,en;q=0.8"}
    async with httpx.AsyncClient(headers=basliklar, follow_redirects=False,
                                 verify=False, timeout=a.timeout,
                                 limits=httpx.Limits(max_connections=a.threads)) as c:
        try:
            ana = await c.get(kok)
        except Exception as e:
            print(f"hedefe ulasilamadi: {e}"); return
        print(f"[i] {kok} -> {ana.status_code}, {len(ana.text)} bayt")

        iz = await taban(c, kok)
        if iz:
            print(f"[i] soft-404 izi: {iz[0]} / ~{iz[1]} bayt")

        ek = await baglanti_topla(c, kok)
        if ek:
            print(f"[i] sayfadan {len(ek)} aday cikarildi")

        hepsi = list(dict.fromkeys(ek + yollar))
        print(f"[i] {len(hepsi)} yol denenecek\n")

        sonuc, sayac, sem = [], [0], asyncio.Semaphore(a.threads)
        bas = time.time()
        await asyncio.gather(*[dene(c, kok, y, iz, sonuc, sem, sayac, a.esik)
                               for y in hepsi])

    sonuc.sort(reverse=True)
    print(f"\n[+] {sayac[0]} istek, {time.time()-bas:.1f} sn, "
          f"{len(sonuc)} bulgu\n")
    for p, u, st, ln, seb in sonuc:
        print(f"{renk(p)}[{p:2d}] {st} {ln:>7}b  {u}  ({seb})\033[0m")

    if sonuc:
        with open("admin_bul.txt", "w", encoding="utf-8") as f:
            for p, u, st, ln, seb in sonuc:
                f.write(f"{p}\t{st}\t{ln}\t{u}\t{seb}\n")
        print("\n[+] admin_bul.txt yazildi")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(1)
