"""Build the Vietnamese result report from the fresh run logs."""
from collections import Counter, defaultdict
from itertools import product
import json
from math import exp, log
from pathlib import Path
from statistics import median

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "logs"
NAMES = {
    "baby": "baby.txt",
    "syn_4000x40_s42": "4.000 × 40",
    "syn_250x640_s42": "250 × 640",
    "BIBLE_16": "BIBLE-16",
    "Leviathan_16": "Leviathan-16",
    "Kosarak10k_16": "Kosarak10k-16",
    "SIGN_16": "SIGN-16",
    "Yoochoose_16": "Yoochoose-16",
}
GAPS = ((0, 0), (0, 3), (1, 5))
KS = (10, 50, 100)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def lines(path):
    return [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines() if row.strip()]


def vi(value, decimals=2):
    if value is None:
        return "—"
    return f"{value:,.{decimals}f}".replace(",", "~").replace(".", ",").replace("~", ".")


def gmean(values):
    return exp(sum(log(v) for v in values) / len(values)) if values else None


def rate(r, key):
    return r["reductions"].get(key)


def m(r, label, key):
    return r["summary"][label]["median"].get(key)


def show_dataset(name):
    return NAMES.get(name, name.replace("syn_", "").replace("_s", " seed "))


def ident(r):
    return f"{show_dataset(r['dataset'])}, k = {r['k']}, gap {r['gap']}"


def chart(rows):
    lookup = {(r["dataset"], tuple(r["gap"]), r["k"]): rate(r, "speedup") for r in rows}
    image = Image.new("RGB", (1560, 670), "white")
    draw = ImageDraw.Draw(image)
    fonts = Path("C:/Windows/Fonts")
    regular = ImageFont.truetype(str(fonts / "arial.ttf"), 27)
    bold = ImageFont.truetype(str(fonts / "arialbd.ttf"), 27)
    legend = ImageFont.truetype(str(fonts / "arial.ttf"), 24)
    left, cell, stride_y = 238, 143, 61
    top = 104

    for g, pair in enumerate(GAPS):
        mid = left + (g * 3 + 1.5) * cell
        draw.text((mid, 30), f"gap [{pair[0]}, {pair[1]}]", font=bold, fill="#17212a", anchor="mm")
    for j, k in enumerate(KS * 3):
        x = left + (j + 0.5) * cell
        draw.text((x, 75), f"k = {k}", font=regular, fill="#273744", anchor="mm")
    colors = ("#f1c8b6", "#f8dfd3", "#f0f1f2", "#d7eaf5", "#a9d0e7")

    for i, (name, label) in enumerate(NAMES.items()):
        y = top + i * stride_y
        draw.text((left - 15, y + stride_y / 2), label, font=bold, fill="#18262f", anchor="rm")
        for j, (gap, k) in enumerate(product(GAPS, KS)):
            ratio = lookup.get((name, gap, k))
            if ratio is None:
                fill = "#f5f5f5"
            else:
                group = 0 if ratio < 0.85 else 1 if ratio < 0.95 else 2 if ratio <= 1.05 else 3 if ratio <= 1.15 else 4
                fill = colors[group]
            x = left + j * cell
            draw.rounded_rectangle((x + 4, y + 4, x + cell - 4, y + stride_y - 4), radius=7, fill=fill)
            draw.text((x + cell / 2, y + stride_y / 2), vi(ratio) + ("×" if ratio is not None else ""),
                      font=regular, fill="#14232e", anchor="mm")
    for column in (3, 6):
        x = left + column * cell
        draw.line((x, 54, x, 593), fill="#a8b4bc", width=2)
    for idx, (fill, label) in enumerate(((colors[1], "H chậm hơn"), (colors[2], "0,95–1,05×"), (colors[3], "H nhanh hơn"))):
        x = 330 + idx * 330
        draw.rounded_rectangle((x, 623, x + 37, 646), radius=4, fill=fill)
        draw.text((x + 50, 634), label, fill="#293b46", font=legend, anchor="lm")
    output = ROOT / "toc-do-theo-k-va-gap.png"
    image.save(output)
    return output


