from core.script_anchors import check_script, detect_lang, plain_sentences, split_sentences


def test_valid_script_with_highlight():
    res = check_script(
        "# Title\n[[s1]] The quadratic formula solves any quadratic equation. "
        "[[s2]] Start from [[hl:std]] the standard form.\n\n[[s3]] Completing the square gives the formula."
    )
    assert res.ok, res.errors
    assert [s.id for s in res.sentences] == ["s1", "s2", "s3"]
    hl = res.sentences[1].highlights[0]
    assert hl.name == "hl:std"
    assert res.sentences[1].text[hl.offset:].startswith("the standard form")


def test_rejects_missing_duplicate_and_out_of_order_anchors():
    res = check_script("Intro. [[s1]] One. Two here. [[s3]] Skipped. [[s3]] Again.")
    assert not res.ok
    joined = "\n".join(res.errors)
    assert "before [[s1]]" in joined
    assert "expected [[s2]]" in joined
    assert "Duplicate anchor [[s3]]" in joined
    assert "covers 2 sentences" in joined


def test_rejects_malformed_anchor():
    res = check_script("[[s1]] Fine sentence. [[S2]] bad one.")
    assert not res.ok
    assert any("Malformed anchor" in e for e in res.errors)


def test_rejects_trailing_highlight():
    res = check_script("[[s1]] Fine sentence. [[s2]] Ends with a highlight [[hl:x]].")
    assert not res.ok
    assert any("must precede the word" in e for e in res.errors)


def test_chinese_script():
    res = check_script("[[s1]] 光从空气射入水中时会发生折射。[[s2]] [[hl:law]]斯涅尔定律描述了入射角与折射角的关系。")
    assert res.ok, res.errors
    assert res.lang == "zh"
    assert res.sentences[1].highlights[0].offset == 0


def test_split_sentences_handles_decimals_and_abbreviations():
    parts = split_sentences("Pi is about 3.14 here. Dr. Smith agrees! Is it J. S. Bach? Yes.")
    assert parts == ["Pi is about 3.14 here.", "Dr. Smith agrees!", "Is it J. S. Bach?", "Yes."]
    assert split_sentences("第一句。第二句！第三句？") == ["第一句。", "第二句！", "第三句？"]


def test_plain_sentences_strip_anchors():
    assert plain_sentences("[[s1]] One sentence. [[s2]] Two [[hl:a]] words.") == ["One sentence.", "Two words."]
    assert detect_lang("hello world") == "en"
