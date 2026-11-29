import json
from radar.ai.strata_client import extract_json_lenient, parse_sse_line


def test_parse_sse_line_reasoning_and_content():
    r_line = 'data: {"choices":[{"delta":{"reasoning_content":"先算一下"}}]}'
    c, r, done = parse_sse_line(r_line)
    assert c == ""
    assert r == "先算一下"
    assert done is False

    c_line = 'data: {"choices":[{"delta":{"content":"{\\"action\\":\\"觀望\\"}"}}]}'
    c2, r2, done2 = parse_sse_line(c_line)
    assert c2 == '{"action":"觀望"}'
    assert r2 == ""
    assert done2 is False

    c3, r3, done3 = parse_sse_line("data: [DONE]")
    assert done3 is True


def test_extract_json_strips_think_tag():
    raw = '<think>內部思考一大串</think>\n{"action": "觀望", "confidence": "中"}'
    assert extract_json_lenient(raw) == {"action": "觀望", "confidence": "中"}
