from unittest.mock import Mock
import pytest
from models import Gemini, Verdict, LineRange
from workflow import build_graph, run, REFUSAL

def ask(first, last):
    reader = Gemini.__new__(Gemini)
    reader.ask = Mock(side_effect=[Verdict(supported=True, passage=1),
                                   LineRange(first=first, last=last)])
    search = Mock()
    search.retrieve.return_value = [dict(id="U-example-0", doc_id="U-example",
        text="Education\nExample Institute of Technology 2023 – 2027\nBTech",
        document_heading="Example Student")]
    return run(build_graph(search, reader), "Which college does Example Student attend?")

def test_college_with_dates():
    assert ask(2,2)["answer"] == "Example Institute of Technology 2023 – 2027"

def test_multiline():
    assert ask(2,3)["answer"].endswith("2027\nBTech")

@pytest.mark.parametrize("first,last", [(0,0),(3,2),(1,4)])
def test_invalid(first,last):
    assert ask(first,last)["answer"] == REFUSAL
