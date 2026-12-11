"""Primorsko Bot - 1 prispevek denne na Facebook + Instagram stranky Balkanske potraviny Primorsko.
Sude dny produkt z e-shopu, liche dny recept z www.bpprimorsko.cz/recepty/. Nic se neopakuje.
"""
import gzip, io, json, os, random, re, sys, time
from datetime import datetime
from html import unescape
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

SHOP = "https://www.bpprimorsko.cz"
GRAPH = "https://graph.facebook.com/v21.0"
LOG = "posted.json"


_PT = {}


def page_token():
    """Vrati token stranky. Kdyz je v PAGE_TOKEN uzivatelsky token, odvodi z nej token stranky."""
    if "t" in _PT:
        return _PT["t"]
    tok, page = os.environ["PAGE_TOKEN"].strip(), os.environ["FB_PAGE_ID"].strip()
    me = requests.get("%s/me" % GRAPH, params={"fields": "id,name", "access_token": tok}, timeout=30).json()
    print("Token patri:", me.get("name"), me.get("id"), me.get("error", {}).get("message", ""))
    if me.get("id") != page:
        r = requests.get("%s/%s" % (GRAPH, page), params={"fields": "access_token,name", "access_token": tok}, timeout=30).json()
        if r.get("access_token"):
            print("Pouzit token stranky:", r.get("name"))
            tok = r["access_token"]
        else:
            acc = requests.get("%s/me/accounts" % GRAPH, params={"fields": "id,name,access_token", "limit": 100,
                               "access_token": tok}, timeout=30).json()
            pages = acc.get("data", [])
            pick = [p for p in pages if p.get("id") == page] or [p for p in pages if "primorsko" in p.get("name", "").lower()]
            if pick and pick[0].get("access_token"):
                print("Pouzit token stranky ze seznamu:", pick[0].get("name"), pick[0].get("id"))
                tok = pick[0]["access_token"]
                os.environ["FB_PAGE_ID"] = pick[0]["id"]
            else:
                print("Token stranky nelze odvodit:", acc.get("error", {}).get("message", "stranek: %d" % len(pages)))
    _PT["t"] = tok
    return tok


def ig_id():
    if os.environ.get("IG_USER_ID"):
        return os.environ["IG_USER_ID"].strip()
    try:
        r = requests.get("%s/%s" % (GRAPH, os.environ["FB_PAGE_ID"]), params={"fields": "instagram_business_account",
                         "access_token": page_token()}, timeout=30).json()
        return r.get("instagram_business_account", {}).get("id")
    except Exception:
        return None
POST_HOUR = int(os.environ.get("POST_HOUR", "11"))
UA = {"User-Agent": "Mozilla/5.0 (PrimorskoBot)"}
GREEN, DARK, WHITE = (46, 125, 50), (20, 60, 25), (255, 255, 255)
W, H = 1080, 1350

TAGS_PRODUCT = "#bulharskepotraviny #balkanskepotraviny #primorsko #praha7 #holesovice #bulharsko #balkan #bulharskyobchod #sirene #kaskaval #ljutenica #bulgaria #българи #българивпрага #българскихрани"
TAGS_RECIPE = "#bulharskerecepty #balkanskakuchyne #recept #vareni #bulharsko #balkan #primorsko #praha7 #holesovice #bulgarianfood #българскакухня #рецепта #българивчехия"
FOOTER = ("📍 Balkánské potraviny Primorsko\nPlynární 1364/4, Praha 7 – Holešovice (kousek od metra Nádraží Holešovice)\n"
          "🛒 E-shop s dovozem po celé ČR: www.bpprimorsko.cz\n📞 +420 776 366 679")


def log(*a):
    print(*a, flush=True)


def get(url, **kw):
    r = requests.get(url, headers=UA, timeout=40, **kw)
    r.raise_for_status()
    return r


def clean(t):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()


def meta(html, name):
    m = re.search(r'<meta[^>]+(?:property|name|itemprop)="%s"[^>]*content="([^"]*)"' % re.escape(name), html) or \
        re.search(r'<meta[^>]+content="([^"]*)"[^>]+(?:property|name|itemprop)="%s"' % re.escape(name), html)
    return unescape(m.group(1)) if m else ""


