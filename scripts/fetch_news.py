"""
Global Energy Supply Pulse - automatic news refresh.
Runs on GitHub Actions every 30 minutes. Uses only the Python standard library.
Reads every source in the dashboard's source registry, keeps relevant upstream /
storage stories, removes duplicates and writes data/live_news.json.
"""
import json, re, os, html, hashlib, datetime as dt
import urllib.request, urllib.parse
from html.parser import HTMLParser
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "live_news.json")
KEEP_DAYS = 45          # stories older than this are dropped
MAX_ITEMS = 400         # cap on stored stories
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

# id, name, url, domain hint  (same list as the dashboard's Sources pop-up; Google Alerts excluded)
SOURCES = [
("SRC-001","Royal Vopak","https://www.vopak.com/newsroom/press-and-news-releases?language_content_entity=en","Storage"),
("SRC-002","VTTI","https://www.vtti.com/news/","Storage"),
("SRC-003","Advario","https://advario.com/our-stories/","Storage"),
("SRC-004","Advario RSS feed","https://advario.com/category/news/feed/","Storage"),
("SRC-005","Exolum","https://exolum.com/en/latest-news/news/","Storage"),
("SRC-006","Stolthaven Terminals / Stolt-Nielsen","https://www.stolt-nielsen.com/news-insights/?business=stolthaven-terminals","Storage"),
("SRC-007","LBC Tank Terminals","https://www.lbctt.com/news/","Storage"),
("SRC-008","Chane","https://chane.eu/news/","Storage"),
("SRC-009","Chane Newsroom","https://newsroom.chane.eu/en/","Storage"),
("SRC-010","HES International","https://www.hesinternational.eu/en/newsroom","Storage"),
("SRC-011","DIALOG Group Berhad","https://www.dialogasia.com/news/","Storage"),
("SRC-012","Tank Storage Magazine","https://tankstorage.com/news_feed/","Storage"),
("SRC-013","Tank Storage Magazine - Search","https://tankstorage.com/news_search/","Storage"),
("SRC-014","Hydrocarbon Engineering","https://www.hydrocarbonengineering.com/tanks-terminals/","Storage"),
("SRC-015","Tanks and Terminals","https://www.tanksterminals.com/news/","Storage"),
("SRC-016","Tanks and Terminals - Oil Storage","https://www.tanksterminals.com/tag/oil-storage-news/","Storage"),
("SRC-017","Port Technology International","https://www.porttechnology.org/news/ports-and-terminals/","Storage"),
("SRC-018","Engineering News","https://www.engineeringnews.co.za/topic/liquid-bulk","Storage"),
("SRC-019","Port of Montreal","https://www.port-montreal.com/en/the-port-of-montreal/news/news","Storage"),
("SRC-020","Port of Los Angeles","https://portoflosangeles.org/news/news-release-archive","Storage"),
("SRC-021","Port of Rotterdam Authority","https://www.portofrotterdam.com/en/news-and-press-releases","Storage"),
("SRC-022","Port of Antwerp-Bruges","https://newsroom.portofantwerpbruges.com/","Storage"),
("SRC-023","JTC Singapore","https://www.jtc.gov.sg/about-jtc/news-and-stories","Storage"),
("SRC-024","Maritime and Port Authority of Singapore","https://www.mpa.gov.sg/media-centre/details","Storage"),
("SRC-025","Fujairah Oil Industry Zone","https://foiz.gov.ae/media-center/","Storage"),
("SRC-026","Transnet National Ports Authority","https://www.transnetnationalportsauthority.net/Media/Pages/Media-Releases.aspx","Storage"),
("SRC-027","US Energy Information Administration","https://www.eia.gov/petroleum/","Storage"),
("SRC-028","US EPA ECHO","https://echo.epa.gov/","Storage"),
("SRC-029","European Commission","https://ec.europa.eu/commission/presscorner/home/en","Storage"),
("SRC-030","Euronext - Vopak","https://live.euronext.com/en/listview/company-press-release/NL0009432491","Storage"),
("SRC-031","Bursa Malaysia","https://www.bursamalaysia.com/market_information/announcements/company_announcement","Storage"),
("SRC-032","Port of Fujairah","https://fujairahport.ae/media-center/","Storage"),
("SRC-033","Oil & Gas Journal","https://www.ogj.com/pipelines-transportation","Storage"),
("SRC-034","ICIS News","https://www.icis.com/explore/resources/news/","Storage"),
("UPS-001","Upstream Online","https://services.upstreamonline.com/api/feed/rss","Upstream"),
("UPS-002","Upstream Online","https://www.upstreamonline.com/latest","Upstream"),
("UPS-003","Offshore Magazine","https://www.offshore-mag.com/field-development","Upstream"),
("UPS-004","Offshore Magazine","https://www.offshore-mag.com/regional-reports","Upstream"),
("UPS-005","Journal of Petroleum Technology","https://jpt.spe.org/","Upstream"),
("UPS-006","Offshore Source","https://www.offshoresource.com/news/oil-gas","Upstream"),
("UPS-007","Equinor","https://www.equinor.com/news","Upstream"),
("UPS-008","Shell","https://www.shell.com/news-and-insights/newsroom/news-and-media-releases.html","Upstream"),
("UPS-009","bp","https://www.bp.com/en/global/corporate/news-and-insights/press-releases.html","Upstream"),
("UPS-010","TotalEnergies","https://totalenergies.com/media/news/press-releases","Upstream"),
("UPS-011","Chevron","https://www.chevron.com/newsroom","Upstream"),
("UPS-012","ExxonMobil","https://corporate.exxonmobil.com/news/news-releases","Upstream"),
("UPS-013","Eni","https://www.eni.com/en-IT/media/press-release.html","Upstream"),
("UPS-014","PETRONAS","https://www.petronas.com/media/media-releases","Upstream"),
("UPS-015","ADNOC","https://www.adnoc.ae/en/news-and-media/press-releases","Upstream"),
("UPS-016","Saudi Aramco","https://www.aramco.com/en/news-media/news","Upstream"),
("UPS-017","Petrobras","https://agenciapetrobras.com.br/en/","Upstream"),
("UPS-018","CNOOC Limited","https://www.cnoocltd.com/english/presscenter/pressreleases/","Upstream"),
("UPS-019","Woodside","https://www.woodside.com/media-centre/news-stories","Upstream"),
("UPS-020","Aker BP","https://akerbp.com/en/newsroom/","Upstream"),
("UPS-021","Norwegian Offshore Directorate","https://www.sodir.no/en/whats-new/news/","Upstream"),
("UPS-022","UK North Sea Transition Authority","https://www.nstauthority.co.uk/news-publications/news/","Upstream"),
("UPS-023","C-NLOER","https://www.cnlopb.ca/news/","Upstream"),
("UPS-024","NOPSEMA","https://www.nopsema.gov.au/news-and-media","Upstream"),
("UPS-025","India PIB - Petroleum","https://pib.gov.in/PressReleasePage.aspx?PRID=2216841&reg=6&lang=1","Upstream"),
]

