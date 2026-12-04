"""The pure helpers behind passage capture: normalisation, word runs, line merging, routing."""

from __future__ import annotations

from walkthru.evidence import (
    find_word_run,
    fuzzy_word_run,
    is_pdf_source,
    merge_line_boxes,
    normalize_text,
    skeleton,
)
from walkthru.evidence.text import tokens_agree


def test_normalize_folds_typography_not_wording():
    assert normalize_text("“Don’t” — stop") == normalize_text('"Don\'t" - stop')
    assert normalize_text("ﬁnal­ly​ ok") == "finally ok"
    assert normalize_text("  Many\n\t spaces ") == "many spaces"
    assert normalize_text("cat") != normalize_text("cut")


def test_skeleton_drops_hyphens_but_keeps_word_boundaries():
    assert skeleton("self-driven") == skeleton("selfdriven")
    assert skeleton("rose \u2014 sharply") == skeleton("rose sharply")
    assert skeleton("the rapist") != skeleton("therapist")


def test_find_word_run():
    words = ["It", "was", "the", "recog-", "nition", "rate", "that", "rose."]
    ends = [False, False, False, True, False, False, False, True]
    assert find_word_run(words, "recognition rate", line_ends=ends) == (3, 5)
    assert find_word_run(words, "recognition rate") is None, "a hyphen mid-line is not a break"
    assert find_word_run(words, "rate that rose", line_ends=ends) == (5, 7)
    assert find_word_run(["self-", "driven", "cars"], "self-driven cars", line_ends=[True, False, False]) == (0, 2)
    assert find_word_run(words, "absent words") is None
    assert find_word_run(words, "") is None


def test_fuzzy_word_run_tolerates_ocr_noise():
    words = ["Some", "intro.", "Tbe", "quick", "brovvn", "fox", "jumps", "here"]
    first, last, score = fuzzy_word_run(words, "The quick brown fox jumps")
    assert (first, last) == (2, 6) and score > 80
    assert fuzzy_word_run(["lorem", "ipsum"], "The quick brown fox")[2] < 60


def test_tokens_agree_rejects_meaning_changes():
    assert tokens_agree("The qu1ck brovvn fox", "the quick brown fox")
    assert tokens_agree("recog nition rate", "recognition rate")
    assert not tokens_agree("the drug did reduce it", "the drug did not reduce it")
    assert not tokens_agree("rose by 21 %", "rose by 12 %")
    assert not tokens_agree("a b c extra", "a b c")


def test_merge_line_boxes_keeps_columns_apart_and_orders_by_line():
    boxes = [(10, 50, 40, 60), (300, 10, 340, 20), (10, 10, 50, 20), (52, 11, 90, 20)]
    assert merge_line_boxes(boxes) == [
        (10.0, 10.0, 90.0, 20.0),
        (300.0, 10.0, 340.0, 20.0),
        (10.0, 50.0, 40.0, 60.0),
    ]


def test_is_pdf_source(tmp_path):
    assert is_pdf_source("https://example.org/x.pdf")
    assert is_pdf_source("file:///tmp/paper.PDF")
    assert not is_pdf_source("https://example.org/x.html")
    blob = tmp_path / "download"
    blob.write_bytes(b"%PDF-1.7\n...")
    assert is_pdf_source(blob)
    page = tmp_path / "page.html"
    page.write_text("<p>hi</p>")
    assert not is_pdf_source(page)