# ------------------------------------------------------------------ produkty
def shop_urls():
    idx = get(SHOP + "/sitemap.xml").text
    urls = []
    for sm in re.findall(r"<loc>([^<]+)</loc>", idx):
        raw = get(sm).content
        if sm.endswith(".gz"):
            raw = gzip.decompress(raw)
        urls += re.findall(r"<loc>([^<]+)</loc>", raw.decode("utf-8", "ignore"))
    skip = ("/recepty", "/kontakty", "/obchodni-podminky", "/podminky", "/blog", "/clanky", "/formular", "/kosik", "/login", "/registrace")
    return [u for u in urls if u.startswith(SHOP) and u.count("/") == 4 and not any(s in u for s in skip)]


def product(url):
    html = get(url).text
    if "type-product" not in html:
        return None
    img = meta(html, "og:image").split("?")[0]
    price = meta(html, "price") or meta(html, "product:price:amount")
    avail = re.search(r'itemprop="availability"[^>]*href="([^"]+)"', html)
    name = clean(re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S).group(1)) if re.search(r"<h1", html) else ""
    short = re.search(r'class="p-short-description"[^>]*>(.*?)</div>', html, re.S)
    if not (img and price and name) or "/user/shop/" not in img:
        return None
    try:
        price = float(price)
    except ValueError:
        return None
    if price <= 0:
        return None
    return {"url": url, "name": name, "img": img, "price": price, "short": clean(short.group(1)) if short else "",
            "in_stock": bool(avail and "InStock" in avail.group(1))}


def pick_product(done):
    urls = [u for u in shop_urls() if u not in done]
    random.shuffle(urls)
    backup = None
    for u in urls[:80]:
        try:
            p = product(u)
        except Exception as e:
            log("skip", u, e)
            continue
        if not p:
            continue
        if p["in_stock"]:
            return p
        backup = backup or p
    return backup


def product_caption(p):
    price = ("%.2f" % p["price"]).replace(".", ",") + " Kč"
    stock = "✅ Skladem v naší prodejně v Holešovicích" if p["in_stock"] else "📦 Rádi vám ho objednáme – stačí poslat poptávku"
    lines = ["🇧🇬 " + p["name"], "", p["short"] or "Pravá bulharská a balkánská chuť přímo v Praze.", "",
             "💰 Cena: " + price, stock, "👉 Objednat online: " + p["url"], "", FOOTER, "", TAGS_PRODUCT]
    return "\n".join(lines)


# ------------------------------------------------------------------ recepty
def meta_txt(metai, desc):
    if not metai:
        return ""
    t = clean(metai.group(1))
    if desc and clean(desc.group(1)) in t:
        t = t.split(clean(desc.group(1)))[0]
    return t.split("Suroviny")[0].strip()[:80]


def recipes():
    html = get(SHOP + "/recepty/").text
    out = []
    for block in re.split(r'(?=<[a-z]+[^>]*class="bpr-card)', html)[1:]:
        name = re.search(r'class="bpr-name"[^>]*>(.*?)</', block, re.S)
        if not name:
            continue
        name = clean(name.group(1))
        desc = re.search(r'class="bpr-desc"[^>]*>(.*?)</', block, re.S)
        metai = re.search(r'class="bpr-meta"[^>]*>(.*?)</div>', block, re.S)
        lbl = re.search(r'class="bpr-lbl"[^>]*>(.*?)</', block, re.S)
        imgs = [i.split("?")[0] for i in re.findall(r'<img[^>]+src="([^"]+/user/shop/[^"]+)"', block)]
        ingr = re.search(r"Suroviny</h3>(.*?)</(?:ul|ol)>", block, re.S)
        ingr = [clean(x) for x in re.findall(r"<li[^>]*>(.*?)</li>", ingr.group(1), re.S)] if ingr else []
        prods = []
        di = re.search(r'data-items="([^"]*)"', block)
        if di:
            try:
                for it in json.loads(unescape(di.group(1))):
                    if it.get("u") and (it["u"], it.get("r", "")) not in prods:
                        prods.append((it["u"], it.get("r", "").strip() or "produkt"))
            except ValueError:
                pass
        out.append({"name": name, "desc": clean(desc.group(1)) if desc else "", "meta": meta_txt(metai, desc),
                    "label": clean(lbl.group(1)) if lbl else "", "img": imgs[0] if imgs else "", "ingr": ingr, "prods": prods[:8]})
    return out


