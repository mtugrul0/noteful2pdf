#!/usr/bin/env python3
"""noteful2pdf - convert Noteful (.noteful) notebook files to PDF.

Usage:
    python noteful2pdf.py notebook.noteful [-o output.pdf]
    python noteful2pdf.py notebook.noteful backup.zip ... [-d output-folder]

Requires:  pip install pymupdf

Format summary (reverse-engineered, see README.md for details):
  * File trailer: aabbccde | u64 index offset | u32 index length
  * Index (TLV): key -> (offset, length) table. Keys:
        d:<id>  document record (page list)
        n:<id>  notebook header
        <uuid>  embedded PDF, thumbnail or the annotations of one page
  * TLV record: u16 tag, u16 type. Type bits: 0x800 = trailing 8-byte
    timestamp, 0x400 = array (u32 count). Base types: 1 bool, 2 int64,
    3 float, 4/0x20 double, 0x11 u16, 0x12/0x14 u32, 0x21 2 x double,
    5 string, 6 binary, 7 nested record, 0x13 binary with u64 length.
  * Page annotations: tag 2 = pen strokes (binary), tag 5 = shapes.
"""
import argparse
import math
import os
import re
import struct
import sys
import zipfile
from functools import partial
from pathlib import Path

try:
    import pymupdf
except ImportError:  # older PyMuPDF versions
    import fitz as pymupdf

__version__ = '0.2.0'

MAGIC = b'\xaa\xbb\xcc\xde'
FIX = {1: 1, 2: 8, 3: 4, 4: 8, 0x11: 2, 0x12: 4, 0x14: 4, 0x20: 8, 0x21: 16, 0x22: 32}

# Pen width multiplier (Noteful width -> page units). Calibrated against the
# thumbnail Noteful stores inside the file.
WIDTH_SCALE = 2.0
# Noteful page units -> PDF points (1091.42 x 1543.52 page == A4 595.32 x 841.92)
DEFAULT_PAGE_SCALE = 6 / 11
# The file stores highlighter colors as opaque, so the translucency is ours.
HIGHLIGHT_OPACITY = 0.4


# --------------------------------------------------------------------------
# TLV parser
# --------------------------------------------------------------------------
class Rec(dict):
    """tag -> value. If a tag repeats, the first value is kept."""


