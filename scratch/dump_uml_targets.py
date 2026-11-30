import html
import json
import re
import xml.etree.ElementTree as ET

with open("UML.drawio.html", "r", encoding="utf-8") as f:
    content = f.read()

m = re.search(r'data-mxgraph="([^"]+)"', content)
data = json.loads(html.unescape(m.group(1)))
root = ET.fromstring(data["xml"])

for idx, d in enumerate(root.findall("diagram"), start=1):
    name = d.attrib.get("name")
    print(f"\n=== Page {idx}: {name} ===")
    seen = set()
    for elem in d.iter():
        for attr in ("label", "value"):
            val = elem.attrib.get(attr, "")
            if not val:
                continue
            low = val.lower()
            if any(k in low for k in ["dangling", "sltr", "jtr snapping", "layer group", "toleransi", "app, sltr", "styling app"]):
                clean = re.sub(r"<[^>]+>", " ", html.unescape(val)).replace("\n", " | ").strip()
                if clean not in seen:
                    seen.add(clean)
                    print(f"  [{elem.tag}.{attr}] {clean}")
