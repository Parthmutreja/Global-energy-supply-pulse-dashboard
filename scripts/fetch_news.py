"""
Global Energy Supply Pulse - automatic news refresh.
Runs on GitHub Actions every 30 minutes. Uses only the Python standard library.
Reads every source in the dashboard's source registry, keeps relevant upstream /
storage stories, removes duplicates, opens each article to build a ~90-word summary
and writes data/live_news.json.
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
SUMMARY_WORDS = 90      # target summary length
SUMMARY_MIN = 60        # summaries shorter than this are rebuilt from the article
SUMMARY_VERSION = 2     # bump to rebuild every stored summary with new rules
SUMMARY_PER_RUN = 50    # max articles opened per run (the rest are back-filled on later runs)
SUMMARY_TRIES = 3       # give up on an article after this many failed attempts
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
UP = rx(["discovery","discovers","first oil","first gas","starts production","production start","fpso","(?:oil|gas) development",
  "offshore field","oil ?field","gas ?field","drilling","spud(?:ded)?","well","appraisal","exploration",
  "licen[cs]e round",r"block \d+","upstream","shut[- ]in","tie-?back","subsea","platform","reservoir","barrels? (?:per|a) day","b/d","boe"])
# words that say "a project milestone" but not whether it is upstream or storage; the source decides in that case
GENERIC = rx(["fid","final investment decision","sanction(?:s|ed)?","start[s-]?up","project","development"])
STO = rx(["terminal","tank(?:s|age)?","storage","tank farm","jetty","berth","bunkering","regasification","fsru","import terminal",
  "export terminal","strategic reserves?","stockpile","inventor(?:y|ies)","pipeline","throughput","m3","m³","cubic met(?:re|er)s"])
ENERGY = rx(["oil","crude","gas","lng","lpg","fuel","diesel","gasoline","jet","petroleum","ammonia","hydrogen","methanol",
  "biofuel","saf","hvo","chemical","condensate","naphtha","energy","hydrocarbon","fpso","offshore","upstream","barrels?","tankers?"])
EXCLUDE = rx(["webinar","podcast","careers?","vacanc(?:y|ies)","job","cookie","privacy","subscribe","newsletter sign",
  "award(?:s|ed)? for (?:best|excellence)","sponsorship","charity","volunteer","annual general meeting","agm","dividend",
  "share buy-?back","quarterly results","financial results","trading update","conference","exhibition","event"])
TEN = r"tender|bidding|invites? bids|call for bids|bid round|request for proposals?|\brfp\b|expressions? of interest|\beoi\b|pre-?qualification"
OPENS = r"\bopens\b(?! (?:bidding|tender|bids|talks|consultation|office|new office|call))"
KINDS = [
  ("INCIDENT", r"fire|explosion|leak|spill|incident|blast|accident"),
  ("OUTAGE", r"outage|shut[- ]?(?:in|down)|halt|suspend|force majeure|offline|disrupt"),
  ("PIPELINE CONSTRAINT", r"pipeline (?:constraint|cut|reduc)|reduced rates"),
  ("FID", r"\bfid\b|final investment decision|sanction"),
  ("DISCOVERY", r"discover"),
  ("FIRST PRODUCTION", r"first (?:oil|gas|production|cargo)|start[s-]? ?up|starts production|begins production|production start"),
  ("TENDER", TEN),
  ("COMMISSIONING", r"commission|inaugurat|" + OPENS + r"|completes|completion|operational"),
  ("OWNERSHIP CHANGE", r"acqui|buy|sell|sale|stake|merger|takeover|divest"),
  ("APPROVAL", r"approv|permit|consent|licen[cs]e (?:granted|award)"),
  ("EXPANSION", r"expan|new tank|construction|build|contract|award|invest|capacity"),
  ("PROJECT EXECUTION", r"drill|spud|install|hook-?up|appraisal"),
  ("ANNOUNCEMENT", r"plan|propos|announc|unveil|to develop|memorandum|\bmou\b")]

# ---------- project phases (milestones) ----------
STAGES = [("First production", r"first (?:oil|gas|production|cargo|lng)|starts? production|begins production|production (?:start|begins)|start[s-]? ?up|on ?stream"),
  ("Tender", TEN),
  ("Commissioning", r"commission|inaugurat|completes|completed|completion|now operational|enters? (?:commercial )?operation|" + OPENS),
  ("FID", r"\bfid\b|final investment decision|sanction"),
  ("Discovery", r"discover"),
  ("Construction", r"construction (?:start|begin|under ?way|work)|begins? construction|starts? construction|groundbreaking|breaks? ground|steel[- ]cut|keel|spud|drilling (?:start|begin)|(?:begins?|starts?) drilling|installation"),
  ("Contract award", r"contract|award|selects|\bepc\b|\bfeed\b"),
  ("Approval", r"approv|permit|consent|licen[cs]e (?:granted|award)|development plan"),
  ("Investment", r"invest"),
  ("Announced", r"plan|propos|announc|unveil|to (?:build|develop)|memorandum|\bmou\b|pre-?feed|feasibility")]
PROJ_TYPES = r"((?i:field|fields|project|terminal|fpso|development|discovery|plant|facility|pipeline|tank farm|storage hub|hub|complex|block|lng))"
PROJ_RX = re.compile(r"((?:[A-Z][\w'’&.-]*|\d+)(?:\s+(?:[A-Z][\w'’&.-]*|LNG|LPG|FPSO|oil|gas|crude|diesel|fuel|storage|and|of|de|del|do|da|\d+)){0,4})\s+" + PROJ_TYPES + r"\b")
BLOCK_RX = re.compile(r"\b(Block\s+[A-Z0-9][\w/-]*)")

TECHS = [("LNG", r"\blng\b|liquefied natural gas|regasification|fsru|flng"),
  ("Natural gas", r"\bgas ?field|natural gas|\bgas\b(?! ?oil)|condensate"),
  ("Crude oil", r"\bcrude|\boil ?field|first oil|barrels|fpso|\bb/d\b"),
  ("Refined products", r"diesel|gasoline|petrol|jet fuel|kerosene|fuel oil|refined products|marine gas ?oil|bunker|aviation fuel|naphtha|\blpg\b"),
  ("Chemicals, ammonia & biofuels", r"ammonia|methanol|chemical|biofuel|\bsaf\b|\bhvo\b|ethanol|hydrogen|renewable fuel")]
COUNTRIES = ["Algeria","Angola","Argentina","Australia","Azerbaijan","Bahrain","Bangladesh","Belgium","Brazil","Brunei","Canada","Chile",
 "China","Colombia","Croatia","Cuba","Cyprus","Denmark","Ecuador","Egypt","Estonia","Finland","France","Gabon","Germany","Ghana","Greece",
 "Guyana","India","Indonesia","Iran","Iraq","Ireland","Israel","Italy","Ivory Coast","Japan","Kazakhstan","Kenya","Kuwait","Libya",
 "Lithuania","Malaysia","Malta","Mexico","Morocco","Mozambique","Namibia","Netherlands","New Zealand","Nigeria","Norway","Oman",
 "Pakistan","Panama","Papua New Guinea","Peru","Philippines","Poland","Portugal","Qatar","Romania","Russia","Saudi Arabia","Senegal","Singapore",
 "South Africa","South Korea","Spain","Sri Lanka","Suriname","Sweden","Tanzania","Thailand","Trinidad and Tobago","Tunisia","Turkey",
 "Uganda","Ukraine","United Arab Emirates","United Kingdom","United States","Venezuela","Vietnam"]
ALIASES = {"UAE":"United Arab Emirates","Fujairah":"United Arab Emirates","Abu Dhabi":"United Arab Emirates","UK":"United Kingdom",
 "North Sea":"United Kingdom","US":"United States","U.S.":"United States","USA":"United States","Gulf of Mexico":"United States",
 "Texas":"United States","Louisiana":"United States","Korea":"South Korea","Rotterdam":"Netherlands","Antwerp":"Belgium",
 "Hamburg":"Germany","Korea's":"South Korea","Vaca Muerta":"Argentina","Johor":"Malaysia","Bohai":"China","Philippine":"Philippines",
 "Papua":"Papua New Guinea","Buzios":"Brazil","Búzios":"Brazil","Canadian":"Canada","Dutch":"Netherlands"}
COMPANIES = ["Vopak","VTTI","Advario","Exolum","Stolthaven","LBC Tank Terminals","Chane","HES International","DIALOG","Evos","Oiltanking",
 "Odfjell","Koole","Equinor","Shell","bp","BP","TotalEnergies","Chevron","ExxonMobil","Eni","PETRONAS","Petronas","ADNOC","Aramco",
 "Petrobras","CNOOC","Woodside","Aker BP","ConocoPhillips","Repsol","Galp","Santos","Inpex","QatarEnergy","Sinopec","PetroChina",
 "ONGC","Pemex","Ecopetrol","YPF","Harbour Energy","Var Energi","OMV","Wintershall Dea","Tullow","Kosmos","Hess","Occidental",
 "Enbridge","Kinder Morgan","Cheniere","Venture Global","Sempra","POSCO","Adani","Indian Oil","PTTEP","Valeura","Staatsolie","AltaGas","PNOC"]
STOP = {"New","The","Its","Major","First","Second","Final","Global","Offshore","Onshore","Oil","Gas","Crude","Energy","Storage","Expansion",
  "Equinor","Shell","BP","bp","TotalEnergies","Chevron","ExxonMobil","Exxonmobil","Eni","PETRONAS","Petronas","ADNOC","Aramco","Petrobras","CNOOC","Woodside","Vopak",
  "Takes","Approves","Starts","Begins","Signs","Awards","Completes","Commissions","Inaugurates","Announces","Reaches","Launches","Plans","Opens","Their","Former",
  "Government","Ministry","Company","Group","Limited","Ltd","Inc","Plc","FID","On","At","In","For","To","And","With","Sanctions","Wins","Secures","Selects",
  "and","oil","gas"}

def project_of(title):
    m = BLOCK_RX.search(title)
    if m: return m[1]
    best = None
    for m in PROJ_RX.finditer(title):
        words = m[1].split()
        while words and (words[0] in STOP or words[0].lower() in {w.lower() for w in COMPANIES}): words.pop(0)
        while words and words[-1] in ("and", "of", "de", "del", "do", "da"): words.pop()
        if not words or all(w in STOP or w.isdigit() for w in words): continue
        name = " ".join(words) + ("" if m[2].upper() in ("LNG", "FPSO") and words[-1] in ("LNG", "FPSO") else " " + (m[2].upper() if m[2].lower() in ("lng","fpso") else m[2].lower()))
        core = " ".join(w for w in words if w not in ("oil", "gas", "crude", "diesel", "fuel", "storage", "and", "LNG", "LPG", "FPSO"))
        if core in ALIASES or core in COUNTRIES or not core: continue      # place names alone are not projects
        if len(name) >= 6: best = best or name.strip()
    return best
def stage_of(text): return next((st for st, p in STAGES if re.search(p, text, re.I)), None)
def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

def norm_url(u):
    p = urllib.parse.urlsplit(u.strip())
    q = "&".join(x for x in p.query.split("&") if x and not x.lower().startswith(("utm_","fbclid","gclid","ref=")))
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower().replace("www.",""), p.path.rstrip("/"), q, ""))
def norm_title(t): return re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()
def clean(s): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
def words(s): return len(re.findall(r"\S+", s or ""))

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                                               "Accept-Language": "en-GB,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(3_000_000)
        cs = r.headers.get_content_charset() or "utf-8"
        return raw.decode(cs, "replace"), r.geturl()

MON = ["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"]
MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
TEXT_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + MONTHS + r")[a-z]*\.?,?\s+(20\d\d)\b|\b(" + MONTHS + r")[a-z]*\.?\s+(\d{1,2}),?\s+(20\d\d)\b", re.I)
def text_date(s):
    m = TEXT_DATE.search(s or "")
    if not m: return None
    d, mo, y = (m[1], m[2], m[3]) if m[1] else (m[5], m[4], m[6])
    try: return dt.date(int(y), MON.index(mo[:3].lower()) + 1, int(d))
    except ValueError: return None

def parse_date(s):
    if not s: return None
    s = s.strip()
    try: return parsedate_to_datetime(s).date()
    except Exception: pass
    m = re.search(r"(20\d\d)-(\d\d)-(\d\d)", s)
    if m:
        try: return dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError: pass
    return text_date(s)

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
        s = g("encoded", "content", "description", "summary")
        link = (l.get("href") or l.text) if l is not None else ""
        out.append({"title": clean(t.text if t is not None else ""), "url": (link or "").strip(),
                    "date": parse_date(d.text if d is not None else ""), "summary": clean(s.text if s is not None else "")[:3000]})
    return out

class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []; self.feeds = []; self._a = None; self._txt = []; self.skip = 0
    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag in ("nav", "footer", "header"): self.skip += 1
        if tag == "link" and "rss" in (a.get("type") or "").replace("atom", "rss") and a.get("href"):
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

# link text on listing pages often carries a date and a "Find out more"-type button label: separate them from the headline
TAIL = re.compile(r"\s*(?:find out more|read more|learn more|more info|continue reading|read the full (?:story|article)|view more|discover more)\s*[›»>→]?\s*$", re.I)
def split_headline(txt):
    txt = TAIL.sub("", txt).strip(); d = None
    m = TEXT_DATE.search(txt)
    if m and (m.start() > len(txt) * 0.5 or m.start() == 0):      # date at the start or end of the link text
        d = text_date(m[0]); txt = (txt[:m.start()] + " " + txt[m.end():]).strip(" -–|·,")
    return TAIL.sub("", txt).strip(), d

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
        title, td = split_headline(txt)
        if len(title) < 35 or len(title) > 260 or u in seen: continue
        path = urllib.parse.urlsplit(u).path
        if path.count("/") < 2 and len(path) < 20: continue   # skip menu-style links
        seen.add(u)
        out.append({"title": title, "url": u, "date": (parse_date(dm[1]) if dm else None) or td or date_from_url(u), "summary": ""})
    return out, [urllib.parse.urljoin(base, f) for f in p.feeds]

# ---------- article summary (~90 words): article description + opening paragraphs, cut at a sentence end ----------
class ArticleParser(HTMLParser):
    SKIP = {"script", "style", "nav", "footer", "header", "aside", "form", "noscript", "figcaption", "button", "figure"}
    def __init__(self):
        super().__init__(); self.meta = {}; self.paras = []; self._p = None; self.skip = 0; self.ld = []; self._ld = None; self.times = []
    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "meta":
            k = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if k and a.get("content"): self.meta.setdefault(k, a["content"])
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json": self._ld = []
        if tag == "time" and a.get("datetime"): self.times.append(a["datetime"])
        if tag in self.SKIP: self.skip += 1
        if tag in ("p", "li") and not self.skip and self._p is None: self._p = []
        if tag == "br" and self._p is not None: self._p.append(" ")
    def handle_endtag(self, tag):
        if tag == "script" and self._ld is not None: self.ld.append("".join(self._ld)); self._ld = None
        if tag in self.SKIP and self.skip: self.skip -= 1
        if tag in ("p", "li") and self._p is not None:
            t = clean(" ".join(self._p)); self._p = None
            if t: self.paras.append(t)
    def handle_data(self, d):
        if self._ld is not None: self._ld.append(d)
        if self._p is not None: self._p.append(d)

BOILER = re.compile(r"cookie|javascript|subscribe|sign up|log ?in\b|register|all rights reserved|©|privacy|newsletter|share this|follow us|"
                    r"click here|image:|photo:|credit:|read more|related articles?|advertis|terms of use|download the|contact us|"
                    r"you (?:have|need|must)|this article|premium|paywall|already a (?:member|subscriber)", re.I)
SENT = re.compile(r"(?<=[.!?])[\"”’)]?\s+(?=[A-Z0-9“\"(])")

def to_words(parts, target=SUMMARY_WORDS):
    """Join text pieces sentence by sentence until ~target words; never cut mid-sentence unless one sentence is very long."""
    out, n, seen = [], 0, set()
    for part in parts:
        for s in SENT.split(part):
            s = s.strip(); key = norm_title(s)[:80]
            if len(s) < 25 or key in seen or BOILER.search(s): continue
            seen.add(key); w = words(s)
            if n and n + w > target + 20: return " ".join(out)
            out.append(s); n += w
            if n >= target - 10: return " ".join(out)
    text = " ".join(out)
    if n > target + 30: text = " ".join(text.split()[:target]).rstrip(",;:") + "…"
    return text

def summarise(url, headline):
    text, _ = fetch(url, timeout=12)
    p = ArticleParser()
    try: p.feed(text)
    except Exception: pass
    desc = ""
    for k in ("og:description", "description", "twitter:description"):
        v = clean(p.meta.get(k, ""))
        if len(v) >= 60 and norm_title(v) != norm_title(headline) and not BOILER.search(v[:60]): desc = v; break
    body = [x for x in p.paras if words(x) >= 12 and not BOILER.search(x[:120]) and norm_title(x) != norm_title(headline)]
    if not body:                                     # some sites keep the article text only in structured data
        for block in p.ld:
            m = re.search(r'"articleBody"\s*:\s*"((?:[^"\\]|\\.)+)"', block)
            if m: body = [clean(m[1].encode().decode("unicode_escape", "ignore"))]; break
    summary = to_words(body) if sum(words(x) for x in body) >= 70 else to_words(([desc] if desc else []) + body)
    pub = None
    for k in ("article:published_time", "datepublished", "date", "dc.date", "og:published_time", "publish-date", "pubdate"):
        pub = pub or parse_date(p.meta.get(k, ""))
    for block in p.ld:
        if not pub:
            m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', block); pub = parse_date(m[1]) if m else None
    if not pub and p.times: pub = parse_date(p.times[0])
    return summary, pub

def classify(item, dom_hint):
    text = item["title"] + " " + item["summary"]
    if EXCLUDE.search(item["title"]) or not ENERGY.search(text): return None
    up, st = bool(UP.search(text)), bool(STO.search(text))
    if not (up or st):
        if not GENERIC.search(text): return None
        up, st = dom_hint == "Upstream", dom_hint == "Storage"
    dom = "Cross-domain" if up and st else ("Upstream" if up else "Storage")
    kind = next((k for k, p in KINDS if re.search(p, text, re.I)), "MARKET")
    techs = [t for t, p in TECHS if re.search(p, text, re.I)]
    geo = sorted({c for c in COUNTRIES if re.search(r"\b" + re.escape(c) + r"\b", text)} |
                 {v for k, v in ALIASES.items() if re.search(r"(?<![\w.])" + re.escape(k) + r"(?![\w])", text)})
    cos = sorted({c if c not in ("Petronas", "BP") else c.upper() for c in COMPANIES if re.search(r"\b" + re.escape(c) + r"\b", text)})
    proj = project_of(item["title"])
    return dict(item, dom=dom, kind=kind, techs=techs, geo=geo, cos=cos, project=proj, stage=stage_of(text) if proj else None)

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

def add_milestone(projects, it):
    """Add a phase to the project's timeline. One milestone per phase; the earliest report of each phase is kept."""
    pid = slug(it["project"])
    p = projects.setdefault(pid, {"id": pid, "name": it["project"], "geo": [], "cos": [], "techs": [], "dom": it["dom"], "ms": []})
    p["cos"] = sorted(set(p["cos"]) | set(it["cos"])); p["geo"] = sorted(set(p["geo"]) | set(it["geo"]))
    p["techs"] = [t for t in dict.fromkeys(p["techs"] + it["techs"])]
    if p["dom"] != it["dom"]: p["dom"] = "Cross-domain"
    same = [m for m in p["ms"] if m["st"] == it["stage"]]
    if same:
        if it["pub"] < same[0]["d"]: same[0].update(d=it["pub"], t=it["head"], url=it["url"], pubr=it["pubr"], item=it["id"])
        return
    p["ms"].append({"d": it["pub"], "st": it["stage"], "t": it["head"], "x": it.get("sum", ""), "url": it["url"], "pubr": it["pubr"], "item": it["id"]})
    p["ms"].sort(key=lambda m: m["d"])

