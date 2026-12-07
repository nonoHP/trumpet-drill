"""応援歌 PDF（ベクター図形）から、曲ごとの音符（音名・オクターブ・拍）を読み取る。
使い方: python oen_extract.py <pdf> <out.json>
"""
import sys, json, re
import pymupdf

LET = 'CDEFGAB'
JP = {'ド': 'C', 'レ': 'D', 'ミ': 'E', 'ファ': 'F', 'ソ': 'G', 'ラ': 'A', 'シ': 'B'}
STEP = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
FING = {54: '123', 55: '13', 56: '23', 57: '12', 58: '1', 59: '2', 60: '', 61: '123', 62: '13', 63: '23', 64: '12', 65: '1', 66: '2', 67: '', 68: '23', 69: '12', 70: '1', 71: '2', 72: '', 73: '12', 74: '1', 75: '2', 76: '', 77: '1', 78: '2', 79: '', 80: '23', 81: '12', 82: '1', 83: '2', 84: ''}


def cx(r): return (r.x0 + r.x1) / 2
def cy(r): return (r.y0 + r.y1) / 2


def page_items(p):
    dr = p.get_drawings()
    spans = []
    for b in p.get_text('dict')['blocks']:
        for l in b.get('lines', []):
            for s in l['spans']:
                t = s['text'].strip()
                if t:
                    spans.append({'t': t, 'r': pymupdf.Rect(s['bbox']), 'f': s['font'], 'sz': s['size']})
    return dr, spans


def staves_of(dr):
    hl = sorted([x['rect'] for x in dr if x['type'] == 's' and len(x['items']) == 1 and x['items'][0][0] == 'l'
                 and x['rect'].width > 300 and x['rect'].height < 0.5], key=lambda r: r.y0)
    st, i = [], 0
    while i + 4 < len(hl):
        g = [hl[i + k].y0 for k in range(5)]
        d = [g[k + 1] - g[k] for k in range(4)]
        if max(d) - min(d) < 0.4 and 2 < d[0] < 6:
            st.append({'top': g[0], 'bot': g[4], 'g': (g[4] - g[0]) / 4, 'x0': hl[i].x0, 'x1': hl[i].x1})
            i += 5
        else:
            i += 1
    return st


