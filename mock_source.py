"""Synthetic bounded time-window transport, not an implementation of GitHub endpoints."""
from memory import instant, require, digest

def collect(rows, window, page_size=2, fault=None):
    require(page_size>0,'invalid page size')
    selected=[r for r in rows if r['source_at'] is not None and (window['since'] is None or instant(r['source_at'])>=instant(window['since'])) and instant(r['source_at'])<=instant(window['until'])]
    selected.sort(key=lambda r:(r['source_at'],r['id']))
    pages=[selected[i:i+page_size] for i in range(0,len(selected),page_size)] or [[]]
    out=[];before=digest(rows);requests=0
    for i,page in enumerate(pages):
        requests+=1
        if fault=='429' and i==0: raise ValueError('429: stop, no retry')
        if fault=='partial' and i==len(pages)-1: raise ValueError('partial page')
        out.extend(page)
    after=digest(rows) if fault!='drift' else 'different'
    require(before==after,'source drift')
    return out, {'simulated_http':requests,'selected':len(out),'total':len(rows),'window_complete':True}
