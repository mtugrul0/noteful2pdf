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
- Reads notebooks straight from a **`.zip`**, no need to extract it first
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

First download your backup (`.noteful`, or a `.zip` containing `.noteful` files) from Google Drive,
iCloud or Dropbox. A zip does not need to be extracted.

### Windows: drag and drop

This uses the downloaded repository; do the [Without installing](#without-installing) steps once
(on Windows, `py -m pip install -r requirements.txt`).

1. Drop one or more `.noteful` or `.zip` files onto `noteful2pdf.bat`.
2. It asks where to save the PDFs. Type a folder path or drag a folder into the window, or just press
   Enter for the default location.
3. The folder with your PDFs opens when it is done.

### Terminal

```bash
# one notebook
noteful2pdf "My Notebook.noteful"

# every notebook in a zip
noteful2pdf backup.zip

# choose the output folder (created if needed)
noteful2pdf backup.zip -d "My PDFs"

# choose the output file name (single .noteful only)
noteful2pdf "My Notebook.noteful" -o notes.pdf

# several files at once
noteful2pdf first.noteful second.noteful backup.zip

# help
noteful2pdf --help
```

If you didn't install it as a command, run `python3 noteful2pdf.py` instead of `noteful2pdf`
(`py noteful2pdf.py` on Windows).

### Where do the PDFs go?

| Input                 | Default location |
| --------------------- | ---------------- |
| `My Notebook.noteful` | `My Notebook.pdf` in the same folder |
| `backup.zip`          | a `backup` folder next to the zip, keeping the zip's subfolders |

The full path of each PDF is printed as `-> ...`. An existing PDF with the same name is overwritten.

## What is supported

| Content                         | Status |
| ------------------------------- | ------ |
| Imported PDF pages              | ✅ |
| Pen strokes (color, pressure)   | ✅ |
| Lines and rectangles (shapes)   | ✅ |
| Blank pages without a PDF background | ✅ (rendered as blank A4-sized pages) |
| Text boxes                      | ❌ not yet |
| Inserted images / stickers      | ❌ not yet |
| Highlighter                     | ✅ |
| Other shape kinds               | ⚠️ untested |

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
- Page records are stored in arbitrary order. Tag 5 of each record is a sort key (e.g. `+E8C92t`);
  sorting by it in plain ASCII order gives the page order of the notebook.
- Each page record holds the page size (Noteful units, e.g. `1091.42 × 1543.52` for A4), the PDF it
  shows and which page of that PDF.
- Pen strokes are stored in a compact binary stream. A `f1 02` record sets the color (RGBA doubles), and each
  `f1 01` record is a stroke: base width, point count, then either raw `(x, y, pressure)` floats
  (≤ 4 points) or a bounding box plus 16-bit normalized points.
  The `u16` after the color is the tool: `1` is the highlighter, whose points are only `(x, y)`.
- Shapes are TLV records with a frame (center, size, rotation), style (color, width) and geometry.

See the docstring and comments in [`noteful2pdf.py`](noteful2pdf.py) for the details.

## Contributing

Notebooks with other content (text boxes, images, other shapes) will probably need small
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

Metin kutuları ve eklenen resimler henüz desteklenmiyor.

### Windows'ta kullanım (sürükle bırak)

**Bir kez yapılacak hazırlık:** [Python](https://www.python.org/downloads/) kurun, bu depoyu indirin
(Code > Download ZIP) ve klasöre çıkarın. O klasörde terminal açıp şunu çalıştırın:

```powershell
py -m pip install -r requirements.txt
```

**Her seferinde:**

1. Drive/iCloud/Dropbox'tan `.noteful` dosyasını veya içinde `.noteful` olan `.zip`'i indirin.
   Zip'i açmanıza gerek yok.
2. Dosyayı `noteful2pdf.bat` üzerine sürükleyip bırakın. Birden fazla dosya da olur.
3. "Save PDFs to which folder?" sorusuna klasör yolunu yazın ya da klasörü pencereye sürükleyin.
   Varsayılan yer için sadece Enter'a basın.
4. Bitince PDF'lerin olduğu klasör açılır.

### Terminalden kullanım (Linux, macOS, Windows)

[pipx](https://pipx.pypa.io/) ile bir kez kurun (Ubuntu'da önce `sudo apt install pipx && pipx ensurepath`):

```bash
pipx install git+https://github.com/mtugrul0/noteful2pdf.git
```

```bash
# tek defter
noteful2pdf "Defterim.noteful"

# zip'in içindeki bütün defterler
noteful2pdf yedek.zip

# çıktı klasörünü seçmek (yoksa oluşturulur)
noteful2pdf yedek.zip -d "Notlarım"

# PDF'in adını seçmek (yalnızca tek .noteful için)
noteful2pdf "Defterim.noteful" -o notlar.pdf
```

Komut olarak kurmadıysanız `noteful2pdf` yerine `python3 noteful2pdf.py` (Windows'ta `py noteful2pdf.py`) yazın.

### PDF nereye çıkar?

| Verdiğiniz dosya    | Varsayılan yer |
| ------------------- | -------------- |
| `Defterim.noteful`  | aynı klasörde `Defterim.pdf` |
| `yedek.zip`         | zip'in yanında `yedek` klasörü; zip'teki alt klasörler korunur |

Her PDF'in tam yolu ekranda `-> ...` satırında yazar. Aynı adlı bir PDF varsa üzerine yazılır.