def parse_page(p, pno, warn):
    dr, spans = page_items(p)
    staves = staves_of(dr)
    # 曲の区切り（ページ幅の細い横長の帯）とカード
    seps = sorted([x['rect'].y0 for x in dr if x['type'] == 'f' and x['rect'].width > 500 and x['rect'].height < 2])
    cards = [x['rect'] for x in dr if x['type'] == 'fs' and len(x['items']) == 20 and 50 < x['rect'].width < 80]
    out = []
    for si, S in enumerate(staves):
        top, bot, g = S['top'], S['bot'], S['g']
        lo, hi = top - 5 * g, bot + 5 * g
        inS = lambda r: lo <= cy(r) <= hi and S['x0'] - 2 <= cx(r) <= S['x1'] + 2
        els = [x for x in dr if inS(x['rect'])]
        heads, stems, flags, beams, blobs, curves2, qrests, rects, ties, bars, thin_h = [], [], [], [], [], [], [], [], [], [], []
        for x in els:
            r, t, it = x['rect'], x['type'], x['items']
            kinds = ''.join(sorted(set(i[0] for i in it)))
            w = x.get('width') or 0
            if t in ('f', 'fs') and len(it) == 16 and kinds == 'c' and 1.2 * g < r.width < 1.9 * g:
                heads.append({'r': r, 'open': t == 'fs', 'x': cx(r), 'y': cy(r)})
            elif t == 'f' and len(it) == 8 and kinds == 'c' and r.width < 0.9 * g:
                blobs.append(r)
            elif t == 's' and len(it) == 2 and kinds == 'cl':
                curves2.append(r)
            elif t == 's' and len(it) == 4 and kinds == 'cl':
                qrests.append(r)
            elif t == 'f' and len(it) == 1 and kinds == 're' and r.width < 3 * g:
                rects.append(r)
            elif t == 's' and len(it) == 1 and kinds == 'l':
                if r.width < 0.3 and r.height > 1.5 * g:
                    if abs(r.y0 - top) < 0.5 and abs(r.y1 - bot) < 0.5:
                        bars.append({'x': r.x0, 'w': w})
                    elif w < 0.9:
                        stems.append({'x': r.x0, 'y0': r.y0, 'y1': r.y1})
                elif w > 1.1 and r.width > 0.8 * g:
                    beams.append(x['items'][0])
                elif w < 0.9 and r.height < 0.6 and r.width > 0.8 * g:
                    thin_h.append(r)
            elif t == 's' and len(it) == 1 and kinds == 'c':
                if r.width > 1.8 * g and r.height < 2.2 * g:
                    ties.append(r)
                elif r.width < 1.4 * g:
                    flags.append(r)
        # 符頭に符幹・旗・連桁・付点をつける
        notes = []
        for h in heads:
            r = h['r']
            st = None
            for s in stems:
                if (abs(s['x'] - r.x1) < 0.8 or abs(s['x'] - r.x0) < 0.8) and (s['y0'] - 0.8 <= h['y'] <= s['y1'] + 0.8):
                    st = s
                    break
            n = {'x': h['x'], 'y': h['y'], 'open': h['open'], 'stem': st, 'fl': 0, 'bm': 0, 'dot': False, 'rest': False}
            if st:
                up = abs(st['y1'] - h['y']) < abs(st['y0'] - h['y'])  # 符頭が下＝上向き
                end = st['y0'] if up else st['y1']
                n['fl'] = sum(1 for f in flags if abs(f.x0 - st['x']) < 0.8 and (abs(f.y0 - end) < 1.2 or abs(f.y1 - end) < 1.2 or (f.y0 - 0.5 <= end <= f.y1 + 0.5)) and (f.y0 < h['y'] - 1 if up else f.y1 > h['y'] + 1))
                cnt = 0
                for b in beams:
                    a, c = b[1], b[2]
                    xa, xb = min(a.x, c.x), max(a.x, c.x)
                    if xa - 0.8 <= st['x'] <= xb + 0.8:
                        yb = a.y + (c.y - a.y) * ((st['x'] - a.x) / (c.x - a.x) if c.x != a.x else 0)
                        if abs(yb - end) < 1.4 * g and (yb < h['y'] if up else yb > h['y']):
                            cnt += 1
                n['bm'] = cnt
            for b in blobs:
                if r.x1 + 0.2 < cx(b) < r.x1 + 1.6 * g and abs(cy(b) - h['y']) < 0.9 * g and not any(c.intersects(b) or abs(c.x0 - b.x1) < 0.8 for c in curves2):
                    n['dot'] = True
            notes.append(n)
        # 休符
        used = set()
        for c in curves2:  # 8分休符（点＋曲線）。点が2つなら16分
            k = [b for b in blobs if abs(b.x1 - c.x1) < 2 * g and c.y0 - 1.5 * g < cy(b) < c.y1 + 0.5 and abs(cx(b) - c.x0) < 1.2 * g]
            dot = any(b.x0 > c.x1 + 0.3 and b.x0 < c.x1 + 1.6 * g and abs(cy(b) - cy(c)) < 1.5 * g for b in blobs)
            notes.append({'x': cx(c), 'rest': True, 'b': 0.25 if len(k) >= 2 else 0.5, 'dot': dot})
        for q in qrests:
            dot = any(b.x0 > q.x1 + 0.3 and b.x0 < q.x1 + 1.6 * g and abs(cy(b) - cy(q)) < 1.5 * g for b in blobs)
            notes.append({'x': cx(q), 'rest': True, 'b': 1, 'dot': dot})
        for rr in rects:
            if abs(rr.y0 - (top + g)) < 0.6:
                b = 4
            elif abs(rr.y1 - (top + 2 * g)) < 0.6:
                b = 2
            else:
                warn.append(f'p{pno} 段{si}: 位置の分からない四角 {rr}')
                continue
            dot = any(bb.x0 > rr.x1 and bb.x0 < rr.x1 + 1.6 * g and abs(cy(bb) - cy(rr)) < 1.5 * g for bb in blobs)
            notes.append({'x': cx(rr), 'rest': True, 'b': b, 'dot': dot, 'whole': b == 4})
        # 長さ
        for n in notes:
            if n['rest']:
                b = n['b']
            else:
                if n['open']:
                    b = 2 if n['stem'] else 4
                else:
                    b = 1 / (2 ** min(2, max(n['fl'], n['bm'])))
                d = round(30 + (bot - n['y']) / (g / 2))
                n['d'] = d
            if n['dot']:
                b *= 1.5
            n['b'] = b
        notes.sort(key=lambda n: n['x'])
        # 3連符：段の上の「3」と、その横のかっこ線
        for sp in spans:
            if sp['t'] == '3' and 'Italic' in sp['f'] and top - 6 * g < cy(sp['r']) < bot + 6 * g:
                xs = [x['rect'] for x in els if x['type'] == 's' and x['rect'].height < 4 and abs(cy(x['rect']) - cy(sp['r'])) < 2.5
                      and (abs(x['rect'].x1 - sp['r'].x0) < 3 or abs(x['rect'].x0 - sp['r'].x1) < 3 or (x['rect'].x0 < cx(sp['r']) < x['rect'].x1))]
                if not xs:
                    continue  # かっこの無い「3」は運指の数字
                xa, xb = min(l.x0 for l in xs), max(l.x1 for l in xs)
                grp = [n for n in notes if xa - 0.3 * g <= n['x'] <= xb + 0.3 * g]
                for n in grp:
                    n['b'] = n['b'] * 2 / 3
                    n['tri'] = True
        # タイ（同じ高さの音をつなぐ）
        for n in notes:
            n['tie'] = False
        for t in ties:
            a = min((n for n in notes if not n['rest']), key=lambda n: abs(n['x'] - t.x0), default=None)
            if a is None:
                continue
            nxt = [n for n in notes if not n['rest'] and n['x'] > a['x'] + 1]
            if abs(a['x'] - t.x0) < 2 * g and nxt and nxt[0]['d'] == a['d'] and abs(nxt[0]['x'] - t.x1) < 2.5 * g:
                a['tie'] = True
            elif abs(a['x'] - t.x0) < 2 * g and (not nxt or t.x1 > S['x1'] - 3):
                a['tie_out'] = True  # 段の終わりから次の段へ
        # ラベル（音名と運指）
        lab = [sp for sp in spans if bot + 1 < cy(sp['r']) < bot + 9 * g and S['x0'] < cx(sp['r']) < S['x1']]
        names = [sp for sp in lab if re.match(r'^(ド|レ|ミ|ファ|ソ|ラ|シ)[♭♯#]?$', sp['t'])]
        digits = [sp for sp in lab if re.match(r'^[0-3]$', sp['t'])]
        for n in notes:
            if n['rest']:
                continue
            nm = min(names, key=lambda sp: abs(cx(sp['r']) - n['x']), default=None)
            if nm and abs(cx(nm['r']) - n['x']) < 1.2 * g:
                n['lab'] = nm['t']
                dg = sorted([sp for sp in digits if abs(cx(sp['r']) - cx(nm['r'])) < 1.0 * g and sp['r'].y0 > nm['r'].y0], key=lambda sp: sp['r'].y0)
                n['fing'] = ''.join(sp['t'] for sp in dg)
        un = [n for n in notes if not n['rest'] and 'lab' not in n]
        lab_used = sum(1 for n in notes if 'lab' in n)
        if len(names) != lab_used:
            warn.append(f'p{pno} 段top={top:.0f}: 音名ラベル {len(names)} 個 / 音符に付いた {lab_used} 個 / ラベルなしの音符 {len(un)} 個')
        # 区切りの札（前奏・テーマ・Home など）
        tags = [sp['t'] for sp in spans if top - 4 * g < cy(sp['r']) < top and S['x0'] < cx(sp['r']) < S['x0'] + 60 and not re.match(r'^([0-9]+|[♯♭#]+)$', sp['t'])]
        # 拍子
        ts = [sp for sp in spans if sp['f'].startswith('Georgia') and top - g < cy(sp['r']) < bot + g and cx(sp['r']) < S['x0'] + 40]
        tsig = None
        if ts:
            tx = ''.join(sp['t'] for sp in sorted(ts, key=lambda sp: sp['r'].y0))
            tsig = 4 if tx in ('C', '44') else (int(tx[0]) * 4 / int(tx[1]) if len(tx) == 2 and tx.isdigit() else None)
            if tsig is None:
                warn.append(f'p{pno} 段{si}: 拍子が読めない {tx}')
        out.append({'top': top, 'notes': notes, 'bars': sorted(b['x'] for b in bars), 'tags': tags, 'tsig': tsig, 'x0': S['x0']})
    # カード（曲名）と段の対応
    songs = []
    for c in sorted(cards, key=lambda r: r.y0):
        txt = [sp['t'] for sp in sorted(spans, key=lambda sp: (round(sp['r'].y0), sp['r'].x0)) if c.contains(sp['r'])]
        lo_ = max([y for y in seps if y < c.y0] or [0])
        hi_ = min([y for y in seps if y > c.y1] or [9999])
        songs.append({'title': ' '.join(txt), 'staves': [s for s in out if lo_ < s['top'] < hi_], 'page': pno})
    return songs