# ---------- relevance and classification rules ----------
def rx(words): return re.compile(r"\b(" + "|".join(words) + r")\b", re.I)
UP = rx(["fid","final investment decision","discovery","discovers","first oil","first gas","start[s-]?up","starts production",
  "production start","fpso","offshore field","oil ?field","gas ?field","drilling","spud(?:ded)?","well","appraisal","exploration",
  "licen[cs]e round",r"block \d+","upstream","shut[- ]in","tie-?back","subsea","platform","reservoir","barrels? (?:per|a) day","b/d","boe"])
STO = rx(["terminal","tank(?:s|age)?","storage","tank farm","jetty","berth","bunkering","regasification","fsru","import terminal",
  "export terminal","strategic reserves?","stockpile","inventor(?:y|ies)","pipeline","throughput","m3","m³","cubic met(?:re|er)s"])
ENERGY = rx(["oil","crude","gas","lng","lpg","fuel","diesel","gasoline","jet","petroleum","ammonia","hydrogen","methanol",
  "biofuel","saf","hvo","chemical","condensate","naphtha","energy","hydrocarbon"])
EXCLUDE = rx(["webinar","podcast","careers?","vacanc(?:y|ies)","job","cookie","privacy","subscribe","newsletter sign",
  "award(?:s|ed)? for (?:best|excellence)","sponsorship","charity","volunteer","annual general meeting","agm","dividend",
  "share buy-?back","quarterly results","financial results","trading update","conference","exhibition","event"])
