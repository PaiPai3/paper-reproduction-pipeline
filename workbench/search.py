"""解析论文标识，优先返回已有论文，未知域名不会直接请求。"""
import re
from html import unescape
from urllib.parse import quote, unquote, urlencode, urlsplit
from xml.etree import ElementTree

from .providers import fetch

GITHUB = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+")
DOI = re.compile(r"10\.\d{4,9}/[^\s?#]+", re.I)
ARXIV = re.compile(r"(?:arxiv[:/]|arxiv\.org/(?:abs|pdf|html)/)?(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$",re.I)


def norm(title):
    return re.sub(r"[\W_]+","",title.casefold())


def clean(p):
    title = " ".join(str(p.get("title","")).split())
    doi = (p.get("doi") or "").strip()
    repo = (p.get("repository") or "").strip().rstrip("/").removesuffix(".git")
    if repo and not GITHUB.fullmatch(repo):
        raise ValueError("请输入完整 GitHub 项目网址")
    url = (p.get("url") or ("https://doi.org/"+doi if doi else "")).strip()
    if (not 2 <= len(title) <= 480 or (doi and not DOI.fullmatch(doi)) or
            (url and (urlsplit(url).scheme != "https" or not urlsplit(url).hostname))):
        raise ValueError("标题、DOI 或链接不合法")
    return dict(title=title,doi=doi or None,repository=repo or None,url=url,
                venue=str(p.get("venue") or "")[:100],abstract=str(p.get("abstract") or "")[:4000])


def matches(a,b):
    return ((a.get("doi") and b.get("doi") and a["doi"].lower()==b["doi"].lower())
            or norm(a["title"])==norm(b["title"]))


def from_arxiv(ident):
    data = fetch("https://export.arxiv.org/api/query?id_list="+ident,raw=True)
    row = ElementTree.fromstring(data).find("{*}entry")
    if row is None:
        raise ValueError("未找到 arXiv 条目")
    abstract = row.findtext("{*}summary","")
    link = GITHUB.search(abstract)
    return clean(dict(title=row.findtext("{*}title",""),doi="10.48550/arXiv."+ident,
                      url="https://arxiv.org/abs/"+ident,venue="arXiv",abstract=abstract,
                      repository=link.group().rstrip(".") if link else ""))


def search(text, papers, services):
    q = unquote(text.strip())
    if not 2<=len(q)<=500:
        raise ValueError("请输入 DOI、论文链接或标题")
    wanted = q.rstrip("/")
    doi = DOI.search(q)
    if doi:
        wanted = doi.group()
    if q.startswith(("http://","https://")):
        u = urlsplit(q)
        if u.hostname == "aclanthology.org":
            wanted = "10.18653/v1/"+u.path.strip("/").removesuffix(".pdf")
        elif u.hostname == "arxiv.org":
            wanted = u.path.rstrip("/")
    aid = ARXIV.search(wanted)
    if aid:
        wanted = "10.48550/arXiv."+aid[1]
    local = [dict(p,known=True) for p in papers if (wanted.lower()==(p.get("doi") or "").lower()
             or q.rstrip("/") in (p.get("repository"),p.get("url"))
             or (norm(q) and norm(q) in norm(p["title"]+" "+p["id"])))]
    if local:
        return local[:10]
    if aid:
        return [from_arxiv(aid[1])]
    if wanted.startswith(("http://","https://")):
        raise ValueError("暂时无法从此网址提取标识，可改用标题、DOI 或 arXiv 链接")
    cfg,token = services.get("search")
    exact = DOI.fullmatch(wanted)
    if cfg["model"]=="openalex":
        path = "/works/https://doi.org/"+quote(wanted) if exact else "/works?"+urlencode({"search":q,"per_page":6})
        r = fetch(cfg["base"]+path,token)
        return [clean(dict(title=x["display_name"],doi=(x.get("doi") or "").removeprefix("https://doi.org/"),
                           url=x.get("doi") or x["id"],venue=x.get("publication_year")))
                for x in ([r] if exact else r["results"]) if x.get("display_name")]
    path = "/works/"+quote(wanted) if exact else "/works?"+urlencode({"query.title":q,"rows":6})
    r = fetch(cfg["base"]+path,token)["message"]
    results = []
    for x in [r] if exact else r["items"]:
        if not x.get("title"):
            continue
        abstract = unescape(re.sub("<[^>]+>"," ",x.get("abstract","")))
        repo = GITHUB.search(abstract)
        results.append(clean(dict(title=x["title"][0],doi=x["DOI"],abstract=abstract,
                                  venue=(x.get("container-title") or ["Crossref"])[0],
                                  repository=repo.group().rstrip(".") if repo else "")))
    return results