def make_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin, sec.bottom_margin = Cm(2.0), Cm(2.0)
    sec.left_margin, sec.right_margin = Cm(2.3), Cm(2.3)
    sec.footer_distance = Cm(1.1)
    for name in ("Normal", "Title", "Heading 1", "Heading 2", "Caption", "List Bullet", "Footer"):
        st = doc.styles[name]
        st.font.name = "Times New Roman"
        st.font.size = Pt(12)
        st.font.color.rgb = RGBColor.from_string("000000")
        font = st.element.xpath("./w:rPr/w:rFonts")[0]
        for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            font.attrib.pop(qn(f"w:{attr}"), None)
        for attr in ("cs", "eastAsia"):
            font.set(qn(f"w:{attr}"), "Times New Roman")
    normal = doc.styles["Normal"]
    normal.paragraph_format.line_spacing = 1.08
    normal.paragraph_format.space_after = Pt(6)
    lang = OxmlElement("w:lang")
    lang.set(qn("w:val"), "vi-VN")
    normal.element.get_or_add_rPr().append(lang)
    for name, size in (("Title", 19), ("Heading 1", 15), ("Heading 2", 13)):
        st = doc.styles[name]
        st.font.size = Pt(size)
        st.font.bold = True
        st.paragraph_format.keep_with_next = True
        st.paragraph_format.space_before = Pt(11 if name != "Title" else 0)
        st.paragraph_format.space_after = Pt(6)
    for border in doc.styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")
    doc.styles["Caption"].font.size = Pt(10.5)
    doc.styles["Caption"].font.italic = True
    doc.styles["Caption"].paragraph_format.keep_with_next = False
    foot = sec.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    f = OxmlElement("w:fldSimple")
    f.set(qn("w:instr"), "PAGE")
    foot._p.append(f)
    doc.core_properties.author = ""
    doc.core_properties.title = "Kết quả thực nghiệm và kiểm chứng tính đúng đắn của HANP-Miner Top-k PAU"
    return doc


def table(doc, headers, rows, widths, sizes=10.5, numeric_columns=()):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for col, width in zip(t.columns, widths):
        col.width = Cm(width)
    pr = t._tbl.tblPr
    bd = OxmlElement("w:tblBorders")
    for side in ("top", "bottom", "left", "right", "insideH", "insideV"):
        edge = OxmlElement("w:" + side)
        edge.set(qn("w:val"), "single")
        edge.set(qn("w:sz"), "5")
        edge.set(qn("w:color"), "D3D8DC")
        bd.append(edge)
    pr.append(bd)
    marg = OxmlElement("w:tblCellMar")
    for side in ("top", "bottom", "left", "right"):
        edge = OxmlElement("w:" + side)
        edge.set(qn("w:w"), "85" if side in ("left", "right") else "65")
        edge.set(qn("w:type"), "dxa")
        marg.append(edge)
    pr.append(marg)

    for i, row in enumerate([headers, *rows]):
        tr = t.rows[0] if i == 0 else t.add_row()
        trpr = tr._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:cantSplit"))
        if i == 0:
            trpr.append(OxmlElement("w:tblHeader"))
        for j, (cell, value, width) in enumerate(zip(tr.cells, row, widths)):
            cell.width = Cm(width)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            p = cell.paragraphs[0]
            if j in numeric_columns:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.06
            p.paragraph_format.keep_with_next = i == 0
            run = p.add_run(str(value))
            run.font.name = "Times New Roman"
            run.font.size = Pt(sizes)
            run.bold = i == 0 or j == 0
            if i == 0:
                s = OxmlElement("w:shd")
                s.set(qn("w:fill"), "EDF1F5")
                cell._tc.get_or_add_tcPr().append(s)
    return t


def paragraph(doc, lead, body, style=None):
    p = doc.add_paragraph(style=style)
    p.add_run(lead + " ").bold = True
    p.add_run(body)
    return p


def cite(doc, label, name, url):
    p = doc.add_paragraph(label + " ")
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), p.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
    run = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = name
    run.append(t)
    h.append(run)
    p._p.append(h)
    return p


