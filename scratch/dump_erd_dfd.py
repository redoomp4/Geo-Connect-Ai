import html
import json
import re
import xml.etree.ElementTree as ET

with open("UML.drawio.html", "r", encoding="utf-8") as f:
    content = f.read()

data = json.loads(html.unescape(re.search(r'data-mxgraph="([^"]+)"', content).group(1)))
root = ET.fromstring(data["xml"])

for p_idx in [6, 7]:
    d = root.findall("diagram")[p_idx]
    print(f"=== {d.attrib.get('name')} ===")
    seen = set()
    for elem in d.iter():
        for attr in ("label", "value"):
            val = elem.attrib.get(attr, "")
            if not val:
                continue
            clean = re.sub(r"<[^>]+>", " ", html.unescape(val)).replace("\n", " | ").strip()
            if clean and clean not in seen:
                seen.add(clean)
                print(f"  [{elem.tag}.{attr}] {clean}")
