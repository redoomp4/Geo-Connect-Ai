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

for d_idx in [4, 5]:
    d = root.findall('diagram')[d_idx]
    d_name = d.attrib.get('name')
    print(f"\n=== {d_name} ===")
    user_objects = d.findall('.//UserObject')
    for uo in user_objects:
        puml_attr = uo.attrib.get('plantUmlData')
        if puml_attr:
            pdata = json.loads(puml_attr)
            ptext = pdata.get('data', '')
            lines = [l.strip() for l in ptext.split('\n') if l.strip()]
            msgs = [l for l in lines if '->' in l][:3]
            print(f"  SD: {' / '.join(msgs)}")