def enrich(items, projects, today):
    """Open articles whose summary is missing or too short; build a ~90-word summary and pick up the article's own date."""
    for i in items.values():
        if i.get("sv", 0) < SUMMARY_VERSION and words(i.get("sum", "")) < SUMMARY_MIN: i["tries"] = 0; i["sv"] = SUMMARY_VERSION
        if "sv" not in i: i["sv"] = SUMMARY_VERSION
    todo = [i for i in items.values() if words(i.get("sum", "")) < SUMMARY_MIN and i.get("tries", 0) < SUMMARY_TRIES]
    todo.sort(key=lambda i: i["pub"], reverse=True)
    done = 0
    for it in todo[:SUMMARY_PER_RUN]:
        try:
            s, pub = summarise(it["url"], it["head"])
            if s and words(s) > words(it.get("sum", "")):
                it["sum"] = s; done += 1
            if pub and not it.get("dated") and pub <= today: it["pub"] = pub.isoformat(); it["dated"] = True
            it["tries"] = SUMMARY_TRIES if words(it.get("sum", "")) >= SUMMARY_MIN else it.get("tries", 0) + 1
        except Exception:
            it["tries"] = it.get("tries", 0) + 1
        for p in projects.values():               # keep milestone text and dates in step with the article
            for m in p["ms"]:
                if m.get("item") == it["id"]:
                    if it.get("sum"): m["x"] = it["sum"]
                    m["d"] = it["pub"]
            p["ms"].sort(key=lambda m: m["d"])
    return done, len(todo)

