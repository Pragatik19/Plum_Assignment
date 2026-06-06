"""Generate realistic sample document images for testing the vision OCR path.

Produces a matching prescription + hospital bill for a CONSULTATION claim
(patient Rajesh Kumar / EMP001), mirroring test case TC004 so the extracted
values can be compared against a known-correct answer.

    python scripts/generate_sample_docs.py

Writes JPGs to ../sample_documents/.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent.parent.parent / "sample_documents"
OUT.mkdir(exist_ok=True)

# Try a few common macOS font paths; fall back to PIL's default bitmap font.
_FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial.ttf",
]


def font(size: int, bold: bool = False):
    paths = _FONT_CANDIDATES
    if bold:
        paths = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf"] + paths
    for p in paths:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


W = 850
BLACK = (20, 20, 20)
GRAY = (90, 90, 90)


def _new(height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, height), "white")
    return img, ImageDraw.Draw(img)


def _line(d, y, x0=40, x1=W - 40, color=(180, 180, 180), width=1):
    d.line([(x0, y), (x1, y)], fill=color, width=width)


def make_hospital_bill(
    *,
    filename: str,
    patient: str = "Rajesh Kumar",
    hospital: str = "CITY MEDICAL CENTRE",
    address: str = "12 MG Road, Bengaluru - 560001",
    gstin: str = "29ABCDE1234X1ZX",
    bill_no: str = "CMC/2024/08321",
    stamp_label: str = "CITY MEDICAL",
    blur: bool = False,
):
    img, d = _new(760)
    # Header
    d.text((40, 35), hospital, font=font(30, bold=True), fill=BLACK)
    d.text((40, 78), address, font=font(16), fill=GRAY)
    d.text((40, 100), f"GSTIN: {gstin}   |   Ph: 080-25551234", font=font(16), fill=GRAY)
    _line(d, 135, color=BLACK, width=2)

    d.text((40, 150), "BILL / RECEIPT", font=font(20, bold=True), fill=BLACK)
    d.text((560, 152), f"Bill No: {bill_no}", font=font(15), fill=BLACK)
    d.text((560, 176), "Date: 01-Nov-2024", font=font(15), fill=BLACK)

    d.text((40, 200), f"Patient Name: {patient}", font=font(16), fill=BLACK)
    d.text((40, 224), "Age / Gender: 39 / Male", font=font(16), fill=BLACK)
    d.text((40, 248), "Referring Doctor: Dr. Arun Sharma", font=font(16), fill=BLACK)
    _line(d, 282)

    # Table header
    d.text((40, 295), "DESCRIPTION", font=font(15, bold=True), fill=BLACK)
    d.text((520, 295), "QTY", font=font(15, bold=True), fill=BLACK)
    d.text((600, 295), "RATE", font=font(15, bold=True), fill=BLACK)
    d.text((720, 295), "AMOUNT", font=font(15, bold=True), fill=BLACK)
    _line(d, 320)

    rows = [
        ("Consultation Fee (OPD)", "1", "1000.00", "1000.00"),
        ("CBC (Complete Blood Count)", "1", "300.00", "300.00"),
        ("Dengue NS1 Antigen Test", "1", "200.00", "200.00"),
    ]
    y = 335
    for desc, qty, rate, amt in rows:
        d.text((40, y), desc, font=font(15), fill=BLACK)
        d.text((525, y), qty, font=font(15), fill=BLACK)
        d.text((600, y), rate, font=font(15), fill=BLACK)
        d.text((720, y), amt, font=font(15), fill=BLACK)
        y += 32
    _line(d, y + 6)

    y += 22
    d.text((600, y), "Subtotal:", font=font(15), fill=BLACK)
    d.text((720, y), "1500.00", font=font(15), fill=BLACK)
    y += 28
    d.text((600, y), "GST (0% medical):", font=font(15), fill=BLACK)
    d.text((720, y), "0.00", font=font(15), fill=BLACK)
    y += 28
    d.text((600, y), "TOTAL:", font=font(17, bold=True), fill=BLACK)
    d.text((720, y), "Rs. 1500.00", font=font(17, bold=True), fill=BLACK)

    _line(d, y + 50)
    d.text((40, y + 62), "Payment Mode: UPI", font=font(15), fill=GRAY)
    d.text((40, y + 86), "Received by: R. Nair (Cashier)", font=font(15), fill=GRAY)
    # Fake round stamp
    d.ellipse([(620, y + 55), (760, y + 120)], outline=(40, 80, 160), width=2)
    d.text((642, y + 78), stamp_label, font=font(12), fill=(40, 80, 160))
    d.text((660, y + 95), "PAID", font=font(13, bold=True), fill=(40, 80, 160))

    if blur:
        # Simulate a bad phone photo: heavy blur + low contrast + slight downscale.
        img = img.filter(ImageFilter.GaussianBlur(radius=6))
        img = ImageEnhance.Contrast(img).enhance(0.45)
        img = ImageEnhance.Brightness(img).enhance(1.08)
        small = img.resize((W // 3, 760 // 3))
        img = small.resize((W, 760))
        img.save(OUT / filename, quality=35)
    else:
        img.save(OUT / filename, quality=92)
    return OUT / filename


def make_prescription():
    img, d = _new(680)
    d.text((40, 35), "Dr. Arun Sharma, MBBS, MD (Internal Medicine)", font=font(22, bold=True), fill=BLACK)
    d.text((40, 72), "Reg. No: KA/45678/2015", font=font(15), fill=GRAY)
    d.text((40, 94), "City Medical Centre, 12 MG Road, Bengaluru", font=font(15), fill=GRAY)
    d.text((40, 116), "Ph: +91-80-25551234", font=font(15), fill=GRAY)
    _line(d, 150, color=BLACK, width=2)

    d.text((40, 165), "Patient: Rajesh Kumar", font=font(16), fill=BLACK)
    d.text((560, 165), "Date: 01-Nov-2024", font=font(16), fill=BLACK)
    d.text((40, 190), "Age: 39 years     Gender: M", font=font(16), fill=BLACK)
    d.text((40, 214), "Chief Complaint: Fever since 3 days, body ache", font=font(16), fill=BLACK)
    _line(d, 246)

    d.text((40, 262), "Diagnosis: Viral Fever", font=font(17, bold=True), fill=BLACK)

    d.text((40, 305), "Rx:", font=font(20, bold=True), fill=BLACK)
    d.text((70, 340), "1.  Tab Paracetamol 650mg  -  1-1-1  x 5 days", font=font(16), fill=BLACK)
    d.text((70, 370), "2.  Tab Vitamin C 500mg   -  0-0-1  x 7 days", font=font(16), fill=BLACK)

    d.text((40, 420), "Investigations: CBC, Dengue NS1", font=font(16), fill=BLACK)
    d.text((40, 448), "Follow-up: After 5 days if no improvement", font=font(16), fill=BLACK)

    _line(d, 560)
    d.text((560, 575), "Dr. Arun Sharma", font=font(16), fill=BLACK)
    # Signature scribble
    d.line([(560, 565), (610, 545), (650, 568), (700, 548), (740, 565)], fill=(30, 30, 120), width=2)
    # Registration stamp
    d.rectangle([(40, 560), (250, 615)], outline=(120, 40, 40), width=2)
    d.text((52, 572), "REG. KA/45678/2015", font=font(13, bold=True), fill=(120, 40, 40))
    d.text((52, 592), "City Medical Centre", font=font(12), fill=(120, 40, 40))

    path = OUT / "prescription_rajesh.jpg"
    img.save(path, quality=92)
    return path


if __name__ == "__main__":
    written = [
        make_prescription(),
        # Clean, valid bill (pairs with the prescription -> APPROVED Rs.1350, like TC004).
        make_hospital_bill(filename="hospital_bill_rajesh.jpg"),
        # Blurry/unreadable bill -> exercises the "re-upload this document" gate (TC002).
        make_hospital_bill(filename="blurry_bill_unreadable.jpg", blur=True),
        # Bill for a DIFFERENT patient -> exercises the identity-mismatch gate (TC003).
        make_hospital_bill(filename="bill_different_patient_arjun.jpg", patient="Arjun Mehta"),
        # Network hospital bill -> exercises the network-discount path (like TC010).
        make_hospital_bill(
            filename="hospital_bill_apollo_network.jpg",
            hospital="APOLLO HOSPITALS",
            address="154 Bannerghatta Road, Bengaluru - 560076",
            gstin="29AAACA1234B1Z5",
            bill_no="APL/2024/55120",
            stamp_label="APOLLO HOSP",
        ),
    ]
    print("Wrote:")
    for p in written:
        print(f"  {p}")
