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
print(f"Total diagram elements in XML: {len(root.findall('diagram'))}")
for idx, d in enumerate(root.findall('diagram')):
    name = d.attrib.get('name')
    d_id = d.attrib.get('id')
    inner_xml = ET.tostring(d, encoding='unicode')
    puml = re.findall(r'@startuml(.*?)@enduml', inner_xml, re.DOTALL)
    print(f"Diagram {idx+1}: {name} (id: {d_id}) | PUML blocks: {len(puml)} | len: {len(inner_xml)}")