def recipe_images(r, limit=3):
    """Fotky receptu: vlastni fotka z karty + fotky surovin z e-shopu (na webu je dotahuje JS, v HTML nejsou)."""
    imgs = [r["img"]] if r["img"] else []
    for h, _ in r["prods"]:
        if len(imgs) >= limit:
            break
        try:
            p = product(SHOP + h if h.startswith("/") else h)
        except Exception as e:
            log("skip foto", h, e)
            continue
        if p and p["img"] not in imgs:
            imgs.append(p["img"])
    return imgs


def pick_recipe(done):
    allr = [r for r in recipes() if r["name"] not in done]
    random.shuffle(allr)
    for r in allr[:25]:
        r["imgs"] = recipe_images(r)
        if r["imgs"]:
            return r
        log("recept bez fotky - preskakuji:", r["name"])
    return None


def recipe_caption(r):
    lines = ["🍲 RECEPT DNE: " + r["name"], ""]
    if r["desc"]:
        lines += [r["desc"], ""]
    if r["meta"]:
        lines += [r["meta"], ""]
    if r["ingr"]:
        lines += ["🧺 Suroviny:"] + ["• " + i for i in r["ingr"][:12]] + [""]
    lines += ["👩‍🍳 Celý postup najdete na webu: " + SHOP + "/recepty/"]
    if r["prods"]:
        lines += ["", "🛒 Nákupní seznam – suroviny koupíte u nás:"] + ["• %s – %s%s" % (t, SHOP, h) for h, t in r["prods"]]
    lines += ["", FOOTER, "", TAGS_RECIPE]
    return "\n".join(lines)


# ------------------------------------------------------------------ obrazek
def font(name, size):
    try:
        return ImageFont.truetype("fonts/%s.ttf" % name, size)
    except OSError:
        return ImageFont.load_default()