def write_report():
    meta = load(LOG / "metadata.json")
    data = load(ROOT / "data" / "manifest.json")
    old = load(ROOT / "scratch" / "topk_au_exhaustive_verification.json")
    flow = load(LOG / "flow-verification.json")
    legacy = load(LOG / "original-crosscheck.json")
    legacy_gap = load(LOG / "original-gap-diagnostic.json")
    tnosp = load(LOG / "tnosp-equal-weights.json")
    fresh = lines(LOG / "cases.jsonl")
    raw = lines(LOG / "runs.jsonl")
    run_counts = Counter(r["status"] for r in raw if r["role"] == "measurement")
    families = defaultdict(list)
    for row in fresh:
        families[row["group"]].append(row)
    main = families["main"]
    complete = [r for r in main if r["complete"] and r["all_match"]]
    speed = [rate(r, "speedup") for r in complete if rate(r, "speedup") is not None]
    call_reductions = [rate(r, "seq_calls_reduction_pct") for r in complete if rate(r, "seq_calls_reduction_pct") is not None]
    wins = sum(r > 1.05 for r in speed)
    losses = sum(r < .95 for r in speed)
    ties = len(speed) - wins - losses
    best = max(complete, key=lambda r: rate(r, "speedup"))
    worst = min(complete, key=lambda r: rate(r, "speedup"))
    most_calls = max((r for r in complete if rate(r, "seq_calls_reduction_pct") is not None),
                     key=lambda r: rate(r, "seq_calls_reduction_pct"))
    reference_cases = legacy.get("cases", [])
    old_pass = sum(not r["mismatches"] for r in old["cases"])
    flow_checks = flow["checks"]
    failures = [r for r in flow["cases"] if r["mismatches"]]
    numeric_bad = [r for r in flow["numeric_probes"] if any(not x["match"] for x in r["results"].values())]
    verified_main = sum(r["all_match"] for r in main)
    measured_cases = sum(not r.get("reused_from") for r in fresh)
    derived_cases = len(fresh) - measured_cases

    doc = make_document()
    doc.add_paragraph("Kết quả thực nghiệm và kiểm chứng tính đúng đắn của HANP-Miner Top-k PAU", "Title")
    doc.add_paragraph("Báo cáo bổ sung cho đề cương GH02")
    paragraph(
        doc, "Kết luận.",
        f"Hai cấu hình cận trả cùng danh sách Top-k theo PAU ở {verified_main}/{len(main)} cấu hình chính. "
        f"Tỷ số thời gian nội bộ U × wmax/H có trung bình nhân {vi(gmean(speed), 3)}×. "
        f"Trong {len(speed)} cấu hình đo đủ lượt, {wins} nhanh hơn, {losses} chậm hơn và {ties} nằm trong dải 0,95–1,05×. "
        f"Cận H giảm tối đa {vi(rate(most_calls, 'seq_calls_reduction_pct'))}% số lượt gọi bộ đếm trên ma trận chính."
    )
    paragraph(
        doc, "Phạm vi kết luận.",
        f"Bộ đối chứng luồng cực đại có {vi(flow_checks.get('workloads', 0), 0)} ca "
        f"với {vi(flow_checks.get('cli_comparisons', 0), 0)} lượt so kết quả, "
        f"ghi nhận {len(failures)} ca sai khác trong các bộ kiểm thử thông thường. "
        f"Kiểm tra số học biên phát hiện {len(numeric_bad)} ca mà chương trình chấp nhận đầu vào nhưng in sai PAU. "
        "Kết luận thực nghiệm áp dụng cho các bộ dữ liệu và bảng trọng số đã đo."
    )

    doc.add_heading("1. Dữ liệu và phương pháp đo", level=1)
    doc.add_paragraph(
        "So sánh hai tùy chọn --bound wmax và --bound h của cùng bản C++ ở chế độ dfom_full, "
        "cùng chỉ mục vị trí, bộ đếm, quy tắc đồng hạng và nén support. Bản h dùng cận theo độ dài và dừng sinh mẫu sau H. "
        "Ma trận chính dùng k ∈ {10, 50, 100} và gap ∈ {[0, 0], [0, 3], [1, 5]}. "
        "PAU được làm tròn 9 chữ số theo quy tắc nửa lên, rồi xếp tiếp theo support giảm dần và thứ tự từ điển tăng dần."
    )
    table(doc, ("Tập dữ liệu", "Nguồn", "Số chuỗi", "Số vị trí", "Dài nhất", "Bảng chữ"),
          [(label, {"real_native":"Gốc", "synthetic":"Tổng hợp", "real_encoded":"SPMF đã mã hóa"}[data[name]["kind"]],
            vi(data[name]["num_sequences"], 0), vi(data[name]["positions"], 0),
            vi(data[name]["max_length"], 0), len(data[name]["alphabet"])) for name, label in NAMES.items()],
          (3.2, 4.0, 2.3, 2.6, 2.2, 2.1), numeric_columns=(2, 3, 4, 5))
    p = doc.add_paragraph(
        "baby.txt dùng bảng sales. Hai bộ tổng hợp dùng bảng chữ 8 ký hiệu, seed 42 và trọng số 0,5–10. "
        "Năm bộ SPMF dùng mẫu hàng seed 20270101 trong nhóm có tối đa 128 vị trí. "
        "Mỗi dòng giữ nguyên thứ tự token và số vị trí. Tám mã phổ biến nhất giữ ký hiệu riêng, phần còn lại ánh xạ "
        "vào tám ký hiệu bằng hàm băm cố định. Giá trị lợi ích gốc được thay bằng trọng số ký hiệu cố định 0,5–10. "
        "Diễn giải các hàng SPMF theo dữ liệu đã mã hóa."
    )
    p.paragraph_format.space_before = Pt(6)
    doc.add_paragraph(
        f"Chạy trên Windows với Intel Core i5-12450HX, g++ 16.1.0, C++17 và -O2. "
        f"Mỗi cấu hình có 1 lượt khởi động và {meta['repeats']} lượt đo trong tiến trình mới, luân phiên thứ tự các bản. "
        "Thời gian nội bộ gồm đọc dữ liệu, xây chỉ mục, khai thác và sắp xếp. Thời gian toàn tiến trình gồm cả khởi chạy "
        "và xuất kết quả. RAM đỉnh là Peak Working Set theo MiB. Giới hạn mỗi tiến trình là 180 giây và ngưỡng "
        "đánh dấu RAM là 4.096 MiB theo số đo sau khi chạy. Báo cáo dùng trung vị và khoảng tứ phân vị (IQR)."
    )
    if set(run_counts) == {"ok"}:
        status_text = f"{vi(run_counts['ok'], 0)} lượt đo thành công"
    else:
        status_text = ", ".join(f"{vi(n, 0)} lượt {key}" for key, n in sorted(run_counts.items()))
    p = doc.add_paragraph(
        f"Log ghi {vi(measured_cases, 0)} cấu hình đo trực tiếp, {derived_cases} cấu hình dùng lại phép đo "
        f"tương ứng và {status_text}. Có {sum(r['all_match'] for r in fresh)}/{len(fresh)} cấu hình khớp đầu ra."
    )
    p.paragraph_format.keep_together = True

    doc.add_heading("2. Chứng minh và kiểm chứng tính đúng đắn", level=1)
    paragraph(
        doc, "Support.",
        "Đồ thị phân tầng có một đỉnh cho mỗi cặp (chỉ số mẫu, vị trí khớp). Nối hai tầng kề nhau khi số vị trí xen giữa "
        "nằm trong [gmin, gmax]. "
        "Tách từng đỉnh thành cạnh dung lượng 1. Mỗi lần xuất hiện là một đường từ nguồn tới đích, "
        "và các đường không dùng chung đỉnh tương ứng với các lần xuất hiện tương thích. "
        "Tính nguyên của luồng cho phép đồng nhất support tối đa với giá trị luồng cực đại. "
        "Gọi W(P) là tổng trọng số của các ký hiệu trong P. Điểm PAU(P) bằng support(P) × W(P)/|P|. "
        "Bộ đối chứng dùng luồng cực đại để tính support trước khi tính PAU theo công thức."
    )
    paragraph(
        doc, "Cận và phép nối.",
        "Chiếu lần xuất hiện xuống đoạn con liền khối giữ nguyên gap và tính không chồng lấp tại từng tầng. "
        "Vì vậy U = Σᵢ min(supᵢ(tiền tố), supᵢ(hậu tố)) chặn support của P và mọi mở rộng liền khối. "
        "Mỗi lần xuất hiện dài m cần đoạn bao ít nhất 1 + (m − 1)(gmin + 1) vị trí. Do đó "
        "H = 1 + ⌊(Lmax − 1)/(gmin + 1)⌋ chặn độ dài mọi mẫu có support dương. "
        "Với t ≥ m, trọng số trung bình của mở rộng không vượt wmax − (m·wmax − W(P))/t. "
        "Biểu thức tăng hoặc giữ nguyên theo t, nên cận nhánh B_H = U × [W(P) + (H − m)·wmax]/H. "
        "Với U dương, tỷ số B_H/(U·wmax) bằng 1 − (m/H)·[1 − W(P)/(m·wmax)]. "
        "Cận có xu hướng sát cận gốc khi H lớn hơn nhiều so với m, và hai giá trị bằng nhau khi mọi trọng số bằng nhau."
    )
    paragraph(
        doc, "Ngưỡng động và dừng sớm.",
        "Khi heap đủ k mẫu, τ là PAU đã làm tròn tại hạng k và không giảm. "
        "Quy tắc làm tròn nửa lên đơn điệu. Cận dưới τ cho phép bỏ cả nhánh, còn trường hợp bằng τ phải giữ để xét đồng hạng. "
        "Trong khi đếm, support đã xác nhận cộng tổng cận các chuỗi chưa xét vẫn là cận trên. "
        "Nếu P cần thiết để nối thành một mẫu Top-k cuối cùng, cận của P ít nhất bằng PAU của mẫu đó, "
        "nên P được giữ. Quy nạp theo độ dài rồi áp dụng bất biến heap cho đầu ra đúng và đủ, với số học chính xác."
    )
    table(doc, ("Phép kiểm tra", "Quy mô", "Kết quả"),
          [
              ("Đếm support từ bộ vét cạn hiện có",
               f"{vi(old['counter_oracle']['checked'], 0)} bộ (chuỗi, mẫu, gap) × 3 bộ đếm",
               f"{old['counter_oracle']['mismatches']} ca sai khác"),
              ("Top-k PAU vét cạn hiện có", f"{len(old['cases'])} ca × 12 cấu hình",
               f"{old_pass}/{len(old['cases'])} ca khớp"),
              ("Đối chứng luồng cực đại mới",
               f"{vi(flow_checks['workloads'], 0)} đầu vào, {vi(flow_checks['cli_comparisons'], 0)} lượt so",
               f"{len(failures)} ca sai khác"),
              ("Cận ứng viên và nhánh bằng số hữu tỉ",
               f"{vi(flow_checks['candidate_bounds'], 0)} cận ứng viên, {vi(flow_checks['branch_bounds'], 0)} cận nhánh",
               "Đều thỏa bất đẳng thức"),
              ("Cận từng chuỗi và khi đếm dở",
               f"{vi(flow_checks['sequence_bound_checks'], 0)} cận chuỗi, {vi(flow_checks['early_stop_states'], 0)} trạng thái",
               "Đều thỏa bất đẳng thức"),
              ("TNOSP với trọng số đồng nhất",
               f"{len(tnosp)} cấu hình trên 8 tập dữ liệu",
               f"{sum(c['match'] for c in tnosp)}/{len(tnosp)} danh sách khớp"),
              ("HANP-Miner chế độ ngưỡng",
               f"{len(reference_cases)} ca nhỏ với bảng trọng số tương thích",
               f"Bản gốc {sum(c['original_match'] for c in reference_cases)}/{len(reference_cases)}. "
               f"Bản Top-k chế độ ngưỡng {sum(c['modern_match'] for c in reference_cases)}/{len(reference_cases)}."),
          ], (5.15, 6.25, 5.0))
    p = doc.add_paragraph(
        "Các ca bắt buộc đã khớp gồm AAA → support(AA) = 2 tại gap [0, 0], ABB → B đứng trước A do support, "
        "BA → A đứng đầu theo thứ tự từ điển, và ABABCC → B (16), AB (10) với k = 2. "
        "Luồng cực đại được chạy thêm trên tất cả chuỗi nhị phân dài 1–6, cơ sở nhiều chuỗi ngẫu nhiên "
        "và lát cắt từ cả tám tập trong ma trận chính. "
        "Đối chiếu theo ngưỡng dùng minPAU nguyên xác định hồi cứu từ đối chứng và so tập mẫu tại ngưỡng đó. "
        "Bản gốc được biên dịch từ bản sao có thêm khai báo biến i tại hai vòng lặp để tương thích với GCC."
    )
    p.paragraph_format.space_before = Pt(6)
    if any(not r["original_match"] for r in reference_cases):
        p = doc.add_paragraph(
            "Bản ngưỡng gốc trả thừa ct, gct và tct ở ca gap [0, 3], minPAU = 14, "
            "và trả thừa gct, ggt và tt ở ca gap [1, 5], minPAU = 9. Chẳng hạn PAU chính xác của ct "
            "ở ca đầu là 10. Kiểm tra bản sao cho thấy vòng dò vị trí con có thể xét chỉ số sau cuối chuỗi. "
            f"Khi chặn chỉ số này tại biên chuỗi, bản sao khớp {sum(r['clip_match'] for r in legacy_gap['cases'])}"
            f"/{len(legacy_gap['cases'])} ca. Log chẩn đoán lưu riêng hai đối chiếu."
        )
        p.paragraph_format.keep_together = True
    doc.add_heading("Giới hạn số học phát hiện khi thử biên", level=2)
    for item in numeric_bad:
        a = item["results"]["h"]
        expected = item["expected"][0]
        displayed = a["actual"][0] if a["actual"] else None
        doc.add_paragraph(
            f"Ca {item['probe']} có trọng số {', '.join(k + '=' + v for k, v in item['weights'].items())}. "
            f"Mẫu hạng 1 theo đối chứng là {expected[0]} với PAU {expected[1]}. "
            f"Bản h xuất {displayed[0]} với PAU {displayed[1]}." if displayed else
            f"Ca {item['probe']} không có đầu ra hợp lệ. Chi tiết ở logs/flow-verification.json."
        )
    if numeric_bad:
        doc.add_paragraph(
            "Hàm định dạng hiện ép phần nguyên của PAU xuống số 64 bit. "
            "Phép nhân trung gian dùng số nguyên 128 bit và có thể tràn khi trộn trọng số lớn với bảng có 12 chữ số lẻ. "
            "Bộ đọc chỉ nhận tối đa 12 chữ số lẻ có nghĩa trong mỗi trọng số. "
            "Hai chế độ dùng chung đường số học này. Cần phát hiện miền nguy cơ hoặc mở rộng số học trước khi khẳng định đúng "
            "trên toàn bộ miền trọng số dương hữu hạn."
        )
        doc.add_paragraph(
            "Có thể kiểm tra điều kiện đủ trước khi chạy. Gọi N là tổng số vị trí, S là hệ số quy đồng trọng số "
            "và Wmax là trọng số lớn nhất sau quy đồng. Với các phép tính PAU hiện tại, "
            "2·N·H·Wmax·10⁹ + H·S phải nhỏ hơn 2¹²⁸ để tránh tràn tử số. "
            "PAU đã làm tròn của N·Wmax/S phải có phần nguyên nhỏ hơn 2⁶⁴ để định dạng đúng. "
            "Đồng thời cần bảo đảm kích thước dữ liệu và gap nằm trong miền an toàn của chỉ số và support kiểu int."
        )

    doc.add_heading("3. Thực nghiệm so sánh hai cận", level=1)
    doc.add_paragraph(
        f"Trung vị tỷ số wmax/H là {vi(median(speed), 3)}×. Giảm lượt gọi bộ đếm có trung vị "
        f"{vi(median(call_reductions))}% trên các cấu hình có số lượt đếm dương. "
        f"Mức tăng tốc lớn nhất trong ma trận là {vi(rate(best, 'speedup'))}× ({ident(best)}). "
        f"Tỷ số thấp nhất là {vi(rate(worst, 'speedup'))}× ({ident(worst)}). "
        "Dải 0,95–1,05× dùng để mô tả chênh lệch nhỏ trong số liệu, với IQR lưu kèm từng cấu hình."
    )
    candidate_reductions = [rate(r, "cands_reduction_pct") or 0 for r in complete]
    ram_changes = [rate(r, "peak_ram_delta_mib") or 0 for r in complete]
    doc.add_paragraph(
        f"Cận H giảm lượt gọi bộ đếm ở {sum(x > 0 for x in call_reductions)}/{len(complete)} cấu hình, "
        f"và giảm số ứng viên sinh ra ở {sum(x > 0 for x in candidate_reductions)}/{len(complete)} cấu hình. "
        f"Chênh lệch RAM đỉnh H trừ wmax có trung vị {vi(median(ram_changes), 3)} MiB, "
        f"dao động từ {vi(min(ram_changes), 3)} đến {vi(max(ram_changes), 3)} MiB."
    )
    doc.add_paragraph(
        f"Ở {ident(worst)}, H dùng {vi(m(worst,'h','total_ms'))} ms so với {vi(m(worst,'wmax','total_ms'))} ms "
        f"của wmax. IQR lần lượt là {vi(worst['summary']['h']['iqr']['total_ms'])} và "
        f"{vi(worst['summary']['wmax']['iqr']['total_ms'])} ms. So sánh này có thời lượng ngắn và biến động "
        "đáng kể qua các lượt."
    )
    chart_path = chart(main)
    p = doc.add_paragraph()
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_after = Pt(0)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(chart_path), width=Cm(15.8))
    doc.add_paragraph("Hình 1. Trung vị thời gian wmax chia trung vị thời gian H. Ô trên 1× có lợi cho H.", "Caption")
    doc.add_heading("Kết quả đại diện tại k = 50 và gap [0, 3]", level=2)
    reps = [r for r in main if r["k"] == 50 and r["gap"] == [0, 3]]
    table(
        doc, ("Tập dữ liệu", "wmax (ms)", "H (ms)", "wmax/H", "Giảm lượt đếm", "RAM đỉnh wmax/H"),
        [(show_dataset(r["dataset"]), vi(m(r,"wmax","total_ms")), vi(m(r,"h","total_ms")), vi(rate(r,"speedup"),3),
          vi(rate(r,"seq_calls_reduction_pct")) + "%", f"{vi(m(r,'wmax','peak_ram_mb'))}/{vi(m(r,'h','peak_ram_mb'))} MiB") for r in reps],
        (3.05, 2.5, 2.5, 2.0, 2.7, 3.65), numeric_columns=(1,2,3,4,5))
    p = doc.add_paragraph(
        f"Ca giảm lượt đếm nhiều nhất là {ident(most_calls)}. "
        f"Số lượt đếm giảm từ {vi(m(most_calls,'wmax','seq_calls'),0)} xuống {vi(m(most_calls,'h','seq_calls'),0)}. "
        f"Thời gian tương ứng là {vi(m(most_calls,'wmax','total_ms'))} và {vi(m(most_calls,'h','total_ms'))} ms. "
        "Thay đổi số ứng viên, lượt đếm và RAM có thể khác nhau vì mỗi phép cắt tác động tại một giai đoạn của quy trình."
    )
    p.paragraph_format.space_before = Pt(6)

    baby = next((r for r in reps if r["dataset"] == "baby"), None)
    if baby and "h" in baby["diagnostics"]:
        d = baby["diagnostics"]["h"]
        doc.add_paragraph(
            f"Ở baby.txt với k = 50, gap [0, 3], lượt chạy chẩn đoán có {vi(d.get('bound_checks'),0)} lần so cận. "
            f"Cận H chặt hơn ở {vi(d.get('bound_h_tighter'),0)} lần và lần vượt qua phía cắt ngưỡng tăng thêm "
            f"{vi(d.get('bound_extra_pruned'),0)}. Tỷ số cận H/cận wmax trung bình là {vi(d.get('bound_ratio_avg'),4)}. "
            "Lượt đo chẩn đoán có bộ đếm thời gian chi tiết, được lưu riêng."
        )

    doc.add_heading("4. Khả năng mở rộng và đo từng thành phần", level=1)
    doc.add_heading("Tăng số chuỗi hoặc độ dài", level=2)
    scale = families["scale"]
    table(doc, ("Trục tăng", "Tập tổng hợp", "Vị trí", "wmax (ms)", "H (ms)", "RAM H (MiB)"),
          [("Số chuỗi" if r["label"] == "nseq" else "Độ dài",
            r["dataset"].replace("syn_", "").replace("_s42", "").replace("x", " × "),
            vi(data[r["dataset"]]["positions"],0), vi(m(r,"wmax","total_ms")), vi(m(r,"h","total_ms")),
            vi(m(r,"h","peak_ram_mb"))) for r in scale],
          (2.6,3.0,2.7,2.7,2.7,2.7), numeric_columns=(2,3,4,5))
    if scale:
        s0 = scale[0]
        nmax = next(r for r in scale if "16000x40" in r["dataset"])
        lmax = scale[-1]
        p = doc.add_paragraph(
            f"Nhánh tăng số chuỗi giữ độ dài 40. Khi tổng dữ liệu tăng 64 lần, median H tăng "
            f"{vi(m(nmax,'h','total_ms') / m(s0,'h','total_ms'))} lần. "
            f"Nhánh tăng độ dài giữ 250 chuỗi. Khi số vị trí tăng 16 lần, median H tăng "
            f"{vi(m(lmax,'h','total_ms') / m(s0,'h','total_ms'))} lần."
        )
        p.paragraph_format.space_before = Pt(6)
    doc.add_heading("Chỉ mục, cận theo chuỗi và dừng sớm", level=2)
    ab = families["ablation"]
    labels = ("dfom_seq", "dfom_idx", "dfom_bound", "dfom_full")
    table(doc, ("Tập dữ liệu", "Cận", "dfom_seq", "dfom_idx", "dfom_bound", "dfom_full"),
          [(show_dataset(r["dataset"]), r["label"], *(vi(m(r, label, "total_ms")) for label in labels)) for r in ab],
          (3.1,1.65,2.85,2.85,3.0,2.95), numeric_columns=(2,3,4,5))
    p = doc.add_paragraph(
        "Đơn vị ms. baby.txt dùng gap [0, 0]. Các tập còn lại dùng gap [0, 3]. Mọi hàng có k = 50. "
        "Bước dfom_seq sang dfom_idx thay cách truy cập vị trí bằng chỉ mục. "
        "Bước dfom_idx sang dfom_bound thêm cận theo chuỗi và giao danh sách support. "
        "Bước dfom_bound sang dfom_full thêm dừng đếm sớm."
    )
    p.paragraph_format.space_before = Pt(6)
    doc.add_heading("Nén danh sách support", level=2)
    compression = families["compression"]
    table(doc, ("Tập dữ liệu", "Cận", "Nén (ms)", "Thô (ms)", "Nén (MiB)", "Thô (MiB)"),
          [(show_dataset(r["dataset"]), r["label"], vi(m(r,"on","total_ms")), vi(m(r,"off","total_ms")),
            vi(m(r,"on","peak_ram_mb")), vi(m(r,"off","peak_ram_mb"))) for r in compression],
          (3.2,1.7,2.85,2.85,2.9,2.9), numeric_columns=(2,3,4,5))
    if compression:
        mem_better = sum(m(r,"on","peak_ram_mb") < m(r,"off","peak_ram_mb") for r in compression
                         if m(r,"off","peak_ram_mb") is not None and m(r,"on","peak_ram_mb") is not None)
        p = doc.add_paragraph(f"Nén giảm RAM đỉnh ở {mem_better}/{len(compression)} so sánh. "
                              "Đọc danh sách nén có thêm chi phí giải mã trong lúc giao danh sách.")
        p.paragraph_format.space_before = Pt(6)

    doc.add_heading("5. Độ nhạy với trọng số, độ lặp và seed", level=1)
    sensitivity = families["repetition"] + families["weights"]
    table(doc, ("Yếu tố", "Giá trị", "wmax (ms)", "H (ms)", "wmax/H", "Giảm lượt đếm"),
          [
              ("Độ lặp" if r["group"] == "repetition" else "Trọng số",
               {"syn_1000x40_s42":"Đều", "rep_medium":"Hai ký hiệu chiếm 50%", "rep_high":"Hai ký hiệu chiếm 70%",
                "uniform":"Đều", "mild_4_5":"max/min 4,5×", "skew_20":"max/min 20×", "extreme_100":"max/min 100×"}.get(
                    r["label"] or r["dataset"], r["label"] or r["dataset"]),
               vi(m(r,"wmax","total_ms")), vi(m(r,"h","total_ms")), vi(rate(r,"speedup"),3),
               vi(rate(r,"seq_calls_reduction_pct")) + "%")
              for r in sensitivity
          ], (2.25,4.5,2.5,2.5,2.0,2.65), numeric_columns=(2,3,4,5))
    p = doc.add_paragraph(
        "Nhóm độ lặp giữ bảng trọng số và thay phân bố ký hiệu. Nhóm trọng số giữ nguyên các chuỗi 1.000 × 40. "
        "Nhãn 50% và 70% là xác suất thiết lập cho hai ký hiệu, tần suất thực tế có trong manifest."
    )
    p.paragraph_format.space_before = Pt(6)
    strong_repeat = next((r for r in families["repetition"] if r["dataset"] == "rep_high" and r["complete"]), None)
    if strong_repeat:
        doc.add_paragraph(
            f"Khi hai ký hiệu có tổng xác suất 70%, H giảm lượt gọi bộ đếm "
            f"{vi(rate(strong_repeat,'seq_calls_reduction_pct'))}% và median thời gian từ "
            f"{vi(m(strong_repeat,'wmax','total_ms')/1000)} xuống "
            f"{vi(m(strong_repeat,'h','total_ms')/1000)} giây, đạt {vi(rate(strong_repeat,'speedup'))}×. "
            "Đây là ca tổng hợp có chủ đích về độ lặp."
        )
    seeds = families["seeds"]
    table(doc, ("Cấu hình", "Seed 42", "Seed 73", "Seed 101"),
          [(f"{name}, gap {gap}, k = {k}",
            *(vi(rate(next(r for r in seeds if r["dataset"] == f"{base}_s{seed}" and r["gap"] == gap and r["k"] == k),
                      "speedup"), 3) + "×" for seed in (42,73,101)))
           for base, name in (("syn_4000x40","4.000 × 40"),("syn_250x640","250 × 640"))
           for gap, k in (([0,3],50),([1,5],100))],
          (8.6,2.6,2.6,2.6), numeric_columns=(1,2,3))
    p = doc.add_paragraph(
        "Các tỷ số lớn hơn 1 có lợi cho H. So sánh seed được thực hiện trên cùng kích thước và cách sinh dữ liệu. "
        "Đầu ra giữa hai cận được đối chiếu trên từng seed."
    )
    p.paragraph_format.space_before = Pt(6)

    doc.add_heading("6. Diễn giải và tái lập", level=1)
    doc.add_paragraph(
        "Cận H được hỗ trợ bởi lập luận chiếu mẫu liền khối và kiểm tra đầu ra với hai bộ đối chứng. "
        "Chi phí chạy chịu ảnh hưởng đồng thời của độ chặt cận, chi phí tính cận, chi phí lập chỉ mục và giao danh sách. "
        "Do đó kết luận hiệu năng cần gắn với k, gap, độ dài chuỗi và phân bố trọng số đã đo. "
        "Với năm bộ SPMF, các kết quả thuộc dữ liệu đã lấy mẫu và mã hóa."
    )
    doc.add_paragraph(
        "Đối chiếu với HANP-Miner gốc dùng các ca nhỏ mà hai bản có cùng bảng trọng số và ngưỡng nguyên. "
        "TNOSP được đối chiếu với trọng số đồng nhất trên tám tập dữ liệu, khi PAU bằng support. "
        "BHAN-Miner được tham chiếu về phương pháp chỉ mục bitmap và cận cắt tỉa. "
        "Đối sánh định lượng với BHAN-Miner cần bản chạy được và quy ước đầu ra tương thích."
    )
    doc.add_paragraph(
        "Hồ sơ tái lập gồm so-sanh-h-wmax.csv cho ma trận chính, bang-ket-qua.csv cho toàn bộ cấu hình, "
        "logs/runs.jsonl theo lượt, logs/cases.jsonl với danh sách "
        "Top-k, IQR và chẩn đoán, data/manifest.json cho dữ liệu và trọng số, cùng các script chạy và kiểm chứng. "
        "Chi tiết lệnh nằm trong Tai-lap.md."
    )
    doc.add_heading("Tài liệu đối chiếu", level=2)
    cite(doc, "Wu và cộng sự (2021). HANP-Miner. Knowledge-Based Systems 229, 107361.",
         "DOI 10.1016/j.knosys.2021.107361", "https://doi.org/10.1016/j.knosys.2021.107361")
    cite(doc, "Chen và cộng sự (2023). Towards Top-K Non-Overlapping Sequential Patterns.",
         "arXiv:2304.11947", "https://arxiv.org/abs/2304.11947")
    cite(doc, "Tang và cộng sự (2027). BHAN-Miner. Expert Systems with Applications 334, 133884.",
         "DOI 10.1016/j.eswa.2026.133884", "https://doi.org/10.1016/j.eswa.2026.133884")
    target = ROOT / "Bao-cao-thuc-nghiem-HANP-Miner.docx"
    doc.save(target)
    overall = dict(main_cases=len(main), main_match=verified_main, main_complete=len(complete),
                   all_cases=len(fresh), all_match=sum(r["all_match"] for r in fresh), new_measured_cases=measured_cases,
                   reused_cases=derived_cases, statuses=run_counts, speedup_geomean=gmean(speed),
                   speedup_median=median(speed), count_fast=wins, count_slow=losses, count_band=ties,
                   best={k: best[k] for k in ("id","reductions","summary")},
                   worst={k: worst[k] for k in ("id","reductions","summary")},
                   most_calls={k: most_calls[k] for k in ("id","reductions","summary")},
                   oracle=flow_checks, numeric_bad=numeric_bad)
    (LOG / "study-overview.json").write_text(json.dumps(overall, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    print(target)


if __name__ == "__main__":
    write_report()