def _scalar(base, raw):
    if base == 1:
        return raw[0]
    if base == 2:
        return struct.unpack('>q', raw)[0]
    if base == 3:
        return struct.unpack('>f', raw)[0]
    if base in (4, 0x20):
        return struct.unpack('>d', raw)[0]
    if base == 0x11:
        return struct.unpack('>H', raw)[0]
    if base in (0x12, 0x14):
        return struct.unpack('>I', raw)[0]
    if base in (0x21, 0x22):
        return struct.unpack('>%dd' % (len(raw) // 8), raw)
    return raw


def parse_tlv(d, a, b):
    rec = Rec()
    p = a
    while p + 4 <= b:
        tag, typ = struct.unpack('>HH', d[p:p+4])
        base, has_ts, is_arr = typ & 0xff, bool(typ & 0x800), bool(typ & 0x400)
        p += 4
        if is_arr:
            cnt = struct.unpack('>I', d[p:p+4])[0]
            p += 4
            if base in (5, 6, 7):
                val = []
                for _ in range(cnt):
                    n = struct.unpack('>I', d[p:p+4])[0]
                    q = p + 4
                    p = q + n
                    if base == 5:
                        val.append(d[q:p].decode('utf-8', 'replace'))
                    elif base == 6:
                        val.append(d[q:p])
                    else:
                        val.append(parse_tlv(d, q, p))
            elif base in FIX:
                sz = FIX[base]
                val = [_scalar(base, d[p+i*sz:p+(i+1)*sz]) for i in range(cnt)]
                p += sz * cnt
            else:
                raise ValueError(f'unknown array type {typ:#x} at {p:#x}')
        elif base in FIX:
            val = _scalar(base, d[p:p+FIX[base]])
            p += FIX[base]
        elif base in (5, 6, 7):
            n = struct.unpack('>I', d[p:p+4])[0]
            q = p + 4
            p = q + n
            if base == 5:
                val = d[q:p].decode('utf-8', 'replace')
            elif base == 6:
                val = (q, p)  # binary: (start, end) offsets
            else:
                val = parse_tlv(d, q, p)
        elif base == 0x13:
            n = struct.unpack('>Q', d[p:p+8])[0]
            val = (p + 8, p + 8 + n)
            p += 8 + n
        else:
            raise ValueError(f'unknown type {typ:#x} at {p-4:#x}')
        if has_ts:
            p += 8
        rec.setdefault(tag, val)
    return rec


# --------------------------------------------------------------------------
# Noteful structures
# --------------------------------------------------------------------------
def read_index(d):
    if d[:4] != MAGIC or d[-16:-12] != MAGIC:
        raise ValueError('this does not look like a .noteful file')
    off, ln = struct.unpack('>QI', d[-12:])
    idx = parse_tlv(d, off, off + ln)
    keys, offs, lens = idx[10], idx[11], idx[12]
    return {k: (o, o + n) for k, o, n in zip(keys, offs, lens)}


def parse_strokes(d, a, b):
    """Ink: f1 02 = color + tool record, f1 01 = stroke record.

    Tool 1 is the highlighter. Its points are (x, y), without pressure.
    """
    strokes = []
    color = (0, 0, 0, 1)
    highlighter = False
    p = a
    while p + 2 <= b:
        m = d[p:p+2]
        if m == b'\xf1\x02':
            color = struct.unpack('>4d', d[p+2:p+34])
            highlighter = struct.unpack('>H', d[p+34:p+36])[0] == 1
            p += 44
        elif m == b'\xf1\x01':
            width = struct.unpack('>d', d[p+40:p+48])[0]
            n = struct.unpack('>I', d[p+52:p+56])[0]
            q = p + 56
            pts = []
            dim = 2 if highlighter else 3  # values per point: x, y[, pressure]
            if n <= 4:  # raw float32 values
                for i in range(n):
                    pts.append(struct.unpack_from(f'>{dim}f', d, q + 4 * dim * i))
                p = q + 4 * dim * n
            else:  # packed: (min, range) per value + 16-bit normalized points
                box = struct.unpack_from(f'>{2 * dim}f', d, q)
                q += 8 * dim
                for i in range(n):
                    raw = struct.unpack_from(f'>{dim}H', d, q + 2 * dim * i)
                    pts.append(tuple(box[2*j] + box[2*j+1] * v / 65535 for j, v in enumerate(raw)))
                p = q + 2 * dim * n
            if highlighter:
                pts = [(x, y, 1.0) for x, y in pts]
            strokes.append({'color': color, 'width': width, 'points': pts,
                            'highlighter': highlighter})
        else:
            print(f'  warning: unrecognized stroke data at {p:#x}, rest of page skipped', file=sys.stderr)
            break
    return strokes


def parse_shapes(rec):
    shapes = []
    cont = rec.get(5)
    if not isinstance(cont, Rec):
        return shapes
    for item in cont.get(0, []):
        try:
            # frame: center x, center y, width, height, rotation (radians)
            cx, cy, fw, fh, rot = (list(item[2][1]) + [0.0] * 5)[:5]
            body = item[6]
            kind = body.get(1)
            style = body.get(7, Rec())
            col = style.get(7, Rec()).get(0, [0, 0, 0, 1])
            width = style.get(2, 1.0)
            geom = body.get(13, Rec()).get(1, [])
            pts = [(geom[i], geom[i+1]) for i in range(0, len(geom) - 1, 2)]
            closed = False
            if not pts:
                # kind 3 = rectangle; other kinds without geometry fall back to their frame
                if kind != 3:
                    print(f'  warning: unknown shape kind {kind}, drawn as a rectangle', file=sys.stderr)
                pts = [(0, 0), (fw, 0), (fw, fh), (0, fh)]
                closed = True
            pts = [(x - fw / 2, y - fh / 2) for x, y in pts]
            if rot:
                c, s = math.cos(rot), math.sin(rot)
                pts = [(x * c - y * s, x * s + y * c) for x, y in pts]
            pts = [(cx + x, cy + y) for x, y in pts]
            if len(pts) >= 2:
                shapes.append({'color': tuple(col), 'width': width, 'points': pts,
                               'closed': closed, 'kind': kind})
        except (KeyError, IndexError, TypeError):
            print('  warning: could not read a shape, skipped', file=sys.stderr)
    return shapes


def load_notebook(d):
    index = read_index(d)
    doc_key = next(k for k in index if k.startswith('d:'))
    a, b = index[doc_key]
    docrec = parse_tlv(d, a, b)
    pages = []
    # Records are stored in arbitrary order; tag 5 is a sort key (plain ASCII order).
    for pg in sorted(docrec[2][0], key=lambda pg: pg.get(5, '')):
        info = pg.get(4, Rec())
        ann_key = pg.get(2, Rec()).get(0, '')
        strokes, shapes = [], []
        if ann_key and ann_key in index:
            aa, ab = index[ann_key]
            ann = parse_tlv(d, aa, ab)
            if 2 in ann:
                strokes = parse_strokes(d, *ann[2])
            shapes = parse_shapes(ann)
            extra = set(ann) - {1, 2, 3, 4, 5}
            if extra:
                print(f'  note: page has unsupported object types (tags {sorted(extra)})', file=sys.stderr)
        pdf_key = info.get(4, '')
        pages.append({
            'size': info.get(1, (1091.42, 1543.52)),
            'pdf': d[index[pdf_key][0]:index[pdf_key][1]] if pdf_key in index else None,
            'pdf_key': pdf_key,
            'pdf_page': info.get(3, 0),
            'strokes': strokes,
            'shapes': shapes,
        })
    return pages


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------
def set_multiply(page, opacity):
    """Make the graphics state PyMuPDF created for this stroke opacity use Multiply."""
    doc, xref, path = page.parent, page.xref, ''
    for key in ('Resources', 'ExtGState'):  # either may be an indirect object
        path = f'{path}/{key}' if path else key
        kind, value = doc.xref_get_key(xref, path)
        if kind == 'xref':
            xref, path = int(value.split()[0]), ''
    name = f'fitzca{round(opacity * 100):02d}99'
    path = f'{path}/{name}' if path else name
    kind, value = doc.xref_get_key(xref, path)
    if kind == 'xref':
        xref, path = int(value.split()[0]), ''
    elif kind != 'dict':
        return  # other PyMuPDF naming: still translucent, just not multiplied
    doc.xref_set_key(xref, f'{path}/BM' if path else 'BM', '/Multiply')


def draw_highlight(page, pts, color, width, k):
    """One translucent path of constant width that keeps the text below readable."""
    pts = [(x * k, y * k) for x, y, _ in pts]
    if len(pts) == 1:
        pts = pts * 2
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(pts, pts[1:])]
    sh = page.new_shape()
    sh.draw_line(pts[0], mids[0])
    for i in range(1, len(pts) - 1):
        sh.draw_curve(mids[i-1], pts[i], mids[i])
    sh.draw_line(mids[-1], pts[-1])
    sh.finish(color=tuple(max(0.0, min(1.0, c)) for c in color[:3]), width=width * k,
              lineCap=1, lineJoin=1, closePath=False, stroke_opacity=HIGHLIGHT_OPACITY)
    sh.commit()
    set_multiply(page, HIGHLIGHT_OPACITY)


def draw_stroke(page, pts, color, width, k, opacity):
    pts = [(x * k, y * k, pr) for x, y, pr in pts]
    rgb = tuple(max(0.0, min(1.0, c)) for c in color[:3])
    if len(pts) == 1:
        pts = pts * 2
    sh = page.new_shape()
    if opacity < 1:  # translucent ink: one piece, constant width
        sh.draw_polyline([(x, y) for x, y, _ in pts])
        sh.finish(color=rgb, width=width * k, lineCap=1, lineJoin=1, closePath=False,
                  stroke_opacity=opacity)
        sh.commit()
        return
    # Midpoint smoothing + pressure-dependent width:
    # p0 -> m01 straight, m(i-1,i) -> m(i,i+1) curve (control p_i), m(n-2,n-1) -> p_last straight
    def wid(pr):
        return width * k * max(0.15, pr)

    n = len(pts)
    mids = [((pts[i][0] + pts[i+1][0]) / 2, (pts[i][1] + pts[i+1][1]) / 2) for i in range(n - 1)]
    pieces = [('l', pts[0][:2], mids[0], pts[0][2])]
    for i in range(1, n - 1):
        pieces.append(('c', mids[i-1], pts[i][:2], mids[i], pts[i][2]))
    pieces.append(('l', mids[-1], pts[-1][:2], pts[-1][2]))
    for pc in pieces:
        if pc[0] == 'l':
            sh.draw_line(pc[1], pc[2])
        else:
            sh.draw_curve(pc[1], pc[2], pc[3])
        sh.finish(color=rgb, width=wid(pc[-1]), lineCap=1, lineJoin=1, closePath=False)
    sh.commit()


def convert(data, out_path):
    """Convert the bytes of a .noteful file to a PDF at out_path."""
    pages = load_notebook(data)
    out = pymupdf.open()
    sources = {}
    for i, pg in enumerate(pages):
        pw, ph = pg['size']
        if pg['pdf'] is not None:
            src = sources.get(pg['pdf_key'])
            if src is None:
                src = sources[pg['pdf_key']] = pymupdf.open(stream=pg['pdf'], filetype='pdf')
            out.insert_pdf(src, from_page=pg['pdf_page'], to_page=pg['pdf_page'])
            page = out[-1]
        else:
            page = out.new_page(width=pw * DEFAULT_PAGE_SCALE, height=ph * DEFAULT_PAGE_SCALE)
        k = page.rect.width / pw
        for s in pg['strokes']:
            if not s['points']:
                continue
            if s['highlighter']:
                draw_highlight(page, s['points'], s['color'], s['width'] * WIDTH_SCALE, k)
                continue
            opacity = s['color'][3] if len(s['color']) > 3 else 1.0
            draw_stroke(page, s['points'], s['color'], s['width'] * WIDTH_SCALE, k, opacity)
        for s in pg['shapes']:
            sh = page.new_shape()
            pts = [(x * k, y * k) for x, y in s['points']]
            sh.draw_polyline(pts + [pts[0]] if s['closed'] else pts)
            sh.finish(color=tuple(s['color'][:3]), width=s['width'] * k, lineCap=1, lineJoin=1,
                      closePath=s['closed'])
            sh.commit()
        print(f'  page {i+1}: {len(pg["strokes"])} strokes, {len(pg["shapes"])} shapes')
    out.save(out_path, garbage=3, deflate=True)
    print(f'-> {out_path}')


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------
def zip_member_path(info):
    """Safe relative path for a zip member (never escapes the output folder)."""
    name = info.filename
    if not info.flag_bits & 0x800:  # name not marked as UTF-8, but it often is
        try:
            name = name.encode('cp437').decode('utf-8')
        except UnicodeError:
            pass
    parts = [re.sub(r'[<>:"|?*\x00-\x1f]', '_', p).rstrip('. ')
             for p in re.split(r'[\\/]', name)]
    return Path(*[p for p in parts if p])


def find_notebooks(path, out_dir=None):
    """Yield (label, read function, output path) for a .noteful or .zip file."""
    path = Path(path)
    if path.suffix.lower() != '.zip':
        yield str(path), path.read_bytes, (out_dir or path.parent) / (path.stem + '.pdf')
        return
    base = out_dir or path.with_suffix('')
    with zipfile.ZipFile(path) as z:
        found = False
        for info in z.infolist():
            rel = zip_member_path(info)
            if (info.is_dir() or rel.suffix.lower() != '.noteful'
                    or rel.name.startswith('._')):  # ._* = macOS metadata
                continue
            found = True
            yield f'{path} > {rel}', partial(z.read, info), base / rel.with_suffix('.pdf')
    if not found:
        raise ValueError('no .noteful files in this zip')


def unique_path(path, used):
    """Avoid two notebooks of the same run overwriting each other."""
    candidate, n = path, 2
    while str(candidate).lower() in used:
        candidate = path.with_name(f'{path.stem} ({n}){path.suffix}')
        n += 1
    used.add(str(candidate).lower())
    return candidate


def ask_path(prompt):
    return input(prompt).strip().strip('"').strip()


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description='Convert Noteful (.noteful) notebooks to PDF.')
    ap.add_argument('files', nargs='*', metavar='file',
                    help='.noteful file(s), or .zip file(s) containing them')
    where = ap.add_mutually_exclusive_group()
    where.add_argument('-o', '--output',
                       help='output PDF path (only with a single .noteful file)')
    where.add_argument('-d', '--output-dir', metavar='DIR',
                       help='folder for the PDFs, created if needed (default: next to each '
                            '.noteful file; for a zip, a folder named after it)')
    where.add_argument('--ask', action='store_true',
                       help='ask where to save, and open that folder when done (Windows)')
    ap.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    args = ap.parse_args()
    files, out_dir = args.files, args.output_dir
    if args.ask:
        if not files:
            name = ask_path('Drag a .noteful or .zip file here and press Enter: ')
            files = [name] if name else []
        if files:
            out_dir = ask_path('Save PDFs to which folder? (Enter = next to the input file): ')
    if not files:
        ap.error('no input files')
    if args.output and (len(files) > 1 or files[0].lower().endswith('.zip')):
        ap.error('-o/--output needs a single .noteful file; use -d/--output-dir instead')
    out_dir = Path(out_dir).expanduser().resolve() if out_dir else None

    failed, used, folders = 0, set(), []
    for f in files:
        try:
            for label, read, out in find_notebooks(f, out_dir):
                print(label)
                try:
                    out = Path(args.output) if args.output else unique_path(out, used)
                    out = out.resolve()
                    data = read()
                    out.parent.mkdir(parents=True, exist_ok=True)
                    convert(data, out)
                    folders.append(out.parent)
                except Exception as e:  # keep going with the remaining notebooks
                    failed += 1
                    print(f'  error: {e}', file=sys.stderr)
        except Exception as e:  # unreadable zip: keep going with the remaining files
            failed += 1
            print(f'{f}\n  error: {e}', file=sys.stderr)
    print(f'\n{len(folders)} converted, {failed} failed')
    if args.ask and folders and hasattr(os, 'startfile'):
        os.startfile(out_dir or folders[0])
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
