"""Dựng file Word theo khuôn báo cáo của nhà máy và xuất PDF."""
from __future__ import annotations

import datetime as dt
import io
import os
import shutil
import subprocess
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from matplotlib import font_manager as _fm
_avail = {f.name for f in _fm.fontManager.ttflist}
plt.rcParams["font.family"] = [f for f in ("Arial", "DejaVu Sans") if f in _avail] or ["sans-serif"]
plt.rcParams["axes.spines.top"] = False
plt.rcParams["axes.spines.right"] = False

BLUE = RGBColor(0x0B, 0x4F, 0x8A)
GREY = RGBColor(0x59, 0x59, 0x59)
ACCENT = "#1f6fb2"
MUTED = "#9a9a9a"


def fmt(v, nd=None) -> str:
    """Số kiểu Việt Nam: 46.179 ; 2,785."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "–"
    if isinstance(v, (dt.datetime, pd.Timestamp)):
        return v.strftime("%d/%m %H:%M")
    if not isinstance(v, (int, float)):
        return str(v)
    a = abs(v)
    if nd is None:
        nd = 0 if a >= 1000 else 1 if a >= 100 else 2 if a >= 10 else 3
    s = f"{v:,.{nd}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


class Report:
    def __init__(self, cfg: dict, title: str, subtitle: str = ""):
        self.cfg = cfg
        tpl = cfg["report"].get("template_docx")
        if tpl and os.path.exists(tpl):
            self.doc = Document(tpl)
            body = self.doc.element.body
            for el in list(body):
                if el.tag.endswith("sectPr"):
                    continue
                body.remove(el)
            self.has_template = True
        else:
            self.doc = Document()
            self.has_template = False
            self._default_layout()
        self.title = title
        self.fig_no = 0
        self.tab_no = 0
        self._cover(title, subtitle)

    # ---------------------------------------------------------------- bố cục
    def _default_layout(self):
        sec = self.doc.sections[0]
        sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
        sec.left_margin = sec.right_margin = Cm(2.0)
        sec.top_margin, sec.bottom_margin = Cm(1.8), Cm(1.8)
        st = self.doc.styles["Normal"]
        st.font.name = "Arial"
        st.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
        st.font.size = Pt(10.5)
        st.paragraph_format.space_after = Pt(4)
        for lvl, size in ((1, 14), (2, 12), (3, 11)):
            h = self.doc.styles[f"Heading {lvl}"]
            h.font.name, h.font.size, h.font.bold = "Arial", Pt(size), True
            h.font.color.rgb = BLUE
            h.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
            h.paragraph_format.space_before = Pt(10)
            h.paragraph_format.space_after = Pt(4)
        r = self.cfg["report"]
        hp = sec.header.paragraphs[0]
        hp.text = f"{r['plant']} (PVCFC) · {r['unit']}"
        hp.runs[0].font.size, hp.runs[0].font.color.rgb = Pt(8), GREY
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        run = fp.add_run(f"{self.title if hasattr(self, 'title') else ''}  ·  Trang ")
        self._footer_run = run
        self._field(fp, "PAGE")
        fp.add_run(" / ")
        self._field(fp, "NUMPAGES")
        for rr in fp.runs:
            rr.font.size, rr.font.color.rgb = Pt(8), GREY

    @staticmethod
    def _field(par, code):
        run = par.add_run()
        for tag, text in (("begin", None), (None, code), ("end", None)):
            if tag:
                el = OxmlElement("w:fldChar")
                el.set(qn("w:fldCharType"), tag)
            else:
                el = OxmlElement("w:instrText")
                el.set(qn("xml:space"), "preserve")
                el.text = text
            run._r.append(el)

    def _cover(self, title, subtitle):
        if hasattr(self, "_footer_run"):
            self._footer_run.text = f"{title}  ·  Trang "
        r = self.cfg["report"]
        p = self.doc.add_paragraph()
        run = p.add_run(f"{r['company']} · {r['plant']}")
        run.font.size, run.font.color.rgb, run.bold = Pt(9), GREY, True
        p = self.doc.add_paragraph()
        run = p.add_run(title.upper())
        run.font.size, run.font.color.rgb, run.bold = Pt(17), BLUE, True
        if subtitle:
            p = self.doc.add_paragraph()
            run = p.add_run(subtitle)
            run.font.size, run.font.color.rgb = Pt(11), GREY

    # ---------------------------------------------------------------- nội dung
    def info(self, lines: list[str]):
        t = self.doc.add_table(rows=len(lines), cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, line in enumerate(lines):
            c = t.cell(i, 0)
            c.text = line
            self._shade(c, "EEF3F8")
            for run in c.paragraphs[0].runs:
                run.font.size = Pt(9)
        self.doc.add_paragraph()

    def h1(self, text):
        self.doc.add_heading(text, level=1)

    def h2(self, text):
        self.doc.add_heading(text, level=2)

    def para(self, text, bold_lead: str | None = None, italic=False, size=None):
        p = self.doc.add_paragraph()
        if bold_lead:
            p.add_run(bold_lead + " ").bold = True
        r = p.add_run(text)
        r.italic = italic
        if size:
            r.font.size = Pt(size)
        return p

    def bullets(self, items: list[str]):
        for it in items:
            self.doc.add_paragraph(it, style="List Bullet")

    def kpis(self, items: list[tuple[str, str, str]]):
        """Dãy ô số liệu chính: (giá trị, nhãn, ghi chú)."""
        n = len(items)
        t = self.doc.add_table(rows=1, cols=n)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, (val, label, note) in enumerate(items):
            c = t.cell(0, i)
            self._shade(c, "F2F5F9")
            p = c.paragraphs[0]
            r = p.add_run(val)
            r.bold, r.font.size, r.font.color.rgb = True, Pt(15), BLUE
            p2 = c.add_paragraph()
            r2 = p2.add_run(label)
            r2.bold, r2.font.size = True, Pt(8.5)
            if note:
                p3 = c.add_paragraph()
                r3 = p3.add_run(note)
                r3.font.size, r3.font.color.rgb = Pt(8), GREY
        self.doc.add_paragraph()

    def table(self, df: pd.DataFrame, caption: str | None = None, widths: list[float] | None = None,
              number_cols: dict[str, int] | None = None, font=8.5, highlight=None):
        if caption:
            self.tab_no += 1
            p = self.doc.add_paragraph()
            r = p.add_run(f"Bảng {self.tab_no}. {caption}")
            r.bold, r.font.size = True, Pt(9.5)
        if df is None or df.empty:
            self.para("Không có dữ liệu trong khoảng thời gian này.", italic=True, size=9)
            return
        number_cols = number_cols or {}
        t = self.doc.add_table(rows=1, cols=len(df.columns))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for j, col in enumerate(df.columns):
            c = t.rows[0].cells[j]
            c.text = str(col)
            self._shade(c, "0B4F8A")
            for r in c.paragraphs[0].runs:
                r.bold, r.font.size, r.font.color.rgb = True, Pt(font), RGBColor(255, 255, 255)
        for i, (_, row) in enumerate(df.iterrows()):
            cells = t.add_row().cells
            for j, col in enumerate(df.columns):
                v = row[col]
                txt = fmt(v, number_cols.get(col)) if not isinstance(v, str) else v
                cells[j].text = txt
                para = cells[j].paragraphs[0]
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                for r in para.runs:
                    r.font.size = Pt(font)
                if highlight and highlight(i, col, v):
                    self._shade(cells[j], "FCE4E4")
        self._repeat_header(t.rows[0])
        if not widths:
            wts = []
            for col in df.columns:
                vals = [str(col)] + [fmt(v) if not isinstance(v, str) else v for v in df[col].head(50)]
                wts.append(min(max(max(len(x) for x in vals), 5), 34))
            tot = sum(wts)
            widths = [17.0 * w / tot for w in wts]
        if widths:
            t.autofit = False
            for j, w in enumerate(widths):
                t.columns[j].width = Cm(w)
            for row in t.rows:
                for j, w in enumerate(widths):
                    row.cells[j].width = Cm(w)
        self.doc.add_paragraph()

    def figure(self, fig, caption: str, width_cm=17):
        self.fig_no += 1
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=160, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        self.doc.add_picture(buf, width=Cm(width_cm))
        p = self.doc.add_paragraph()
        r = p.add_run(f"Hình {self.fig_no}. {caption}")
        r.italic, r.font.size, r.font.color.rgb = True, Pt(8.5), GREY

    def page_break(self):
        self.doc.add_page_break()

    # ---------------------------------------------------------------- tiện ích
    @staticmethod
    def _shade(cell, hex_color):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hex_color)
        tcPr.append(shd)

    @staticmethod
    def _repeat_header(row):
        trPr = row._tr.get_or_add_trPr()
        el = OxmlElement("w:tblHeader")
        el.set(qn("w:val"), "true")
        trPr.append(el)

    def save(self, path: str, pdf: bool = True) -> list[str]:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.doc.save(path)
        out = [path]
        if pdf:
            p = to_pdf(path)
            if p:
                out.append(p)
        return out


def to_pdf(docx_path: str) -> str | None:
    pdf = os.path.splitext(docx_path)[0] + ".pdf"
    if sys.platform.startswith("win"):
        try:
            from docx2pdf import convert            # dùng Microsoft Word
            convert(docx_path, pdf)
            return pdf if os.path.exists(pdf) else None
        except Exception:
            pass
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe and sys.platform.startswith("win"):
        for c in (r"C:\Program Files\LibreOffice\program\soffice.exe",
                  r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"):
            if os.path.exists(c):
                exe = c
    if exe:
        subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir",
                        os.path.dirname(os.path.abspath(docx_path)), docx_path],
                       capture_output=True, timeout=180)
        return pdf if os.path.exists(pdf) else None
    return None


# ---------------------------------------------------------------- biểu đồ dùng chung
def trend_chart(series: dict[str, pd.Series], title: str, ylabel: str, accent: str | None = None,
                ref: tuple[float, str] | None = None, events: list[tuple] | None = None, height=3.2):
    fig, ax = plt.subplots(figsize=(10, height))
    for name, s in series.items():
        hi = (accent is None) or (name == accent)
        ax.plot(s.index, s.values, color=ACCENT if hi else MUTED, lw=2 if hi else 1.4, label=name)
    if ref:
        ax.axhline(ref[0], color="#555", ls="--", lw=0.9)
        ax.text(ax.get_xlim()[0], ref[0], f" {ref[1]}", va="bottom", fontsize=8, color="#555")
    for t, label in events or []:
        ax.axvline(t, color="#c0392b", lw=0.8, alpha=0.6)
        ax.text(t, ax.get_ylim()[1], f" {label}", fontsize=7.5, color="#c0392b", va="top", rotation=90)
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
    ax.set_ylabel(ylabel, fontsize=9)
    ax.grid(axis="y", alpha=0.3)
    ax.tick_params(labelsize=8)
    if len(series) > 1:
        ax.legend(fontsize=8, frameon=False, loc="lower left")
    fig.autofmt_xdate()
    return fig