def _serve(routes):
    """A local HTTP server answering ``path -> (content_type, body)``; returns ``(server, base)``."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            ctype, body = routes[self.path]
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


def test_is_pdf_source_sniffs_extensionless_urls():
    server, base = _serve(
        {
            "/pdf/123": ("application/pdf", b"%PDF-1.4 x"),
            "/blob/9": ("application/octet-stream", b"%PDF-1.4 x"),
            "/article": ("text/html", b"<p>hi</p>"),
        }
    )
    try:
        assert not is_pdf_source(f"{base}/pdf/123")  # off by default: stays offline
        assert is_pdf_source(f"{base}/pdf/123", sniff=True)
        assert is_pdf_source(f"{base}/blob/9", sniff=True)  # by %PDF- prefix
        assert not is_pdf_source(f"{base}/article", sniff=True)
        assert not is_pdf_source("http://127.0.0.1:9/x", sniff=True)  # unreachable: not a PDF
        assert is_pdf_source(f"{base}/anything", sniff=lambda url: True)
    finally:
        server.shutdown()


def test_capture_passage_routes_by_kind_and_sniff(monkeypatch, tmp_path):
    import pytest
    import walkthru.evidence.pdf as pdf_mod
    from walkthru.evidence import capture_passage

    seen = []
    monkeypatch.setattr(pdf_mod, "capture_pdf", lambda src, q, **kw: seen.append(src) or "pdf")
    assert capture_passage("http://x.test/pdf/1", "q", out=tmp_path / "o", kind="pdf") == "pdf"
    assert capture_passage("http://x.test/pdf/2", "q", out=tmp_path / "o", sniff=lambda u: True) == "pdf"
    assert seen == ["http://x.test/pdf/1", "http://x.test/pdf/2"]
    with pytest.raises(ValueError, match="kind"):
        capture_passage("x", "q", out=tmp_path / "o", kind="doc")


# --- sweep_from_words (#41) -------------------------------------------------------


def _timed():
    from walkthru.core.schema import WordTiming

    return [WordTiming(word=w, t_ms=t) for w, t in
            [("It", 0), ("was", 200), ("the", 400), ("best", 600), ("of", 900), ("times,", 1100)]]  # fmt: skip


def test_sweep_spans_the_quote_in_narration_time():
    from walkthru.evidence import sweep_from_words

    words = _timed()
    assert sweep_from_words(words, "the best of") == (0.4, 1.1)  # to the next word's start
    assert sweep_from_words(words, "It was the") == (0.0, 0.6)
    # a (word, t_ms) pair works the same, and punctuation and case do not matter
    assert sweep_from_words([(w.word, w.t_ms) for w in words], "THE BEST OF") == (0.4, 1.1)


def test_sweep_end_of_the_last_word_and_origin():
    from walkthru.evidence import sweep_from_words

    words = _timed()
    assert sweep_from_words(words, "of times") == (0.9, 1.5)  # last word: last_word_s after its start
    assert sweep_from_words(words, "of times", end_ms=1700) == (0.9, 1.7)  # narration end known
    assert sweep_from_words(words, "of times", last_word_s=1.0) == (0.9, 2.1)
    # in a clip that starts 0.4 s into the narration
    assert sweep_from_words(words, "the best", origin_ms=400) == (0.0, 0.5)
    # the quote is spoken before the clip starts: no sweep rather than a negative one
    assert sweep_from_words(words, "It was", origin_ms=400) is None


def test_sweep_is_none_unless_narration_says_the_quote():
    from walkthru.evidence import sweep_from_words

    words = _timed()
    assert sweep_from_words(words, "the worst of times") is None  # a changed word
    assert sweep_from_words(words, "nothing like this at all") is None
    assert sweep_from_words([], "the best") is None
    assert sweep_from_words(words, "") is None
    # one dropped "not" barely moves a whole-string score, and still fails
    said = [("the", 0), ("drug", 100), ("did", 200), ("reduce", 300), ("it", 400)]
    assert sweep_from_words(said, "the drug did not reduce it") is None
    # an out-of-order timing (end not after start) is refused
    assert sweep_from_words([("a", 500), ("b", 500)], "a b", end_ms=500) is None


def test_sweep_picks_the_occurrence_the_clip_holds():
    from walkthru.evidence import sweep_from_words

    # "it was the best" is said twice: at 0 s and at 2 s
    words = [("it", 0), ("was", 200), ("the", 400), ("best", 600), ("so", 900),
             ("it", 2000), ("was", 2200), ("the", 2400), ("best", 2600), ("again", 3000)]  # fmt: skip
    assert sweep_from_words(words, "it was the best") == (0.0, 0.9)  # the first, by default
    assert sweep_from_words(words, "it was the best", nth=1) == (2.0, 3.0)
    assert sweep_from_words(words, "it was the best", nth=2) is None
    # a clip that starts at 1 s only holds the second; origin makes it clip time
    assert sweep_from_words(words, "it was the best", origin_ms=1000) == (1.0, 2.0)
    # a clip that ends at 2.8 s: the sweep stops there
    assert sweep_from_words(words, "it was the best", origin_ms=1000, until_ms=2800) == (1.0, 1.8)
    # a clip that ends before the second occurrence finishes starting
    assert sweep_from_words(words, "it was the best", origin_ms=1000, until_ms=1500) is None


def test_sweep_accepts_missing_timings_and_json_shapes():
    from walkthru.evidence import sweep_from_words

    assert sweep_from_words(None, "the best") is None
    assert sweep_from_words([], "the best") is None
    as_json = [{"word": "the", "t_ms": 0}, {"word": "best", "t_ms": 300}, {"word": "of", "t_ms": 600}]
    assert sweep_from_words(as_json, "the best") == (0.0, 0.6)
    assert sweep_from_words([["the", 0], ["best", 300], ["of", 600]], "the best") == (0.0, 0.6)
    import typing

    assert typing.get_type_hints(sweep_from_words)  # resolvable, for dispatchers and docs
