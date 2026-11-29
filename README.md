# noteful2pdf

Convert **Noteful** notebook files (`.noteful`) to **PDF** on your computer, without the iPad.

Noteful can back up notebooks to Google Drive, iCloud or Dropbox as `.noteful` files. Those backups
can only be opened inside the app. If your iPad isn't with you and you didn't export a PDF beforehand,
the notes are stuck. `noteful2pdf` reads the backup file directly and rebuilds the PDF: the original
document pages, with your handwriting and shapes drawn on top.

> 🇹🇷 Türkçe açıklama [aşağıda](#türkçe).

## Features

- Keeps the **original PDF pages** that are embedded in the notebook (text stays sharp and selectable)
- Draws **handwritten pen strokes** with their colors and pressure-based line width, smoothed
- Draws **shapes** (straight lines, rectangles, including rotated ones)
- Uses the **page order from the notebook**, even when pages were reordered in Noteful
- Works on **Linux, macOS and Windows** as a `noteful2pdf` terminal command
- Converts several files at once; Windows users can also drag and drop files onto a `.bat`
- Runs entirely offline: your notes never leave your computer

## Installation

You need [Python 3.9+](https://www.python.org/downloads/). The only dependency,
[PyMuPDF](https://pymupdf.readthedocs.io/), is installed automatically.

### As a command (Linux, macOS, Windows)

Install it once with [pipx](https://pipx.pypa.io/). You then get a `noteful2pdf` command in every terminal:

```bash
pipx install git+https://github.com/mtugrul0/noteful2pdf.git
```

On Debian/Ubuntu, get pipx with `sudo apt install pipx && pipx ensurepath` (then open a new terminal).
Plain `pip install git+https://github.com/mtugrul0/noteful2pdf.git` inside a virtual environment works too.

To update later: `pipx upgrade noteful2pdf`. To remove: `pipx uninstall noteful2pdf`.

### Without installing

```bash
git clone https://github.com/mtugrul0/noteful2pdf.git
cd noteful2pdf
pip install -r requirements.txt
python3 noteful2pdf.py "My Notebook.noteful"
```

## Usage

1. Download the `.noteful` file from your Google Drive / iCloud / Dropbox backup folder.
2. Convert it:

```bash
noteful2pdf "My Notebook.noteful"
```

This writes `My Notebook.pdf` next to the input file.

```bash
# choose the output name
noteful2pdf "My Notebook.noteful" -o notes.pdf

# convert many notebooks at once
noteful2pdf ~/Downloads/*.noteful

# help
noteful2pdf --help
```

If you didn't install it as a command, run `python3 noteful2pdf.py` instead of `noteful2pdf`
(`py noteful2pdf.py` on Windows). On Windows you can also **drag and drop** one or more `.noteful`
files onto `noteful2pdf.bat`.

## What is supported

| Content                         | Status |
| ------------------------------- | ------ |
| Imported PDF pages              | ✅ |
| Pen strokes (color, pressure)   | ✅ |
| Lines and rectangles (shapes)   | ✅ |
| Blank pages without a PDF background | ✅ (rendered as blank A4-sized pages) |
| Text boxes                      | ❌ not yet |
| Inserted images / stickers      | ❌ not yet |
| Highlighter, other shape kinds  | ⚠️ untested |

When a notebook contains something the converter doesn't understand, it prints a warning and keeps
going, so you still get a PDF with everything else.

## How it works

The `.noteful` format is not documented. It was reverse-engineered from a real backup file, and the
output was checked against the page thumbnail that Noteful stores inside the file. In short:

- The file ends with a trailer `aa bb cc de | u64 index offset | u32 index length`.
- The index maps keys to `(offset, length)` blobs inside the file: the document record (`d:<id>`),
  the notebook header (`n:<id>`), and blobs named by UUID: the embedded PDF, a JPEG thumbnail, and
  the annotations of each page.
- Records are tag-length-value (TLV): `u16 tag, u16 type`. Bit `0x400` of the type marks an array,
  bit `0x800` a trailing 8-byte timestamp. Base types include bool, int64, float, double, string,
  binary and nested records.
- Each page record holds the page size (Noteful units, e.g. `1091.42 × 1543.52` for A4), the PDF it
  shows and which page of that PDF.
- Pen strokes are stored in a compact binary stream. A `f1 02` record sets the color (RGBA doubles), and each
  `f1 01` record is a stroke: base width, point count, then either raw `(x, y, pressure)` floats
  (≤ 4 points) or a bounding box plus 16-bit normalized points.
- Shapes are TLV records with a frame (center, size, rotation), style (color, width) and geometry.

See the docstring and comments in [`noteful2pdf.py`](noteful2pdf.py) for the details.

## Contributing

Notebooks with other content (text boxes, images, highlighter, other shapes) will probably need small
additions. Issues and pull requests are welcome. Please **don't attach personal notebooks**
to a public issue. Describe what is on the page, or share a small test notebook made just for that purpose.

## Disclaimer

This is an unofficial tool and is not affiliated with or endorsed by Noteful or its developers.
Because the file format is undocumented, a future Noteful update may change it. Keep your
original `.noteful` files.

## License

[MIT](LICENSE)

---

## Türkçe

**noteful2pdf**, iPad'deki Noteful uygulamasının yedek dosyalarını (`.noteful`) bilgisayarda PDF'e
çevirir. Tablet yanınızda değilse ve önceden PDF olarak dışa aktarmadıysanız, Drive/iCloud'daki
yedek dosyasından notlarınızı geri alabilirsiniz. Orijinal PDF sayfaları korunur. El yazısı notlar
(renk ve kalem basıncıyla) ve şekiller üzerine çizilir.

**Kurulum (Linux, macOS, Windows):** [Python](https://www.python.org/downloads/) ve
[pipx](https://pipx.pypa.io/) kurun (Ubuntu'da: `sudo apt install pipx && pipx ensurepath`), sonra:

```bash
pipx install git+https://github.com/mtugrul0/noteful2pdf.git
```

**Kullanım:**

```bash
noteful2pdf "Defterim.noteful"
```

Kurmadan kullanmak isterseniz depoyu indirip `pip install -r requirements.txt` ve ardından
`python3 noteful2pdf.py "Defterim.noteful"` çalıştırın. Windows'ta `.noteful` dosyalarını `noteful2pdf.bat` dosyasının üzerine sürükleyip bırakmanız da yeterli.
PDF, aynı klasörde oluşur. Metin kutuları ve eklenen resimler henüz desteklenmiyor.