def wrap(d, text, f, max_w, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(",.–- ") + "…"
    return lines


BG_TEXT = "www.bpprimorsko.cz"
LIGHT = (200, 230, 201)


def _gradient(w, h, top, bottom):
    g = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return g.resize((w, h))


def background():
    """Zelene pozadi, pres cele sikme radky napsano www.bpprimorsko.cz."""
    bg = _gradient(W, H, DARK, GREEN).convert("RGBA")
    big = 1900
    layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font("Poppins-Bold", 132)
    tw = int(d.textlength(BG_TEXT, font=f))
    step, gap = 215, 90
    for row, y in enumerate(range(-40, big, step)):
        x = -(tw + gap) + (row % 2) * (tw + gap) // 2
        while x < big:
            d.text((x, y), BG_TEXT, font=f, fill=(255, 255, 255, 36))
            x += tw + gap
    layer = layer.rotate(14, resample=Image.BICUBIC)
    ox, oy = (big - W) // 2, (big - H) // 2
    bg.alpha_composite(layer.crop((ox, oy, ox + W, oy + H)))
    return bg.convert("RGB")


def _trim_white(im, thr=242):
    """Orizne bile okraje produktove fotky, aby byl produkt co nejvetsi."""
    g = im.convert("L").point(lambda v: 255 if v < thr else 0)
    box = g.getbbox()
    if not box:
        return im
    pad = int(0.03 * max(im.size))
    l, t, r, b = box
    return im.crop((max(0, l - pad), max(0, t - pad), min(im.width, r + pad), min(im.height, b + pad)))


def _is_packshot(im):
    """Produktova fotka = svetle (bile) okraje; fotka hotoveho jidla = ne."""
    s = im.convert("L").resize((60, 60))
    px = [s.getpixel((i, 0)) for i in range(60)] + [s.getpixel((i, 59)) for i in range(60)] + \
         [s.getpixel((0, i)) for i in range(60)] + [s.getpixel((59, i)) for i in range(60)]
    return sum(px) / len(px) > 225


def _tile(im, w, h, radius=40):
    t = Image.new("RGB", (w, h), WHITE)
    if _is_packshot(im):
        ph = ImageOps.contain(_trim_white(im), (w - 40, h - 40), Image.LANCZOS)
        t.paste(ph, ((w - ph.width) // 2, (h - ph.height) // 2))
    else:
        t = ImageOps.fit(im, (w, h), Image.LANCZOS, centering=(0.5, 0.5))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    return t, mask


def _shadow(canvas, x, y, w, h, radius=40):
    sh = Image.new("RGBA", (w + 120, h + 120), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([60, 60, 60 + w, 60 + h], radius=radius, fill=(0, 0, 0, 150))
    sh = sh.filter(ImageFilter.GaussianBlur(20))
    base = canvas.convert("RGBA")
    base.alpha_composite(sh, (x - 60, y - 60 + 14))
    return base.convert("RGB")


def render(img_url, kicker, title, sub, out="post.jpg"):
    """Novy vzhled: mohutna fotka na zelenem pozadi, v pozadi napsano www.bpprimorsko.cz, bez ceny."""
    urls = [u for u in (img_url if isinstance(img_url, list) else [img_url]) if u]
    photos = []
    for u in urls:
        try:
            photos.append(Image.open(io.BytesIO(get(u).content)).convert("RGB"))
        except Exception as e:
            log("foto nelze nacist", u, e)
    return compose(photos, kicker, title, sub, out)


def compose(photos, kicker, title, sub, out="post.jpg"):
    if not photos:
        raise RuntimeError("Prispevek nema zadnou fotku - nepublikuji prazdny obrazek")
    canvas = background()
    m, gap = 44, 16
    area_w, area_h = W - 2 * m, 920
    photos = photos[:3]
    if len(photos) == 1:
        cells = [(m, m, area_w, area_h)]
    else:
        top_h = int(area_h * 0.62)
        cells = [(m, m, area_w, top_h)]
        low_h = area_h - top_h - gap
        if len(photos) == 2:
            cells.append((m, m + top_h + gap, area_w, low_h))
        else:
            hw = (area_w - gap) // 2
            cells += [(m, m + top_h + gap, hw, low_h), (m + hw + gap, m + top_h + gap, hw, low_h)]
    for ph, (x, y, cw, ch) in zip(photos, cells):
        canvas = _shadow(canvas, x, y, cw, ch)
        tile, mask = _tile(ph, cw, ch)
        canvas.paste(tile, (x, y), mask)
    d = ImageDraw.Draw(canvas)
    fk, ft, fs = font("Poppins-Medium", 32), font("Poppins-Bold", 62), font("Poppins-Medium", 30)
    y = m + area_h + 34
    d.text((m + 8, y), kicker.upper(), font=fk, fill=LIGHT)
    y += 54
    for line in wrap(d, title, ft, W - 2 * m - 16, 2):
        d.text((m + 8, y), line, font=ft, fill=WHITE)
        y += 74
    d.text((m + 8, H - 38), sub, font=fs, fill=LIGHT, anchor="ls")
    canvas.save(out, "JPEG", quality=93)
    return out


# ------------------------------------------------------------------ publikace
def host_image(path):
    gh, repo = os.environ["GH_TOKEN"], os.environ["GITHUB_REPOSITORY"]
    h = {"Authorization": "Bearer " + gh, "Accept": "application/vnd.github+json"}
    api = "https://api.github.com/repos/" + repo
    rel = requests.get(api + "/releases/tags/posts", headers=h, timeout=30)
    if rel.status_code == 404:
        rel = requests.post(api + "/releases", headers=h, timeout=30, json={"tag_name": "posts", "name": "Obrázky příspěvků"})
    rel.raise_for_status()
    name = "post-%s.jpg" % datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    with open(path, "rb") as fh:
        up = requests.post("https://uploads.github.com/repos/%s/releases/%d/assets" % (repo, rel.json()["id"]),
                           params={"name": name}, headers=dict(h, **{"Content-Type": "image/jpeg"}), data=fh, timeout=120)
    up.raise_for_status()
    return up.json()["browser_download_url"]


def post_facebook(path, cap):
    tok = page_token()
    page = os.environ["FB_PAGE_ID"].strip()
    with open(path, "rb") as fh:
        r = requests.post("%s/%s/photos" % (GRAPH, page), data={"message": cap, "access_token": tok},
                          files={"source": fh}, timeout=120).json()
    if "id" not in r:
        raise RuntimeError("Facebook: %s" % r)
    return r.get("post_id", r["id"])


def post_instagram(url, cap):
    ig, tok = ig_id(), page_token()
    if not ig:
        log("Instagram není propojen s tokenem - přeskočen")
        return None
    cap = cap[:2150]
    r = requests.post("%s/%s/media" % (GRAPH, ig), data={"image_url": url, "caption": cap, "access_token": tok}, timeout=60).json()
    if "id" not in r:
        raise RuntimeError("Instagram container: %s" % r)
    for _ in range(12):
        s = requests.get("%s/%s" % (GRAPH, r["id"]), params={"fields": "status_code", "access_token": tok}, timeout=30).json()
        if s.get("status_code") in ("FINISHED", None):
            break
        time.sleep(5)
    p = requests.post("%s/%s/media_publish" % (GRAPH, ig), data={"creation_id": r["id"], "access_token": tok}, timeout=60).json()
    if "id" not in p:
        raise RuntimeError("Instagram publish: %s" % p)
    return p["id"]


def main():
    now = datetime.now(ZoneInfo("Europe/Prague"))
    force, dry = os.environ.get("FORCE") == "1", os.environ.get("DRY_RUN") == "1"
    if not dry and not os.environ.get("PAGE_TOKEN"):
        log("PAGE_TOKEN není nastaven - nic se nepublikuje")
        return
    if not force and now.hour != POST_HOUR:
        log("Není čas příspěvku (%d:00 Praha), teď %s" % (POST_HOUR, now.strftime("%H:%M")))
        return
    data = json.load(open(LOG)) if os.path.exists(LOG) else {"days": {}, "products": [], "recipes": []}
    day = now.strftime("%Y-%m-%d")
    if not force and day in data["days"]:
        log("Dnes už bylo publikováno")
        return
    kind = os.environ.get("KIND") or ("product" if now.toordinal() % 2 == 0 else "recipe")
    if os.environ.get("CUSTOM_CAPTION"):
        kind = "recipe"
        title = os.environ.get("CUSTOM_TITLE") or "Recept dne"
        cap = os.environ["CUSTOM_CAPTION"].replace("\\n", "\n") + "\n\n" + FOOTER + "\n\n" + TAGS_RECIPE
        render([u.strip() for u in os.environ.get("CUSTOM_IMAGES", "").split(",") if u.strip()], "Recept dne · Bulharská kuchyně", title, "www.bpprimorsko.cz/recepty")
        key = title
    elif kind == "recipe":
        r = pick_recipe(data["recipes"])
        if not r:
            data["recipes"], r = [], pick_recipe([])
        if not r:
            raise RuntimeError("Zadny recept s fotkou")
        cap = recipe_caption(r)
        render(r["imgs"], "Recept dne · " + (r["label"] or "Balkánská kuchyně"), r["name"], "www.bpprimorsko.cz/recepty")
        key = r["name"]
    else:
        p = pick_product(data["products"])
        if not p:
            data["products"], p = [], pick_product([])
        cap = product_caption(p)
        render(p["img"], "Balkánské potraviny Primorsko", p["name"], "Praha 7 – Holešovice")
        key = p["url"]
    log("Typ:", kind, "|", key)
    log(cap)
    if dry:
        log("DRY RUN - nepublikuji (obrázek je v artefaktu post-image)")
        return
    fb = post_facebook("post.jpg", cap)
    log("Facebook OK", fb)
    ig = None
    try:
        ig = post_instagram(host_image("post.jpg"), cap)
        log("Instagram OK", ig)
    except Exception as e:
        log("Instagram chyba:", e)
    data["products" if kind == "product" else "recipes"].append(key)
    data["days"][day] = {"kind": kind, "item": key, "fb": fb, "ig": ig, "at": now.isoformat()}
    json.dump(data, open(LOG, "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log("CHYBA:", e)
        sys.exit(1)