KINDS = [
  ("INCIDENT", r"fire|explosion|leak|spill|incident|blast|accident"),
  ("OUTAGE", r"outage|shut[- ]?(?:in|down)|halt|suspend|force majeure|offline|disrupt"),
  ("PIPELINE CONSTRAINT", r"pipeline (?:constraint|cut|reduc)|reduced rates"),
  ("FID", r"\bfid\b|final investment decision|sanction"),
  ("DISCOVERY", r"discover"),
  ("FIRST PRODUCTION", r"first (?:oil|gas|production|cargo)|start[s-]? ?up|starts production|begins production|production start"),
  ("COMMISSIONING", r"commission|inaugurat|opens|completes|completion|operational"),
  ("OWNERSHIP CHANGE", r"acqui|buy|sell|sale|stake|merger|takeover|divest"),
  ("EXPANSION", r"expan|new tank|construction|build|contract|award|invest|capacity"),
  ("PROJECT EXECUTION", r"drill|spud|install|hook-?up|appraisal")]
TECHS = [("LNG", r"\blng\b|liquefied natural gas|regasification|fsru|flng"),
  ("Natural gas", r"\bgas ?field|natural gas|\bgas\b(?! ?oil)|condensate"),
  ("Crude oil", r"\bcrude|\boil ?field|first oil|barrels|fpso|\bb/d\b"),
  ("Refined products", r"diesel|gasoline|petrol|jet fuel|kerosene|fuel oil|refined products|marine gas ?oil|bunker|aviation fuel|naphtha|\blpg\b"),
  ("Chemicals, ammonia & biofuels", r"ammonia|methanol|chemical|biofuel|\bsaf\b|\bhvo\b|ethanol|hydrogen|renewable fuel")]
COUNTRIES = ["Algeria","Angola","Argentina","Australia","Azerbaijan","Bahrain","Bangladesh","Belgium","Brazil","Brunei","Canada","Chile",
 "China","Colombia","Croatia","Cyprus","Denmark","Ecuador","Egypt","Estonia","Finland","France","Gabon","Germany","Ghana","Greece",
 "Guyana","India","Indonesia","Iran","Iraq","Ireland","Israel","Italy","Ivory Coast","Japan","Kazakhstan","Kenya","Kuwait","Libya",
 "Lithuania","Malaysia","Malta","Mexico","Morocco","Mozambique","Namibia","Netherlands","New Zealand","Nigeria","Norway","Oman",
 "Pakistan","Panama","Peru","Philippines","Poland","Portugal","Qatar","Romania","Russia","Saudi Arabia","Senegal","Singapore",
 "South Africa","South Korea","Spain","Sri Lanka","Suriname","Sweden","Tanzania","Thailand","Trinidad and Tobago","Tunisia","Turkey",
 "Uganda","Ukraine","United Arab Emirates","United Kingdom","United States","Venezuela","Vietnam"]
ALIASES = {"UAE":"United Arab Emirates","Fujairah":"United Arab Emirates","Abu Dhabi":"United Arab Emirates","UK":"United Kingdom",
 "North Sea":"United Kingdom","US":"United States","U.S.":"United States","USA":"United States","Gulf of Mexico":"United States",
 "Texas":"United States","Louisiana":"United States","Korea":"South Korea","Rotterdam":"Netherlands","Antwerp":"Belgium",
 "Hamburg":"Germany","Korea's":"South Korea","Vaca Muerta":"Argentina","Johor":"Malaysia","Bohai":"China"}
COMPANIES = ["Vopak","VTTI","Advario","Exolum","Stolthaven","LBC Tank Terminals","Chane","HES International","DIALOG","Evos","Oiltanking",
 "Odfjell","Koole","Equinor","Shell","bp","BP","TotalEnergies","Chevron","ExxonMobil","Eni","PETRONAS","Petronas","ADNOC","Aramco",
 "Petrobras","CNOOC","Woodside","Aker BP","ConocoPhillips","Repsol","Galp","Santos","Inpex","QatarEnergy","Sinopec","PetroChina",
 "ONGC","Pemex","Ecopetrol","YPF","Harbour Energy","Var Energi","OMV","Wintershall Dea","Tullow","Kosmos","Hess","Occidental",
 "Enbridge","Kinder Morgan","Cheniere","Venture Global","Sempra","POSCO","Adani","Indian Oil","PTTEP","Valeura","Staatsolie"]

