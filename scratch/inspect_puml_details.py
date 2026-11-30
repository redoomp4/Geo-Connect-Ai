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

for idx, d in enumerate(root.findall('diagram')):
    name = d.attrib.get('name')
    d_id = d.attrib.get('id')
    inner_xml = ET.tostring(d, encoding='unicode')
    print(f"\n==================== Page {idx+1}: {name} ====================")
    # Check all UserObjects with plantUmlData
    user_objects = d.findall('.//UserObject')
    print(f"Total UserObjects: {len(user_objects)}")
    for uo in user_objects:
        puml_attr = uo.attrib.get('plantUmlData')
        if puml_attr:
            pdata = json.loads(puml_attr)
            ptext = pdata.get('data', '')
            title_m = re.search(r'(UC-\d+|AD-\d+|SD-\d+|title[^\n]+|rectangle[^\n]+)', ptext)
            title = title_m.group(0) if title_m else ptext[:50]
            print(f"  PlantUML Object: {title.strip()}")
