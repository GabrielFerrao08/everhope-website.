import json, re, html, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

URL = "https://www.irishimmigration.ie/"
class Links(HTMLParser):
    def __init__(self): super().__init__(); self.href=None; self.parts=[]; self.items=[]
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            a=dict(attrs); self.href=a.get("href"); self.parts=[]
    def handle_data(self, data):
        if self.href is not None: self.parts.append(data)
    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            title=" ".join(" ".join(self.parts).split())
            self.items.append((title,self.href)); self.href=None; self.parts=[]

def main():
    req=urllib.request.Request(URL,headers={"User-Agent":"EverhopeInfoBot/1.0 (public information links)"})
    with urllib.request.urlopen(req,timeout=30) as response: page=response.read().decode("utf-8","replace")
    parser=Links(); parser.feed(page)
    found=[]; seen=set()
    for title, href in parser.items:
        if not title or len(title)<16: continue
        if href.startswith("/"): href="https://www.irishimmigration.ie"+href
        if not href.startswith("https://www.irishimmigration.ie/"): continue
        path=href.lower()
        if not any(x in path for x in ("news", "update", "notice", "announcement", "citizenship-ceremony")): continue
        if href in seen: continue
        seen.add(href)
        found.append({"title":html.unescape(title),"url":href,"date":""})
        if len(found)>=12: break
    # Fail safely: do not erase a previously populated feed if the source layout changes.
    output=Path("noticias.json")
    if not found and output.exists():
        old=json.loads(output.read_text(encoding="utf-8"))
        if old.get("items"): return
    output.write_text(json.dumps({"updated_at":datetime.now(timezone.utc).isoformat(),"items":found},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__": main()