def main():
    pdf, outp = sys.argv[1], sys.argv[2]
    d = pymupdf.open(pdf)
    warn, allsongs = [], []
    for i, p in enumerate(d):
        allsongs += parse_page(p, i + 1, warn)
    result = []
    for sg in allsongs:
        pieces, cur, tsig = [], None, 4
        for st in sg['staves']:
            if st['tsig']:
                tsig = st['tsig']
            if st['tags'] or cur is None:
                cur = {'title': sg['title'] + ((' ' + ' '.join(st['tags'])) if st['tags'] else ''), 'bar': tsig, 'notes': [], 'meas': [], 'page': sg['page']}
                pieces.append(cur)
            # 小節ごとに拍を数える
            bars = st['bars']
            m, mx = [], 0
            for n in st['notes']:
                while mx < len(bars) and n['x'] > bars[mx]:
                    cur['meas'].append(m)
                    m = []
                    mx += 1
                n['_pg'] = sg['page']; n['_top'] = st['top']; m.append(n)
            if m:
                cur['meas'].append(m)
        for pc in pieces:
            q = []
            for mi, m in enumerate(pc['meas']):
                tot = sum(n['b'] for n in m)
                if m and abs(tot - pc['bar']) > 1e-3 and not (mi == 0 or mi == len(pc['meas']) - 1):
                    warn.append(f"{pc['title']}: {mi+1}小節目が {tot:g} 拍（{pc['bar']:g}拍子）")
                    warn.append(f"    p{m[0]['_pg']} top={m[0]['_top']:.0f} "+' '.join(('R' if n['rest'] else LET[n['d']%7]+str(n['d']//7))+'/%g'%n['b']+('.' if n.get('dot') else '')+('3' if n.get('tri') else '')+'@%.0f'%n['x'] for n in m))
                for n in m:
                    if n.get('whole'):
                        n['b'] = pc['bar']
                    if n['rest']:
                        q.append({'r': True, 'b': n['b']})
                        continue
                    d_ = n['d']
                    l, o = LET[d_ % 7], d_ // 7
                    alt = 0
                    if 'lab' in n:
                        lt = n['lab']
                        base = JP[lt.rstrip('♭♯#')]
                        if base != l:
                            warn.append(f"{pc['title']}: 位置は {l}{o} なのにラベルは {lt}")
                        alt = -1 if '♭' in lt else (1 if ('♯' in lt or '#' in lt) else 0)
                    midi = STEP[l] + alt + 12 * (o + 1)
                    if 'fing' in n and FING.get(midi) is not None and n['fing'].replace('0', '') != FING[midi]:
                        warn.append(f"{pc['title']}: {l}{o}{'#' if alt>0 else 'b' if alt<0 else ''} の運指が表と違う（楽譜 {n['fing']} / 表 {FING[midi] or '0'}）")
                    prev = q[-1] if q else None
                    if prev and prev.get('tie') and not prev.get('r') and prev['m'] == midi:
                        prev['b'] += n['b']
                        prev['tie'] = n.get('tie') or n.get('tie_out')
                        continue
                    q.append({'l': l, 'a': alt, 'o': o, 'm': midi, 'b': n['b'], 'tie': n.get('tie') or n.get('tie_out')})
            def tok(x):
                b = round(x['b'], 3)
                bs = '' if b == 1 else '/' + ('%g' % b)
                if x.get('r'):
                    return 'R' + bs
                return x['l'] + ('#' if x['a'] > 0 else 'b' if x['a'] < 0 else '') + str(x['o']) + bs
            result.append({'title': pc['title'], 'bar': pc['bar'], 'page': pc['page'], 'text': ' '.join(tok(x) for x in q), 'n': len(q)})
    json.dump({'pieces': result, 'warn': warn}, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(len(result), '曲（区切りごと）', len(warn), '件の注意')


main()
