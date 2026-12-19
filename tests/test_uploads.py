import io
import pytest
from uploads import extract_document, validate_collection


def test_text_and_json():
    doc = extract_document('policy.txt', b'Visitors receive a blue access badge.')
    assert doc['doc_id'].startswith('U-')
    assert doc['content'] == 'Visitors receive a blue access badge.'
    assert doc == extract_document('policy.txt', b'Visitors receive a blue access badge.')
    assert 'blue access badge' in extract_document('policy.json', b'{"title":"Badge","content":"Visitors receive a blue access badge."}')['content']


def test_docx():
    from docx import Document
    buf = io.BytesIO()
    d = Document(); d.add_paragraph('Visitors receive a blue access badge.'); d.save(buf)
    assert 'blue access badge' in extract_document('badge.docx', buf.getvalue())['content']


def test_pdf():
    pytest.importorskip("reportlab")
    from reportlab.pdfgen import canvas
    buf = io.BytesIO(); pdf = canvas.Canvas(buf); pdf.drawString(30, 700, 'Visitors receive a blue access badge.'); pdf.save()
    assert 'blue access badge' in extract_document('badge.pdf', buf.getvalue())['content']


@pytest.mark.parametrize('name,data', [('bad.exe', b'foo'), ('empty.txt', b''), ('big.txt', b'x'*8001), ('bad.json', b'bad')])
def test_reject_invalid(name, data):
    with pytest.raises(ValueError): extract_document(name, data)


def test_limit():
    with pytest.raises(ValueError): validate_collection([{'doc_id':'U-example','title':'Example','content':'hello'}]*4)
