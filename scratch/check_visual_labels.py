import html
import json
import re
import xml.etree.ElementTree as ET

with open("UML.drawio.html", "r", encoding="utf-8") as f:
    content = f.read()

m = re.search(r'data-mxgraph="([^"]+)"', content)
data = json.loads(html.unescape(m.group(1)))
root = ET.fromstring(data["xml"])

keywords = ["dangling", "sltr", "jtr", "toleransi", "gardu", "tiang", "styling", "group"]

for idx, d in enumerate(root.findall("diagram"), start=1):
    name = d.attrib.get("name")
    hits = []
    for elem in d.iter():
        for attr in ("label", "value"):
            val = elem.attrib.get(attr, "")
            if val and any(k in val.lower() for k in keywords):
                clean = re.sub(r"<[^>]+>", " ", html.unescape(val)).replace("\n", " ").strip()
                if clean and clean not in hits:
                    hits.append(clean)
    print(f"Page {idx} ({name}): {len(hits)} matching text nodes")
    for h in hits[:15]:
        if "dangling" in h.lower() or "sltr" in h.lower() or "jtr" in h.lower():
            print(f"   - {h[:100]}")
