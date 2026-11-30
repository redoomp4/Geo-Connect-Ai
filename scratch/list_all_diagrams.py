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

# Print all UC list
print("=== USE CASES ===")
for d in root.findall('diagram')[:2]:
    inner = ET.tostring(d, encoding='unicode')
    ucs = re.findall(r'rectangle\s+\\?&quot;(UC-\d+[^\\&]+)', inner)
    for u in ucs:
        print(f"  {u.replace(chr(92)+'n', ' ')}")

print("\n=== ACTIVITY DIAGRAMS ===")
for d in root.findall('diagram')[2:4]:
    inner = ET.tostring(d, encoding='unicode')
    ads = re.findall(r'title\s+Activity\s+Diagram\s+(UC-\d+[^\n\\]+)', inner)
    for a in ads:
        print(f"  {a}")

print("\n=== SEQUENCE DIAGRAMS ===")
for d in root.findall('diagram')[4:6]:
    inner = ET.tostring(d, encoding='unicode')
    sds = re.findall(r'title\s+Sequence\s+Diagram\s+(UC-\d+[^\n\\]+)', inner)
    for s in sds:
        print(f"  {s}")