def main():
    now = dt.datetime.now(dt.timezone.utc); today = now.date()
    old = {"items": []}
    if os.path.exists(OUT):
        try: old = json.load(open(OUT, encoding="utf-8"))
        except Exception: pass
    items = {norm_url(i["url"]): i for i in old.get("items", [])}
    projects = {p["id"]: p for p in old.get("projects", [])}   # project timelines are kept permanently
    for i in items.values():                                    # tidy headlines stored by earlier versions
        h, d = split_headline(i["head"])
        if h != i["head"] and len(h) >= 35:
            i["head"] = h
            if d and not i.get("dated"): i["pub"] = d.isoformat(); i["dated"] = True
    titles = {norm_title(i["head"]) for i in items.values()}
    status = []
    for src in SOURCES:
        try:
            raw = collect(src); added = 0
            for r in raw:
                c = classify(r, src[3])
                if not c: continue
                d = c["date"] or today                       # undated links: first time we saw them (corrected from the article page later)
                if (today - d).days > KEEP_DAYS or d > today + dt.timedelta(days=1): continue
                key, nt = norm_url(c["url"]), norm_title(c["title"])
                if key in items or nt in titles: continue
                items[key] = {"id": "A" + hashlib.md5(key.encode()).hexdigest()[:10], "pub": d.isoformat(),
                              "dated": bool(c["date"]), "head": c["title"], "sum": to_words([c["summary"]]) if c["summary"] else "",
                              "url": c["url"], "pubr": c["pubr"], "reg": c["src"], "dom": c["dom"], "kind": c["kind"], "techs": c["techs"],
                              "geo": c["geo"], "cos": c["cos"], "project": c["project"], "stage": c["stage"], "sv": SUMMARY_VERSION,
                              "seen": now.isoformat(timespec="minutes")}
                titles.add(nt); added += 1
                if c["project"] and c["stage"]: add_milestone(projects, items[key])
            status.append({"id": src[0], "name": src[1], "ok": True, "links": len(raw), "added": added})
        except Exception as e:
            status.append({"id": src[0], "name": src[1], "ok": False, "error": str(e)[:120]})
    summ, pending = enrich(items, projects, today)
    hints = {x[0]: x[3] for x in SOURCES}
    for i in items.values():          # re-apply the latest rules to stored stories (summaries also sharpen the result)
        c = classify({"title": i["head"], "summary": i.get("sum", ""), "url": i["url"], "date": None}, hints.get(i.get("reg"), "Storage"))
        if c: i.update(dom=c["dom"], kind=c["kind"], techs=c["techs"], geo=c["geo"], cos=c["cos"])
    keep = [i for i in items.values() if (today - dt.date.fromisoformat(i["pub"])).days <= KEEP_DAYS]
    keep.sort(key=lambda i: (i["pub"], i["seen"]), reverse=True)
    plist = sorted(projects.values(), key=lambda p: max(m["d"] for m in p["ms"]), reverse=True)[:500]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"updated": now.isoformat(timespec="minutes"), "items": keep[:MAX_ITEMS], "projects": plist, "sources": status},
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ok = sum(s["ok"] for s in status)
    short = sum(1 for i in keep if words(i.get("sum", "")) < SUMMARY_MIN)
    print(f"Sources reachable: {ok}/{len(status)} | new stories: {sum(s.get('added',0) for s in status)} | stored: {len(keep[:MAX_ITEMS])}")
    print(f"Summaries built this run: {summ} | stories still without a full summary: {short} (queued before run: {pending})")
    for s in status:
        print(("OK  " if s["ok"] else "FAIL"), s["id"], s["name"], s.get("added", s.get("error", "")))

if __name__ == "__main__":
    main()
