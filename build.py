"""
학생용 과목 페이지 생성기

  python3 build.py

- index.html 의 DATA 를 읽어서, 수업 과정·세미나의 과목마다
  c/<id>-<key>.html 학생용 페이지를 만듭니다.
- key 가 없는 과목에는 무작위 key 를 만들어 index.html 에 적어 둡니다.
- 학생 페이지에는 그 과목 내용만 들어가고, 허브나 다른 과목으로 가는 링크는 없습니다.
"""
import html, json, os, re, secrets, string, subprocess, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
HUB = os.path.join(ROOT, "index.html")
OUT = os.path.join(ROOT, "c")
STUDENT_CATS = {"course", "seminar"}

src = open(HUB, encoding="utf-8").read()

# 1) key 없는 과목에 key 부여 (index.html 에 기록)
def add_keys(text):
    def rep(m):
        line = m.group(0)
        if "key:" in line or "ppt:" in line:
            return line
        k = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(5))
        return line.replace(f'{{ id:"{m.group(1)}", ', f'{{ id:"{m.group(1)}", key:"{k}", ', 1)
    return re.sub(r'^\s*\{ id:"([\w-]+)", (?!title:"[^"]*", desc:"[^"]*", icon:)[^\n]*$', rep, text, flags=re.M)

block_start = src.index("const DATA = [")
block_end = src.index("];", block_start) + 2
block = src[block_start:block_end]
cat_ids = re.findall(r'\{ id:"([\w-]+)", title:"[^"]*", desc:"[^"]*", icon:', block)
new_block = add_keys(block)
# 카테고리 줄에는 key 가 붙지 않도록 되돌림
for cid in cat_ids:
    new_block = re.sub(rf'\{{ id:"{cid}", key:"\w+", ', f'{{ id:"{cid}", ', new_block)
if new_block != block:
    src = src[:block_start] + new_block + src[block_end:]
    open(HUB, "w", encoding="utf-8").write(src)

# 2) DATA 를 JSON 으로 꺼내기 (node 사용)
js = new_block + "\nprocess.stdout.write(JSON.stringify(DATA));"
data = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)

