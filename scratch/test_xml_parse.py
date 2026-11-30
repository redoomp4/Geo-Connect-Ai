import html
import json
import xml.etree.ElementTree as ET
import re

with open('UML.drawio.html', 'r', encoding='utf-8') as f:
    content = f.read()

m = re.search(r'data-mxgraph="([^"]+)"', content)
if not m:
    print("Cannot find data-mxgraph")
    exit()

raw_json = html.unescape(m.group(1))
data = json.loads(raw_json)
raw_xml = data.get('xml', '')

# Check if raw_xml parses as XML
root = ET.fromstring(raw_xml)
print("Successfully parsed root XML:", root.tag, "diagrams count:", len(root.findall('diagram')))
