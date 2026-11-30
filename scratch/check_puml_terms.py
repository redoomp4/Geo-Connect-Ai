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

# Check all PUML data across diagrams
for d_idx, d in enumerate(root.findall('diagram')):
    d_name = d.attrib.get('name')
    inner = ET.tostring(d, encoding='unicode')
    puml_blocks = re.findall(r'@startuml(.*?)@enduml', inner, re.DOTALL)
    for p_idx, pb in enumerate(puml_blocks):
        clean_pb = html.unescape(pb)
        # Check mentions of JTR, SLTR, toleransi, layer group, etc.
        lines = [l.strip() for l in clean_pb.split('\n') if l.strip()]
        for l in lines:
            if any(w in l.lower() for w in ['sltr usulan', 'layer group', 'toleransi', 'dangling', 'snapping', 'styling']):
                pass