# 2-1) 별도 번호 항목(Maya) — 허브에는 암호화해서 넣고, 학생 페이지는 평소처럼 만든다
#   평문 원본: maya.local.json (git에 올리지 않음)
#   MAYA_PASS=번호 python3 build.py  → 원본(없으면 index.html 암호문을 풀어서)으로 페이지 생성 + 암호문 갱신
#   번호 없이 실행하면 Maya 페이지는 건드리지 않고 그대로 둔다
import base64
MAYA_LOCAL = os.path.join(ROOT, "maya.local.json")
maya = None
mpw = os.environ.get("MAYA_PASS")
em = re.search(r'const EXTRA = "([^"]*)";', src)
if mpw:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    kdf = lambda salt: PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=300000).derive(mpw.encode())
    b64 = lambda b: base64.b64encode(b).decode()
    old_txt = None
    if em and em.group(1):
        s_, i_, c_ = [base64.b64decode(x) for x in em.group(1).split(".")]
        try: old_txt = AESGCM(kdf(s_)).decrypt(i_, c_, None).decode()
        except Exception: sys.exit("MAYA_PASS 번호가 맞지 않습니다")
    if os.path.exists(MAYA_LOCAL):
        maya = json.load(open(MAYA_LOCAL, encoding="utf-8"))
    elif old_txt:
        maya = json.loads(old_txt)
    if maya is not None:
        for it in maya:
            if it.get("overlay"):  # 공개 과목에 강사용만 덧붙이는 항목 (예: prompt)
                if not it.get("tkey"): it["tkey"] = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(8))
                continue
            if not it.get("key"): it["key"] = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(5))
            if not it.get("tkey"): it["tkey"] = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(8))
            for q in it.get("projects", []):  # 강사용 원본(tNN.html)이 있는 프로젝트 표시
                q.pop("t", None)
                if it.get("content") and q.get("doc") and os.path.exists(os.path.join(ROOT, "content", it["content"], "t" + q["doc"] + ".html")): q["t"] = True
        json.dump(maya, open(MAYA_LOCAL, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        txt = json.dumps(maya, ensure_ascii=False, separators=(",", ":"))
        if txt != old_txt:
            salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
            enc = ".".join(b64(x) for x in (salt, iv, AESGCM(kdf(salt)).encrypt(iv, txt.encode(), None)))
            src = re.sub(r'const EXTRA = "[^"]*";', f'const EXTRA = "{enc}";', src, count=1)
            open(HUB, "w", encoding="utf-8").write(src)
        course_items = next(c for c in data if c["id"] == "course")["items"]
        for ov in [m for m in maya if m.get("overlay")]:
            tgt = next((x for x in course_items if x["id"] == ov["id"]), None)
            if tgt and tgt.get("content"):
                tgt["tkey"] = ov["tkey"]
                ov["t"] = [q["doc"] for q in tgt.get("projects", []) if q.get("doc") and os.path.exists(os.path.join(ROOT, "content", tgt["content"], "t" + q["doc"] + ".html"))]
                for q in tgt.get("projects", []): q.pop("t", None); q.update({"t": True} if q.get("doc") in ov["t"] else {})
        json.dump(maya, open(MAYA_LOCAL, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        txt2 = json.dumps(maya, ensure_ascii=False, separators=(",", ":"))
        if txt2 != txt:
            salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
            enc = ".".join(b64(x) for x in (salt, iv, AESGCM(kdf(salt)).encrypt(iv, txt2.encode(), None)))
            src = re.sub(r'const EXTRA = "[^"]*";', f'const EXTRA = "{enc}";', src, count=1)
            open(HUB, "w", encoding="utf-8").write(src)
        course_items.extend([m for m in maya if not m.get("overlay")])

# 2-2) 강사용 원본(content/<id>/tNN.html)은 git에 올리지 않고, 암호문(tNN.enc)만 올린다
#   번호가 있으면: tNN.html → tNN.enc 갱신, tNN.html이 없으면 tNN.enc를 풀어 만든다
def tenc(text):
    salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
    return ".".join(b64(x) for x in (salt, iv, AESGCM(kdf(salt)).encrypt(iv, text.encode(), None)))
def tdec(blob):
    s_, i_, c_ = [base64.b64decode(x) for x in blob.strip().split(".")]
    return AESGCM(kdf(s_)).decrypt(i_, c_, None).decode()
if mpw:
    cbase = os.path.join(ROOT, "content")
    for cd in os.listdir(cbase):
        d = os.path.join(cbase, cd)
        if not os.path.isdir(d): continue
        for f in os.listdir(d):
            m = re.fullmatch(r"t(\w+)\.enc", f)
            if m and not os.path.exists(os.path.join(d, f"t{m.group(1)}.html")):
                open(os.path.join(d, f"t{m.group(1)}.html"), "w", encoding="utf-8").write(tdec(open(os.path.join(d, f)).read()))
        for f in os.listdir(d):
            m = re.fullmatch(r"t(\d\w*)\.html", f)
            if not m: continue
            plain = open(os.path.join(d, f), encoding="utf-8").read(); ep = os.path.join(d, f"t{m.group(1)}.enc")
            try: same = os.path.exists(ep) and tdec(open(ep).read()) == plain
            except Exception: same = False
            if not same: open(ep, "w").write(tenc(plain))

css = src[src.index("<style>") + 7: src.index("</style>")]
fonts = "\n".join(re.findall(r'<link rel="stylesheet"[^>]*>', src))
e = lambda t: html.escape(str(t or ""), quote=True)

PAGE_CSS = """
  .stu header{margin-bottom:40px}
  a.pcard{cursor:pointer}
  a.pcard .ps{color:var(--sub)}
  .notice{color:var(--sub);font-size:14px;padding:32px;border:1px dashed var(--line);border-radius:8px;text-align:center}
"""

TBAR_CSS = """
  .tcrumb{display:none} .tcrumb.on{display:flex} .tcrumb.on~.back,.tcrumb.on~.back+br{display:none}
"""
def tbar(parts):
    # 허브에서 번호를 입력한 브라우저에서만 보이는 강사용 경로 (홈 / 수업 과정 / 과목)
    html_ = " ".join((f'<a href="{h}">{e(t)}</a> <span>/</span>' if h else f"<b>{e(t)}</b>") for t, h in parts)
    return (f'<nav class="crumb tcrumb" id="tbar">{html_}</nav>'
            '<script>try{if(sessionStorage.getItem("hub-ok")==="1")document.getElementById("tbar").classList.add("on")}catch(e){}</script>')

def seqno(projs, i):  # i: 1부터. 02b처럼 끝에 글자가 붙은 덧붙임 차시는 번호를 차지하지 않음
    return i - sum(1 for q in projs[:i-1] if re.fullmatch(r"\d+[a-z]", str(q.get("doc", ""))))

def page(cat, it):
    where = " · ".join(x for x in ["SBS아카데미컴퓨터AIX학원"] if x)
    title = e(it["title"])
    cards = []
    for i, p in enumerate(it.get("projects") or [], 1):
        no = f"{seqno(it.get('projects') or [], i):02d}"
        if p.get("student"):
            cards.append(f'<a class="pcard" href="{e(p["student"])}" target="_blank" rel="noopener"><span class="pno">{no}</span>'
                         f'<h3>{e(p["title"])}</h3>{f"""<span class="ps" style="margin-top:0">{e(p.get("desc"))}</span>""" if p.get("desc") else ""}'
                         f'<span class="ps">열기 ↗</span></a>')
        else:
            cards.append(f'<div class="pcard ready"><span class="pno">{no}</span><h3>{e(p["title"])}</h3><span class="ps">준비 중</span></div>')
    body = f'<div class="pgrid">{"".join(cards)}</div>' if cards else '<div class="notice">수업 자료가 곧 올라옵니다.</div>'
    foot = " · ".join(x for x in ["SBS아카데미컴퓨터AIX학원", it["title"], it.get("subtitle")] if x)
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{e(it["title"])} · 이주형 클래스</title>
{fonts}
<style>{css}{PAGE_CSS}{TBAR_CSS}</style>
</head>
<body class="stu">
<div class="wrap">
  <header>
    {tbar([("홈","../index.html#/"),(cat["title"],"../index.html#/"+cat["id"]),(it["title"],None)])}
    <span class="d-eyebrow">{e(where)}</span>
    <h1 class="d-title">{title}</h1>
    {f'<p class="lead d-lead">{e(it["subtitle"])}</p>' if it.get("subtitle") else ""}
    {f'<p class="lead d-lead">{e(it["desc"])}</p>' if it.get("desc") else ""}
  </header>
  <main>
    <h2 class="d-sec">수업 자료</h2>
    {body}
    <div class="d-foot">{e(foot)}</div>
  </main>
</div>
</body>
</html>
"""


CONTENT_CSS = """
  .meta-row{display:flex;flex-wrap:wrap;gap:6px 22px;margin-top:18px;font-size:13px;color:var(--sub)}
  .meta-row span::before{content:"";display:inline-block;width:4px;height:4px;border-radius:50%;background:var(--faint);margin:0 8px 2px 0;vertical-align:middle}
  .phase{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0 0;font-size:12px;color:var(--sub)}
  .phase span{border:1px solid var(--line);border-radius:999px;padding:3px 12px}
  .doc{font-size:15px;line-height:1.8;word-break:keep-all}
  .doc p{margin:0 0 1em} .doc ul{margin:0 0 1em;padding-left:1.2em} .doc li{margin-bottom:.4em}
  .doc b,.doc strong{color:var(--ink);font-weight:600}
  .doc code{font-family:ui-monospace,Menlo,monospace;font-size:.86em;background:var(--panel);border:1px solid var(--line);border-radius:4px;padding:.1em .4em}
  .hub-section{margin:56px 0 0}
  .hub-section-head{margin-bottom:16px}
  .hub-section-head h2{font-family:"Noto Serif KR",serif;font-size:20px;font-weight:500;margin:0}
  .hub-section-head p{margin:6px 0 0;color:var(--sub);font-size:14px}
  .table-scroll{overflow-x:auto;margin:14px 0;border:1px solid var(--line);border-radius:8px}
  .doc table{border-collapse:collapse;width:100%;min-width:520px;font-size:14px}
  .doc th,.doc td{text-align:left;padding:10px 14px;border-bottom:1px solid var(--line);vertical-align:top}
  .doc th{background:var(--panel);font-weight:600;color:var(--sub);font-size:13px;white-space:nowrap}
  .doc tbody tr:last-child td{border-bottom:none}
  .doc .ok{color:var(--c-live);font-weight:600}
  .callout{border:1px solid var(--line);border-left:2px solid var(--sub);background:var(--panel);border-radius:6px;padding:14px 18px;margin:16px 0;font-size:14px}
  .callout p:last-child{margin-bottom:0}
  .callout-label{font-weight:600;margin-bottom:6px}
  .callout--tip{border-left-color:var(--c-done)} .callout--tip .callout-label{color:var(--c-done)}
  .callout--warning{border-left-color:#d08a7c}
  .goal{font-size:15px;color:var(--sub);max-width:640px;line-height:1.75;margin:14px 0 0}
  .tags{display:flex;flex-wrap:wrap;gap:6px;margin-top:16px}
  .tags .tag{font-size:12px;padding:3px 10px;border-radius:999px;border:1px solid var(--line);color:var(--sub)}
  .tags .tag.time{color:var(--c-wip);border-color:color-mix(in srgb,var(--c-wip) 40%,transparent)}
  .doc h4{font-size:13px;font-weight:600;letter-spacing:.08em;color:var(--faint);margin:0 0 10px}
  .practice-card{border:1px solid var(--line);border-left:3px solid var(--c-wip);border-radius:8px;background:var(--panel);padding:18px 20px;margin:16px 0}
  .practice-title{font-weight:600;font-size:15px;margin:0 0 8px;color:var(--c-wip)}
  .practice-card>p{margin:0;font-size:14px;color:var(--sub)}
  .practice-prep{border-top:1px solid var(--line);margin-top:14px;padding-top:12px;font-size:13px}
  .practice-prep .prep-label{font-weight:600;margin-bottom:4px;color:var(--sub)}
  .practice-prep ul{list-style:none;padding:0;margin:0} .practice-prep li{margin:0 0 .2em}
  .practice-prep .meta{display:inline;color:var(--faint);border:0;padding:0;margin:0;font-size:inherit}
  .adjust,.out{border-radius:6px;padding:12px 16px;margin:14px 0;font-size:14px;color:var(--sub)}
  .adjust{border:1px dashed var(--line)}
  .out{background:var(--panel);border:1px solid var(--line)}
  .doc .timeline{list-style:none;margin:20px 0 8px;padding:0 0 0 26px;position:relative}
  .timeline::before{content:"";position:absolute;left:5px;top:8px;bottom:8px;width:1px;background:var(--line)}
  .doc .timeline li{position:relative;margin:0 0 30px}
  .timeline li:last-child{margin-bottom:0}
  .timeline li::before{content:"";position:absolute;left:-26px;top:5px;width:11px;height:11px;border-radius:50%;background:var(--c-wip);box-shadow:0 0 0 4px var(--bg,#fff)}
  .tl-year{display:block;font-family:ui-monospace,Menlo,monospace;font-size:13px;font-weight:600;color:var(--c-wip);letter-spacing:.02em}
  .tl-title{display:block;font-weight:600;color:var(--ink);font-size:15.5px;margin:6px 0 6px}
  .timeline p{margin:0;color:var(--sub);font-size:14.5px}
  .concept-grid{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,6fr);gap:28px;align-items:center;margin:20px 0 28px}
  .concept-list{display:flex;flex-direction:column;gap:8px}
  .concept-card{border:1px solid var(--line);border-radius:8px;background:var(--panel);padding:10px 14px}
  .concept-card:last-child{border-color:color-mix(in srgb,var(--c-wip) 45%,var(--line))}
  .cc-name{font-weight:600;color:var(--ink);font-size:15px}
  .concept-card:last-child .cc-name{color:var(--c-wip)}
  .cc-name small{font-weight:400;color:var(--faint);font-size:12px;margin-left:4px}
  .concept-card p{margin:3px 0 4px;font-size:13.5px;color:var(--sub);line-height:1.6}
  .cc-ex{font-size:12.5px;color:var(--faint)}
  @media (max-width:720px){.concept-grid{grid-template-columns:1fr}.concept-grid figure{max-width:360px;margin:0 auto}}
  .doc ol.steps{margin:12px 0 0;padding-left:1.3em;font-size:14px;color:var(--sub)}
  .doc ol.steps li{margin-bottom:.55em}
  .doc ol.steps b{color:var(--ink)}
  .sec-nav{display:flex;flex-wrap:nowrap;overflow-x:auto;gap:6px;margin:22px 0 8px;padding-bottom:6px;scrollbar-width:thin;scrollbar-color:var(--line) transparent}
  .sec-nav a{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--sub);text-decoration:none;border:1px solid var(--line);border-radius:999px;padding:4px 10px 4px 4px;background:var(--panel);white-space:nowrap;flex-shrink:0}
  .sec-nav a:hover{color:var(--ink);border-color:var(--sub)}
  .sec-nav a span{display:inline-grid;place-items:center;width:18px;height:18px;border-radius:50%;font-size:11px;font-weight:600;color:var(--c-wip);border:1px solid color-mix(in srgb,var(--c-wip) 50%,transparent)}
  .doc h2.sec-head{display:flex;align-items:center;gap:12px;font-family:"Noto Serif KR",serif;font-size:21px;font-weight:500;color:var(--ink);margin:64px 0 16px;padding-top:20px;border-top:1px solid var(--line);scroll-margin-top:20px}
  .doc .sec-nav + h2.sec-head{border-top:0;padding-top:0;margin-top:44px}
  .sec-num{display:inline-grid;place-items:center;flex:none;width:30px;height:30px;border-radius:6px;font-family:ui-monospace,Menlo,monospace;font-size:14px;font-weight:600;color:var(--c-wip);border:1px solid color-mix(in srgb,var(--c-wip) 55%,transparent);background:color-mix(in srgb,var(--c-wip) 10%,transparent)}
  .dl-btn{display:inline-flex;align-items:center;gap:6px;margin-left:8px;font-size:12.5px;font-weight:600;color:var(--c-wip);text-decoration:none;border:1px solid color-mix(in srgb,var(--c-wip) 55%,transparent);border-radius:6px;padding:3px 10px;vertical-align:middle}
  .dl-btn::before{content:"↓"}
  .dl-btn:hover{background:color-mix(in srgb,var(--c-wip) 14%,transparent)}
  .files-btn{display:inline-flex;align-items:center;gap:10px;margin-top:22px;font-size:14px;font-weight:600;color:var(--c-wip);text-decoration:none;border:1px solid color-mix(in srgb,var(--c-wip) 55%,transparent);border-radius:8px;padding:9px 16px;background:color-mix(in srgb,var(--c-wip) 8%,transparent)}
  .files-btn:hover{background:color-mix(in srgb,var(--c-wip) 16%,transparent)}
  .prep-bar{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;margin:14px 0 16px;padding:11px 16px;border:1px solid var(--line);border-radius:10px;background:color-mix(in srgb,var(--panel) 70%,transparent);font-size:14px}
  .pb-label{display:inline-flex;align-items:center;gap:7px;font-size:13.5px;color:var(--sub);margin-right:2px}
  .pb-label::before{content:"";width:15px;height:15px;background:var(--sub);-webkit-mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48'/%3E%3C/svg%3E") center/contain no-repeat;mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48'/%3E%3C/svg%3E") center/contain no-repeat}
  .pb-label::after{content:":";margin-left:-3px}
  .pb-item{display:inline-flex;align-items:baseline;gap:6px}
  .pb-num{color:var(--ink);font-weight:600}
  .pb-item b{color:var(--ink);font-weight:600}
  .pb-item small{color:var(--faint);font-size:12px}
  .pb-sep{color:var(--faint)}
  .doc .hl,.doc b.hl,.doc code.hl{color:var(--c-wip)}
  .doc code.hl{border-color:color-mix(in srgb,var(--c-wip) 40%,transparent)}
  .doc ol.num-steps{list-style:none;counter-reset:ns;margin:8px 0 12px;padding:0}
  .doc ol.num-steps>li{counter-increment:ns;position:relative;padding:6px 0 6px 52px;font-size:14.5px;color:var(--sub);line-height:1.7}
  .doc ol.num-steps>li::before{content:counter(ns,decimal-leading-zero);position:absolute;left:0;top:6px;width:30px;padding-right:10px;border-right:1px solid var(--line);font-family:ui-monospace,Menlo,monospace;font-size:12.5px;line-height:1.95;color:var(--faint);text-align:left}
  .doc ol.num-steps b{color:var(--ink)}
  .doc ol.sub-steps{list-style:none;counter-reset:ss;margin:8px 0 6px;padding:0}
  .doc ol.sub-steps li{counter-increment:ss;position:relative;padding:3px 0 3px 26px;font-size:14px}
  .doc ol.sub-steps li::before{content:counter(ss) ")";position:absolute;left:4px;color:var(--faint);font-size:12.5px}
  .doc ol.num-steps .meta{display:block;font-size:12.5px;color:var(--faint);margin-top:4px;border:0;padding:0}
  .step-group{margin:18px 0 4px;font-size:12.5px;font-weight:600;letter-spacing:.08em;color:var(--faint);padding-bottom:6px;border-bottom:1px solid var(--line)}
  .doc p.note{font-size:13px;color:var(--faint);margin:2px 0 14px}
  .duo-cards{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:16px 0}
  .duo-card{border:1px solid var(--line);border-radius:10px;background:var(--panel);padding:16px 18px}
  .duo-title{font-weight:600;color:var(--c-wip);margin-bottom:6px}
  .duo-card p{margin:0;font-size:14px;color:var(--sub);line-height:1.7}
  .duo-card p.duo-note{margin-top:10px;padding-top:10px;border-top:1px solid var(--line);font-size:13px;color:var(--faint)}
  @media (max-width:640px){.duo-cards{grid-template-columns:1fr}}
  .pbox{position:relative;margin:10px 0 12px;border:1px solid var(--line);border-radius:8px;background:color-mix(in srgb,var(--panel) 80%,black)}
  .pbox-label{font-size:11.5px;letter-spacing:.06em;color:var(--faint);padding:8px 14px 0}
  .pbox pre{margin:0;padding:10px 70px 12px 14px;white-space:pre-wrap;word-break:keep-all;font-family:inherit;font-size:14px;line-height:1.75;color:var(--ink)}
  .pbox-copy{position:absolute;top:7px;right:8px;font:inherit;font-size:12px;color:var(--sub);background:transparent;border:1px solid var(--line);border-radius:6px;padding:2px 10px;cursor:pointer}
  .pbox-copy:hover{color:var(--ink);border-color:var(--sub)}
  .pbox-copy.ok{color:var(--c-wip);border-color:color-mix(in srgb,var(--c-wip) 50%,transparent)}
  .pbox .nc{color:var(--faint);font-size:12.5px;margin-left:6px;user-select:none}
  .result-box{margin:-4px 0 16px;border-left:2px solid var(--line);padding:4px 0 4px 16px}
  .result-label{font-size:11.5px;letter-spacing:.06em;color:var(--faint);margin-bottom:6px}
  .result-box p{margin:0 0 4px;font-size:14px;color:var(--sub);line-height:1.75}
  .doc details.toggle{margin:10px 0 4px;border:1px solid var(--line);border-radius:8px;background:color-mix(in srgb,var(--panel) 70%,transparent)}
  .doc details.toggle>summary{cursor:pointer;padding:9px 14px;font-size:13.5px;color:var(--sub);list-style:none}
  .doc details.toggle>summary::-webkit-details-marker{display:none}
  .doc details.toggle>summary::before{content:"+";display:inline-block;width:16px;color:var(--faint)}
  .doc details.toggle[open]>summary::before{content:"−"}
  .doc details.toggle .pbox{margin:0 12px 12px}
  .snav{display:flex;justify-content:space-between;gap:12px;margin-top:48px}
  .snav a{flex:1;border:1px solid var(--line);border-radius:8px;padding:14px 16px;text-decoration:none;color:var(--ink);font-size:14px}
  .snav a:hover{border-color:var(--sub)}
  .snav small{display:block;font-size:11px;color:var(--faint);letter-spacing:.08em;margin-bottom:2px}
  .snav .nx{text-align:right}
  .snav .off{flex:1;border:1px dashed var(--line);border-radius:8px;padding:14px 16px;color:var(--faint);font-size:14px}
  .back{display:inline-block;font-size:13px;color:var(--sub);text-decoration:none;margin-bottom:18px}
  .back:hover{color:var(--ink)}
"""

def shell(title, inner, back=""):
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{e(title)} · 이주형 클래스</title>
{fonts}
<style>{css}{PAGE_CSS}{CONTENT_CSS}{TBAR_CSS}</style>
</head>
<body class="stu">
<div class="wrap">
{inner}
</div>
</body>
</html>
"""

def strip_emoji(t):
    return re.sub("[\U0001F300-\U0001FAFF☀-➿⏰-⏿️]\\s?", "", t)

def course_with_content(it, folder):
    cdir = os.path.join(ROOT, "content", it["content"])
    where = " · ".join(x for x in ["SBS아카데미컴퓨터AIX학원"] if x)
    title = e(it["title"])
    meta = "".join(f"<span>{e(m)}</span>" for m in it.get("meta") or [])
    phases = "".join(f"<span>{e(m)}</span>" for m in it.get("phases") or [])
    projs = it.get("projects") or []
    U = lambda n: f'{it["unit"]} {n}' if it.get("unit") else f"{n}차시"
    cards = "".join(f'<a class="pcard" href="{folder}/{p["doc"]}.html"><span class="pno">{U(p["doc"])}</span><h3>{e(p["title"])}</h3><span class="ps">열기 →</span></a>' if p.get("doc")
                    else f'<div class="pcard ready"><span class="pno">{U(f"{seqno(projs, i):02d}") if it.get("unit") else f"{seqno(projs, i):02d}"}</span><h3>{e(p["title"])}</h3><span class="ps">준비 중</span></div>' for i, p in enumerate(projs, 1))
    ov = open(os.path.join(cdir, "overview.html"), encoding="utf-8").read() if os.path.exists(os.path.join(cdir, "overview.html")) else ""
    inner = f"""  <header>
    {tbar([("홈","../index.html#/"),("수업 과정","../index.html#/course"),(it["title"],None)])}
    <span class="d-eyebrow">{e(where)}</span>
    <h1 class="d-title">{title}</h1>
    {f'<p class="lead d-lead">{e(it["subtitle"])}</p>' if it.get("subtitle") else ""}
    {f'<p class="lead d-lead">{e(it["desc"])}</p>' if it.get("desc") else ""}
    {f'<div class="meta-row">{meta}</div>' if meta else ""}
    {f'<a class="files-btn" href="{e(it["files"])}" target="_blank" rel="noopener">실습 파일 받기 <span>→</span></a>' if it.get("files") else ""}
  </header>
  <main>
    <h2 class="d-sec">{"프로젝트 수업" if it.get("unit") else "차시별 수업"}</h2>
    <div class="pgrid">{cards}</div>
    {f'<div class="phase">{phases}</div>' if phases else ""}
    <div class="doc">{strip_emoji(ov)}</div>
    <div class="d-foot">{e(" · ".join(x for x in ["SBS아카데미컴퓨터AIX학원", it["title"], it.get("subtitle")] if x))}</div>
  </main>"""
    return shell(it["title"], inner)

COPY_JS = """<script>
document.querySelectorAll('.pbox:not(.pbox--ex)').forEach(function(b){
  var btn=document.createElement('button');btn.className='pbox-copy';btn.type='button';btn.textContent='복사';
  btn.onclick=function(){var c=b.querySelector('pre').cloneNode(true);c.querySelectorAll('.nc').forEach(function(n){n.remove()});var txt=c.textContent.replace(/[ \\t]+$/gm,'');
    var done=function(){btn.textContent='복사됨';btn.classList.add('ok');setTimeout(function(){btn.textContent='복사';btn.classList.remove('ok')},1500)};
    if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(txt).then(done)}else{var a=document.createElement('textarea');a.value=txt;document.body.appendChild(a);a.select();try{document.execCommand('copy')}catch(e){}a.remove();done()}};
  b.appendChild(btn);
});
</script>"""

TEACHER_CSS = """
  .t-badge{display:inline-block;font-size:11px;letter-spacing:.1em;color:#d4a72c;border:1px solid #d4a72c66;border-radius:999px;padding:2px 10px;margin-left:8px;vertical-align:middle}
  .doc h4.n-sec{color:#d4a72c;font-size:19px;font-weight:700;margin:42px 0 12px;padding-bottom:6px;border-bottom:1px solid var(--line)}
  .doc .n-sub{color:#5b9bd5;font-weight:700;margin:16px 0 4px}
  .doc .n-it{color:#6aa87a;font-weight:700;margin:10px 0 2px}
  .doc .n-l{margin:2px 0;line-height:1.75}
  .doc .n-star{color:var(--ink);background:var(--panel);border-left:2px solid #d4a72c;padding:6px 10px;margin:10px 0}
  .doc .n-memo{color:var(--sub);font-size:13.5px;border-left:2px solid var(--line);padding:2px 10px;margin:8px 0}
  .doc .n-cell{display:inline-block;margin-top:4px;font-size:12.5px;color:var(--sub);line-height:1.6}
  .doc .n-click{display:inline-block;margin-top:4px;font-size:12.5px;color:#6aa87a}
  .doc .n-click a{color:#8fb8e8}
  .doc .n-cols{display:grid;grid-template-columns:1fr 1fr;gap:28px;margin:6px 0 14px}
  @media(max-width:760px){.doc .n-cols{grid-template-columns:1fr}}
  .doc .say{font-size:.82em;color:#c58fd6;font-weight:400;margin-left:2px;white-space:nowrap}
  .doc .say::before{content:"("} .doc .say::after{content:")"}
  .doc kbd{font-family:ui-monospace,Menlo,monospace;font-size:.82em;border:1px solid var(--line);border-bottom-width:2px;border-radius:4px;padding:0 6px;background:var(--panel);white-space:nowrap}
"""
TLOCK_JS = """<script>
(function(){
var E=document.getElementById('tenc').textContent.trim(),box=document.getElementById('tlock'),out=document.getElementById('tbody'),pin=document.getElementById('tpin'),err=document.getElementById('terr');
var u=function(b){return Uint8Array.from(atob(b),function(c){return c.charCodeAt(0)})};
function copyInit(){out.querySelectorAll('.pbox:not(.pbox--ex)').forEach(function(b){var btn=document.createElement('button');btn.className='pbox-copy';btn.type='button';btn.textContent='복사';
 btn.onclick=function(){var c=b.querySelector('pre').cloneNode(true);c.querySelectorAll('.nc').forEach(function(n){n.remove()});var t=c.textContent.replace(/[ \\t]+$/gm,'');
 var d=function(){btn.textContent='복사됨';setTimeout(function(){btn.textContent='복사'},1500)};if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t).then(d)}else{var a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();try{document.execCommand('copy')}catch(e){}a.remove();d()}};b.appendChild(btn)})}
async function open_(p){var x=E.split('.').map(u);
 var base=await crypto.subtle.importKey('raw',new TextEncoder().encode(p),'PBKDF2',false,['deriveKey']);
 var k=await crypto.subtle.deriveKey({name:'PBKDF2',salt:x[0],iterations:300000,hash:'SHA-256'},base,{name:'AES-GCM',length:256},false,['decrypt']);
 out.innerHTML=new TextDecoder().decode(await crypto.subtle.decrypt({name:'AES-GCM',iv:x[1]},k,x[2]));
 box.style.display='none';try{sessionStorage.setItem('t-pin',p)}catch(e){}copyInit();}
pin.addEventListener('input',function(){pin.value=pin.value.replace(/\\D/g,'').slice(0,4);
 if(pin.value.length===4){err.textContent='확인 중…';var v=pin.value;open_(v).catch(function(){err.textContent='번호가 맞지 않습니다';pin.value='';pin.focus()})}});
var s=null;try{s=sessionStorage.getItem('t-pin')}catch(e){}
if(s){box.style.display='none';out.innerHTML='<p style="text-align:center;color:var(--sub);font-size:13px;margin:60px 0">여는 중…</p>';
 open_(s).catch(function(){out.innerHTML='';box.style.display='';pin.focus()})}else pin.focus();
})();
</script>"""
def tlock(body_html):
    return ('<div id="tlock" style="max-width:360px;margin:40px auto;padding:28px;border:1px solid var(--line);border-radius:10px;text-align:center">'
            '<p style="color:var(--sub);margin:0 0 14px">강사용 페이지입니다. 번호 4자리를 입력하세요.</p>'
            '<input id="tpin" type="password" inputmode="numeric" maxlength="4" autocomplete="off" autofocus style="width:140px;padding:8px 10px;font-size:16px;text-align:center;background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:6px">'
            '<p id="terr" style="color:var(--sub);font-size:13px;margin:10px 0 0;min-height:1em"></p></div>'
            f'<div id="tbody"></div><script type="text/plain" id="tenc">{tenc(body_html)}</script>' + TLOCK_JS)

def session_page(it, idx, folder_name, teacher=False):
    projs = it["projects"]; p = projs[idx]
    U = lambda n: f'{it["unit"]} {n}' if it.get("unit") else f"{n}차시"
    raw = open(os.path.join(ROOT, "content", it["content"], ("t" if teacher else "") + p["doc"] + ".html"), encoding="utf-8").read()
    h3 = re.search(r"<h3>(.*?)</h3>", raw, re.S); goal = re.search(r'<p class="goal">(.*?)</p>', raw, re.S)
    tags = re.search(r'<div class="tags">(.*?)</div>', raw, re.S)
    body = re.sub(r'<div class="day-head">.*?</div>\s*', "", raw, count=1, flags=re.S)
    body = re.sub(r'<p class="goal">.*?</p>\s*', "", body, count=1, flags=re.S)
    body = re.sub(r'<div class="tags">.*?</div>\s*', "", body, count=1, flags=re.S)
    has = lambda q: q.get("doc") and (not teacher or os.path.exists(os.path.join(ROOT, "content", it["content"], "t" + q["doc"] + ".html")))
    prev = projs[idx-1] if idx > 0 and has(projs[idx-1]) else None; nxt = projs[idx+1] if idx+1 < len(projs) and has(projs[idx+1]) else None
    up = f"../../index.html#/course/{it['id']}" if teacher else f"../{folder_name}.html"
    nav = '<nav class="snav">' + (f'<a href="{prev["doc"]}.html"><small>← {U(prev["doc"])}</small>{e(prev["title"])}</a>' if prev else "<span style=flex:1></span>") \
        + (f'<a class="nx" href="{nxt["doc"]}.html"><small>{U(nxt["doc"])} →</small>{e(nxt["title"])}</a>' if nxt
           else (f'<span class="nx off"><small>{U(f"{seqno(projs, idx+2):02d}")} · 준비 중</small>{e(projs[idx+1]["title"])}</span>' if idx+1 < len(projs) else "<span style=flex:1></span>")) + "</nav>"
    full_t = h3.group(1).strip() if h3 else e(p["title"])
    t_main, _, t_sub = full_t.partition(" — ")
    tag_html = re.sub(r'<span class="tag time">.*?</span>', "", tags.group(1)) if tags else ""
    inner = f"""  <header>
    {tbar([("홈","../../index.html#/"),("수업 과정","../../index.html#/course"),(it["title"],up),(U(p["doc"]),None)])}
    <a class="back" href="{up}">← {e(it["title"])} 전체</a><br>
    <span class="d-eyebrow">{e(it["title"])} · {U(p["doc"])}{'<span class="t-badge">강사용</span>' if teacher else ""}</span>
    <h1 class="d-title">{t_main}</h1>
    {f'<p class="lead d-lead">{t_sub}</p>' if t_sub else ""}
    {f'<p class="goal">{goal.group(1)}</p>' if goal else ""}
    {f'<div class="tags">{tag_html}</div>' if tag_html.strip() else ""}
  </header>
  <main class="doc">
    {tlock(strip_emoji(body)) if teacher else strip_emoji(body)}
    {nav}
    <div class="d-foot">{e(it["title"])} · {U(p["doc"])}</div>
  </main>""" + (COPY_JS if 'class="pbox"' in body and not teacher else "") + (f"<style>{TEACHER_CSS}</style>" if teacher else "")
    return shell(("[강사용] " if teacher else "") + f'{U(p["doc"])} · {p["title"]}', inner)

import shutil

os.makedirs(OUT, exist_ok=True)
keep = set()
for cat in data:
    if cat["id"] not in STUDENT_CATS:
        continue
    for it in cat["items"]:
        if not it.get("key"):
            continue
        name = f'{it["id"]}-{it["key"]}.html'
        keep.add(name)
        base = name[:-5]
        if it.get("content"):
            open(os.path.join(OUT, name), "w", encoding="utf-8").write(course_with_content(it, base))
            d = os.path.join(OUT, base); os.makedirs(d, exist_ok=True)
            for f in os.listdir(d): os.remove(os.path.join(d, f))
            for i in range(len(it["projects"])):
                if not it["projects"][i].get("doc"): continue
                open(os.path.join(d, it["projects"][i]["doc"] + ".html"), "w", encoding="utf-8").write(session_page(it, i, base))
            keep.add(base)
            if it.get("tkey"):  # 강사용 (별도 key 폴더)
                tb = f'{it["id"]}-{it["tkey"]}'; td = os.path.join(OUT, tb); os.makedirs(td, exist_ok=True)
                for f in os.listdir(td): os.remove(os.path.join(td, f))
                for i in range(len(it["projects"])):
                    d_ = it["projects"][i].get("doc")
                    if d_ and os.path.exists(os.path.join(ROOT, "content", it["content"], "t" + d_ + ".html")):
                        open(os.path.join(td, d_ + ".html"), "w", encoding="utf-8").write(session_page(it, i, base, teacher=True))
                keep.add(tb)
        else:
            open(os.path.join(OUT, name), "w", encoding="utf-8").write(page(cat, it))
if not mpw:  # 번호 없이 실행 → 기존 Maya 페이지·강사용(암호화) 폴더 유지
    keep.update(f for f in os.listdir(OUT) if f.startswith("maya") or re.fullmatch(r"[\w-]+-[a-z0-9]{8}", f))
for f in os.listdir(OUT):
    fp = os.path.join(OUT, f)
    if f.endswith(".html") and f not in keep: os.remove(fp)
    elif os.path.isdir(fp) and f not in keep: shutil.rmtree(fp)
print(f"학생 페이지 {len([k for k in keep if k.endswith('.html')])}개 생성")
