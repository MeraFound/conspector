"""Pure content parser: Markdown tables + diagrams + function graphs.

Does not import Telegram and is therefore testable offline.
"""
from __future__ import annotations
import json
import re
from graph_engine import generate_function_graph
from vector_figure import make_diagram

_SEPARATOR=re.compile(r'^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$')
_START = re.compile(r"\[(GRAPH|DIAGRAM):\s*", re.I)


def _tag_spans(text: str):
    """Yield balanced [TAG: ...] including nested JSON arrays / graph ranges."""
    pos = 0
    while match := _START.search(text, pos):
        nest=1;quote=False;escaped=False;j=match.end()
        for j in range(match.end(), len(text)):
            c=text[j]
            if quote:
                if escaped:escaped=False
                elif c=='\\':escaped=True
                elif c=='"':quote=False
            elif c=='"':quote=True
            elif c=='[':nest+=1
            elif c==']':
                nest-=1
                if nest==0:
                    yield match.start(),j+1,match.group(1),text[match.end():j]
                    pos=j+1
                    break
        else:
            pos=match.end()

def parse_content_and_graphs(raw_text: str) -> list[dict]:
    blocks=[]; buffer=[]; table=[]
    def flush_text():
        if buffer:
            t='\n'.join(buffer).strip('\n')
            if t.strip():blocks.append({'type':'text','content':t})
            buffer.clear()
    def flush_table():
        if table:
            blocks.append({'type':'table','rows':table.copy()});table.clear()
    for line in raw_text.splitlines():
        s=line.strip()
        if s.startswith('|') and s.endswith('|') and s.count('|')>=3:
            flush_text()
            if not _SEPARATOR.fullmatch(s):
                table.append([x.strip() for x in s[1:-1].split('|')])
        else:
            flush_table()
            buffer.append(line)
    flush_table();flush_text()
    result=[]
    for item in blocks:
        if item['type']!='text':
            result.append(item);continue
        txt=item['content'];last=0
        for start,end,tag,payload in _tag_spans(txt):
            if txt[last:start].strip():result.append({'type':'text','content':txt[last:start].strip()})
            val=payload.strip()
            try:
                im=generate_function_graph(val) if tag.upper()=='GRAPH' else make_diagram(json.loads(val))
                if im is None:raise ValueError('invalid graph')
                result.append({'type':'graph' if tag.upper()=='GRAPH' else 'image','image':im})
            except Exception:
                result.append({'type':'text','content':txt[start:end]})
            last=end
        if txt[last:].strip():result.append({'type':'text','content':txt[last:].strip()})
    return result