def norm_url(u):
    p = urllib.parse.urlsplit(u.strip())
    q = "&".join(x for x in p.query.split("&") if x and not x.lower().startswith(("utm_","fbclid","gclid","ref=")))
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower().replace("www.",""), p.path.rstrip("/"), q, ""))
def norm_title(t): return re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()
def clean(s): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                                               "Accept-Language": "en-GB,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=25) as r:
        raw = r.read(3_000_000)
        cs = r.headers.get_content_charset() or "utf-8"
        return raw.decode(cs, "replace"), r.geturl()

def parse_date(s):
    if not s: return None
    s = s.strip()
    try: return parsedate_to_datetime(s).date()
    except Exception: pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z","%Y-%m-%dT%H:%M:%SZ","%Y-%m-%d","%d %B %Y","%d %b %Y","%B %d, %Y","%b %d, %Y"):
        try: return dt.datetime.strptime(s[:len(dt.datetime.now().strftime(fmt))+6].strip(), fmt).date()
        except Exception: pass
    m = re.search(r"(20\d\d)-(\d\d)-(\d\d)", s)
    if m:
        try: return dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError: pass
    return None

def date_from_url(u):
    for pat, order in ((r"/(20\d\d)/(\d{1,2})/(\d{1,2})/", "ymd"), (r"/(20\d\d)(\d\d)(\d\d)[-/_]", "ymd"),
                       (r"(20\d\d)-(\d\d)-(\d\d)", "ymd"), (r"/(\d\d)(\d\d)(20\d\d)/", "dmy")):
        m = re.search(pat, u)
        if m:
            a, b, c = (int(x) for x in m.groups())
            try: return dt.date(a, b, c) if order == "ymd" else dt.date(c, b, a)
            except ValueError: continue
    return None

def parse_feed(text):
    out = []
    try: root = ET.fromstring(text.encode("utf-8", "replace"))
    except ET.ParseError: return out
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"): continue
        def g(*names):
            for n in names:
                for c in it:
                    if c.tag.split("}")[-1] == n: return c
            return None
        t = g("title"); l = g("link"); d = g("pubDate", "published", "updated", "date")
        s = g("description", "summary", "content")
        link = (l.get("href") or l.text) if l is not None else ""
        out.append({"title": clean(t.text if t is not None else ""), "url": (link or "").strip(),
                    "date": parse_date(d.text if d is not None else ""), "summary": clean(s.text if s is not None else "")[:400]})
    return out

class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []; self.feeds = []; self._a = None; self._txt = []; self.skip = 0
    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag in ("nav", "footer", "header"): self.skip += 1
        if tag == "link" and "rss" in (a.get("type") or "") + (a.get("type") or "").replace("atom", "rss") and a.get("href"):
            self.feeds.append(a["href"])
        if tag == "a" and a.get("href"): self._a = a["href"]; self._txt = []
        if tag == "time" and self._a and a.get("datetime"): self._txt.append(" @@" + a["datetime"] + "@@ ")
    def handle_endtag(self, tag):
        if tag in ("nav", "footer", "header") and self.skip: self.skip -= 1
        if tag == "a" and self._a:
            if not self.skip: self.links.append((self._a, " ".join(self._txt)))
            self._a = None
    def handle_data(self, d):
        if self._a: self._txt.append(d)

def parse_html(text, base):
    p = LinkParser()
    try: p.feed(text)
    except Exception: pass
    host = urllib.parse.urlsplit(base).netloc.replace("www.", "")
    out, seen = [], set()
    for href, txt in p.links:
        u = urllib.parse.urljoin(base, href.strip())
        if not u.startswith("http") or host.split(".")[-2] not in urllib.parse.urlsplit(u).netloc: continue
        dm = re.search(r"@@(.+?)@@", txt); txt = clean(re.sub(r"@@.+?@@", " ", txt))
        if len(txt) < 35 or len(txt) > 260 or u in seen: continue
        path = urllib.parse.urlsplit(u).path
        if path.count("/") < 2 and len(path) < 20: continue   # skip menu-style links
        seen.add(u)
        out.append({"title": txt, "url": u, "date": parse_date(dm[1]) if dm else date_from_url(u), "summary": ""})
    return out, [urllib.parse.urljoin(base, f) for f in p.feeds]

