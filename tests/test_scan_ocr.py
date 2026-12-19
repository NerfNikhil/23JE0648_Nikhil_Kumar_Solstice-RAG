import io
import shutil
import pytest
import scan_ocr
from uploads import extract_document

def pdf(scans=1, mixed=False):
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    from PIL import Image, ImageDraw, ImageFont
    buf = io.BytesIO()
    out = canvas.Canvas(buf, pagesize=(600, 800))
    if mixed:
        out.drawString(35, 700, "This page contains normal text.")
        out.showPage()
    image = Image.new("RGB", (1200,1600), "white")
    draw = ImageDraw.Draw(image)
    draw.text((65,160), "The library opens at 9 AM on weekdays.", fill="black",
              font=ImageFont.load_default(size=48))
    for _ in range(scans):
        out.drawImage(ImageReader(image),0,0,600,800)
        out.showPage()
    out.save()
    return buf.getvalue()

@pytest.mark.parametrize("mixed",[False,True])
def test_local_scan(monkeypatch,mixed):
    if not all(shutil.which(cmd) for cmd in ("tesseract","pdftoppm")):
        pytest.skip("Requires Docker OCR tools")
    monkeypatch.setenv("MODE","gemini")
    monkeypatch.setenv("GEMINI_API_KEY","fake")
    def down(image):
        raise TimeoutError()
    monkeypatch.setattr(scan_ocr,"vision",down)
    pages=[]
    doc=extract_document("hours.pdf",pdf(mixed=mixed),ocr_pages=pages)
    assert pages==[{"page":1+int(mixed),"engine":"Tesseract"}]
    assert "9 AM" in doc["content"]
    if mixed:
        assert doc["content"].startswith("This page")

def test_vision(monkeypatch):
    monkeypatch.setenv("MODE","gemini")
    monkeypatch.setenv("GEMINI_API_KEY","fake")
    monkeypatch.setattr(scan_ocr,"command",lambda args,data:b"\x89PNG")
    monkeypatch.setattr(scan_ocr,"vision",lambda image:"Library hours")
    assert extract_document("test.pdf",pdf())["content"]=="Library hours"

def test_page_limit():
    with pytest.raises(ValueError,match="5 scanned"):
        extract_document("test.pdf",pdf(6))

def test_scan_upload_to_answer(monkeypatch):
    if not all(shutil.which(cmd) for cmd in ("tesseract","pdftoppm")):
        pytest.skip("Requires Docker OCR tools")
    from fastapi.testclient import TestClient
    import app
    monkeypatch.setattr(app,"MODE","demo")
    monkeypatch.setenv("MODE","demo")
    monkeypatch.delenv("REDIS_URL",raising=False)
    monkeypatch.setenv("UPLOAD_ADMIN_KEY","test-only")
    with TestClient(app.app) as client:
        response = client.post("/api/documents?filename=hours.pdf",
                               headers={"X-Upload-Key":"test-only"},content=pdf())
        assert response.status_code == 200, response.text
        assert response.json()["ocr_pages"] == [{"page":1,"engine":"Tesseract"}]
        result = client.post("/api/ask",json={"question":"When is the library open on weekdays?"}).json()
        assert "9 AM" in result["answer"]
        assert result["source"]["doc_id"] == response.json()["document"]
