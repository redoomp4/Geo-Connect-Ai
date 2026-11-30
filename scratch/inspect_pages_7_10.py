import html
import json
import xml.etree.ElementTree as ET
import re

with open('UML.drawio.html', 'r', encoding='utf-8') as f:
    content = f.read()

m = re.search(r'data-mxgraph="([^"]+)"', content)
raw_json = html.unescape(m.group(1))
data = json.loads(raw_json)
raw_xml = data.get('xml', '')
root = ET.fromstring(raw_xml)

pages_to_check = [8, 9, 10]
for p_idx in pages_to_check:
    d = root.findall('diagram')[p_idx - 1]
    name = d.attrib.get('name')
    print(f"\n==================== Page {p_idx}: {name} ====================")
    user_objects = d.findall('.//UserObject')
    labels = []
    for uo in user_objects:
        lbl = uo.attrib.get('label', '')
        if lbl:
            clean = html.unescape(lbl).replace('\n', ' ')
            clean = re.sub(r'<[^>]+>', '', clean).strip()
            if clean and len(clean) > 2 and clean not in labels:
                labels.append(clean)
    for l in labels[:35]:
        print(f"  - {l}")
