"""Resolve explicitly named source records, not the user's desired conclusion.

An exact source value can remain useful as context even when its record
identity, historical scope, or observation unit differs from the request.
"""
import re
from functools import lru_cache

NAMED = {
    "rule": ("law_name", "article_title"),
    "survey": ("indicator_name", "question_text", "instrument", "choice_text", "answer_raw"),
    "notice": ("title","named_product"),
    "case": ("headline","service_name_as_published"),
    "complaint": ("category_path","measure_label_raw","table_caption"),
    "designation": ("service_name",),
    "faq": ("question",),
}
def compact(text):
    return re.sub(r"[^0-9a-z가-힣]","",str(text or "").casefold())

def quoted(text):
    return list(dict.fromkeys(str(m.group(1)).strip() for m in re.finditer(r'["“「『‘\u0027]([^"”」』’\u0027\n]{2,100})["”」』’\u0027]',text)))

def articles(text):
    return list(dict.fromkeys(compact(x) for x in re.findall(r"제\s*\d+\s*조(?:\s*의\s*\d+)?",text)))

def selectors(text,route):
    if route not in NAMED:return [""]
    # Different mentioned records are separate needs, never a union-certified claim.
    return quoted(text) or [""]

def source_pairs(text,route,names,refs):
    if route=="rule" and names!=[""] and refs:
        pairs=[]
        for n in names:
            for a in re.findall(re.escape(n)+r"""["”」』']\s*(제\s*\d+\s*조(?:\s*의\s*\d+)?)""",text):
                pairs.append((n,compact(a)))
        if {x[0] for x in pairs}==set(names) and {x[1] for x in pairs}==set(refs):
            return list(dict.fromkeys(pairs))
    return [(n,a) for n in names for a in refs or [""]]

def name_matches(name,observed):
    key=compact(name)
    return bool(key and key in {compact(observed),compact(str(observed).split("(")[0])})

@lru_cache(maxsize=2)
def _legal_source(path,stamp,size):
    from . import corpus
    # A source row key is not an article number. Join by the immutable record
    # key and verify law, article, and source text before using its branch.
    return {r.get("clause_id",""): (r.get("law_name"),r.get("article_number"),
              r.get("branch_number"),r.get("provision_text","")) for r in corpus.rows(path)}

def article_identity(c):
    v=c.get("values",{}); raw=str(v.get("article_number","")).strip()
    if re.fullmatch(r"제\s*\d+\s*조(?:\s*의\s*\d+)?",raw):return compact(raw)
    if not raw.isdigit():return ""
    num=int(raw)
    text=str(v.get("provision_text","")).strip()
    # Only the source heading identifies this article; cross-references later
    # in the provision are not a primary identifier.
    head=re.match(r"^제\s*(\d+)\s*조(?:\s*의\s*(\d+))?(?=\s|\(|$)",text)
    if head:
        return ("제"+str(num)+"조"+("의"+str(int(head[2])) if head[2] else "")) if int(head[1])==num else ""
    branch=v.get("branch_number")
    if branch is None and c.get("view")=="sem_legal_provisions" and c.get("key"):
        from . import corpus
        path=corpus.view_dir()/"sem_legal_provisions.csv"
        if path.is_file():
            st=path.stat(); row=_legal_source(path,st.st_mtime_ns,st.st_size).get(c["key"])
            if row and compact(row[0])==compact(v.get("law_name")) and str(row[1]).strip()==raw:
                a,b=compact(text),compact(row[3])
                if a and b and a[:60]==b[:60]:branch=row[2]
    if branch is None:return ""  # Bare article numbers alone cannot disambiguate branches.
    if not str(branch).strip() or str(branch).strip()=="0":return "제"+str(num)+"조"
    if str(branch).strip().isdigit():return "제"+str(num)+"조의"+str(int(branch))
    return ""

def identity_ok(c,req,need):
    v=c.get("values",{}); r=need.route; text=req.get("need","")
    if need.record and not any(name_matches(need.record,v.get(f,"") or (c.get("title","") if f=="title" else "")) for f in NAMED.get(r,())):
        return False
    if r=="rule":
        if need.article and article_identity(c)!=need.article:return False
        # For unquoted Korean legal titles, prefer explicit bracketed titles to fuzzy
        # institution matches. Longer names are distinct, even at the same article.
        unquoted=re.findall(r"(?:^|\s)([가-힣A-Za-z0-9·]{3,45}(?:법률|시행령|시행규칙|법))(?=\s*(?:제\s*\d|조문|규정))",text)
        if unquoted and not need.record and not any(name_matches(n,v.get("law_name","")) for n in unquoted):return False
    if r=="designation":
        # A named *historical* service event is independent of current authority
        # to offer a product. Never treat generic mentions of approval as identity.
        if need.record:return True
        full=str(v.get("service_name","")).strip()
        name=re.sub(r"\s*(?:서비스|사업)\s*$","",full.split("(")[0]).strip()
        if len(compact(name))<4:return False
        pat=r"(?<![A-Za-z0-9가-힣])"+re.escape(name).replace(r"\ ",r"\s*")+r"(?:은|는|을|를|의|에)?(?![A-Za-z0-9가-힣])"
        return bool(re.search(pat,text,re.I))
    return True

def limit_label(c,req,needs,views,grade):
    view=c.get("view")
    if view=="sem_regulatory_designations":
        return "과거 지정 기록이며 현재 영업·출시·다른 서비스 승인 여부를 입증하지 않음"
    comparable=[n for n in needs if view in views[n.route]]
    if comparable and not any(grade(c,req,n)==2 for n in comparable):
        return "비교·참고 자료이며 요청 대상·조건의 직접 관측값으로 확인되지 않음"
    return ""