def classify(item, dom_hint):
    text = item["title"] + " " + item["summary"]
    if EXCLUDE.search(item["title"]) or not ENERGY.search(text): return None
    up, st = bool(UP.search(text)), bool(STO.search(text))
    if not (up or st): return None
    dom = "Cross-domain" if up and st else ("Upstream" if up else "Storage")
    kind = next((k for k, p in KINDS if re.search(p, text, re.I)), "MARKET")
    techs = [t for t, p in TECHS if re.search(p, text, re.I)]
    geo = sorted({c for c in COUNTRIES if re.search(r"\b" + re.escape(c) + r"\b", text)} |
                 {v for k, v in ALIASES.items() if re.search(r"(?<![\w.])" + re.escape(k) + r"(?![\w])", text)})
    cos = sorted({c if c not in ("Petronas", "BP") else c.upper() for c in COMPANIES if re.search(r"\b" + re.escape(c) + r"\b", text)})
    return dict(item, dom=dom, kind=kind, techs=techs, geo=geo, cos=cos)

def collect(src):
    sid, name, url, dom = src
    text, final = fetch(url)
    head = text.lstrip()[:400].lower()
    if head.startswith("<?xml") or "<rss" in head or "<feed" in head:
        items = parse_feed(text)
    else:
        items, feeds = parse_html(text, final)
        for f in feeds[:1]:                      # prefer the site's own RSS feed when it advertises one
            try:
                fi = parse_feed(fetch(f)[0])
                if fi: items = fi + items
            except Exception: pass
    return [dict(i, src=sid, pubr=name, hint=dom) for i in items if i["title"] and i["url"].startswith("http")]

def main():
    now = dt.datetime.now(dt.timezone.utc); today = now.date()
    old = {"items": []}
    if os.path.exists(OUT):
        try: old = json.load(open(OUT, encoding="utf-8"))
        except Exception: pass
    items = {norm_url(i["url"]): i for i in old.get("items", [])}
    titles = {norm_title(i["head"]) for i in items.values()}
    status = []
    for src in SOURCES:
        try:
            raw = collect(src); added = 0
            for r in raw:
                c = classify(r, src[3])
                if not c: continue
                d = c["date"] or today                       # undated links: first time we saw them
                if (today - d).days > KEEP_DAYS or d > today + dt.timedelta(days=1): continue
                key, nt = norm_url(c["url"]), norm_title(c["title"])
                if key in items or nt in titles: continue
                items[key] = {"id": "A" + hashlib.md5(key.encode()).hexdigest()[:10], "pub": d.isoformat(),
                              "dated": bool(c["date"]), "head": c["title"], "sum": c["summary"], "url": c["url"],
                              "pubr": c["pubr"], "reg": c["src"], "dom": c["dom"], "kind": c["kind"], "techs": c["techs"],
                              "geo": c["geo"], "cos": c["cos"], "seen": now.isoformat(timespec="minutes")}
                titles.add(nt); added += 1
            status.append({"id": src[0], "name": src[1], "ok": True, "links": len(raw), "added": added})
        except Exception as e:
            status.append({"id": src[0], "name": src[1], "ok": False, "error": str(e)[:120]})
    keep = [i for i in items.values() if (today - dt.date.fromisoformat(i["pub"])).days <= KEEP_DAYS]
    keep.sort(key=lambda i: (i["pub"], i["seen"]), reverse=True)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"updated": now.isoformat(timespec="minutes"), "items": keep[:MAX_ITEMS], "sources": status},
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ok = sum(s["ok"] for s in status)
    print(f"Sources reachable: {ok}/{len(status)} | new stories: {sum(s.get('added',0) for s in status)} | stored: {len(keep[:MAX_ITEMS])}")
    for s in status:
        print(("OK  " if s["ok"] else "FAIL"), s["id"], s["name"], s.get("added", s.get("error", "")))

if __name__ == "__main__":
    main()
