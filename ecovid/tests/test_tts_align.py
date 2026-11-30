from core.tts import Word, align_words, build_text, first_word_at


def test_build_text_offsets():
    text, offsets = build_text(["One two.", "Three four."], "en")
    assert text == "One two. Three four."
    assert offsets == [0, 9]
    zh, zoff = build_text(["第一句。", "第二句。"], "zh")
    assert zh == "第一句。第二句。" and zoff == [0, 4]


def test_align_words_and_anchor_lookup():
    text, offsets = build_text(["Start from the standard form.", "Then finish."], "en")
    words = [Word(w, i * 0.4, i * 0.4 + 0.3) for i, w in enumerate(["Start", "from", "the", "standard", "form", "Then", "finish"])]
    align_words(text, words)
    assert [w.char for w in words][:3] == [0, 6, 11]
    hl = first_word_at(words, offsets[0] + 11, offsets[1])
    assert hl.text == "the"
    second = first_word_at(words, offsets[1])
    assert second.text == "Then"
