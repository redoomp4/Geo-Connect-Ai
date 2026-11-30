"""
Debug: Print AD diagram structure to understand format
"""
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

diagrams = root.findall('diagram')

# Check diagram index 2 (AD 1-10) and 3 (AD 11-20)
for d_idx in [2, 3]:
    d = diagrams[d_idx]
    d_name = d.attrib.get('name', '')
    print(f"\n========== Diagram {d_idx+1}: {d_name} ==========")
    user_objects = d.findall('.//UserObject')
    for i, uo in enumerate(user_objects[:5]):
        puml_attr = uo.attrib.get('plantUmlData')
        if puml_attr:
            try:
                pdata = json.loads(puml_attr)
                ptext = pdata.get('data', '')
                # Find title line
                title_m = re.search(r'title\s+(.*?)(?:\\n|\n)', ptext)
                if title_m:
                    print(f"  UO {i}: title: {title_m.group(1)}")
                else:
                    print(f"  UO {i}: first 80 chars: {ptext[:80]}")
            except Exception as e:
                print(f"  UO {i}: JSON error: {e}")
        else:
            lbl = uo.attrib.get('label', '')
            print(f"  UO {i} (no puml): label={lbl[:60]}")
