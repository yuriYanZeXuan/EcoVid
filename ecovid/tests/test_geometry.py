from core.geometry import (
    contrast_ratio,
    frame_defects,
    out_ratio,
    overlap_ratio,
    rest_frames,
    sentence_of,
    static_defect_rate,
)
from core.probe_report import group_defects, idle_sentences, residual


def text(i, key, x, y, w, h, **kw):
    item = {"i": i, "k": "text", "n": key, "key": key, "x": x, "y": y, "w": w, "h": h, "o": 1, "z": i,
            "fs": 32, "c": "#ffffff", "bg": "#000000"}
    item.update(kw)
    return item


def frame(t, items, f=None):
    return {"f": f if f is not None else int(t * 30), "t": t, "W": 1280, "H": 720, "bg": "#000000", "items": items}


def test_overlap_and_out_ratio():
    assert overlap_ratio((0, 0, 100, 100), (50, 50, 100, 100)) == 0.25
    assert overlap_ratio((0, 0, 10, 10), (20, 20, 10, 10)) == 0
    assert out_ratio((1230, 0, 100, 10), 1280, 720) > 0.4
    assert out_ratio((0, 0, 1280, 720), 1280, 720) == 0


def test_contrast_ratio():
    assert round(contrast_ratio("#ffffff", "#000000"), 1) == 21.0
    assert contrast_ratio("#777777", "#808080") < 1.2
    assert contrast_ratio(None, "#000000") is None


def test_frame_defects_types():
    items = [
        text(0, "title", 60, 40, 500, 64),
        text(1, "formula", 80, 70, 350, 60),
        text(2, "note", 1200, 300, 160, 30, fs=18, c="#444444", bg="#333333"),
        text(3, "label", 700, 500, 200, 40, occ=[4, 0.67]),
        {"i": 4, "k": "shape", "n": "blob", "key": "blob", "x": 650, "y": 450, "w": 300, "h": 200, "o": 1, "z": 9, "solid": True},
        text(5, "child", 100, 600, 100, 30, a=[6]),
        text(6, "parent", 90, 590, 300, 60),
    ]
    kinds = sorted(d.type for d in frame_defects(frame(1.0, items)))
    assert kinds == ["contrast", "occlusion", "overflow", "overlap", "small_text"]
    spatial = sorted(d.type for d in frame_defects(frame(1.0, items), visual=False))
    assert spatial == ["occlusion", "overflow", "overlap"]


def test_faded_elements_are_ignored():
    items = [text(0, "a", 0 + 100, 100, 200, 50), text(1, "b", 120, 110, 200, 50, o=0.2)]
    assert frame_defects(frame(0.0, items)) == []


def test_grouping_rest_frames_and_residual():
    a = text(0, "a", 100, 100, 300, 60)
    b_still = text(1, "b", 150, 120, 300, 60)
    frames = [frame(k / 8, [a, b_still]) for k in range(16)]
    groups = group_defects(frames, visual=True)
    assert len(groups) == 1 and groups[0].frames == 16 and not groups[0].transient
    rate, bad, rest = static_defect_rate(frames)
    assert rest == 16 and bad == 16 and rate == 1.0
    probe = {"ok": True, "width": 1280, "height": 720, "hz": 8, "frames": frames,
             "narration": {"sentences": [{"id": "s1", "start": 0.0, "end": 1.0}, {"id": "s2", "start": 1.0, "end": 2.0}]}}
    txt, summary = residual(probe)
    assert summary["defects"] == 1 and "OVERLAP" in txt and "s1–s2" in txt


def test_carrier_reported_defects_block():
    a = text(0, "a", 100, 100, 300, 60)
    probe = {"ok": True, "hz": 8, "frames": [frame(k / 8, [a]) for k in range(4)],
             "extra_defects": ["TIMING @ s3: animations start 1.2s late"]}
    txt, summary = residual(probe)
    assert summary["defects"] == 1 and summary["counts"] == {"timing": 1}
    assert "T1. TIMING @ s3" in txt


def test_transient_collision_is_advisory():
    a = text(0, "a", 100, 100, 300, 60)
    frames = []
    for k in range(9):
        x = 100 + 80 * k
        frames.append(frame(k / 8, [a, text(1, "mover", x, 100, 100, 60)]))
    groups = group_defects(frames, visual=False)
    assert groups and all(g.transient for g in groups if g.frames == 1)


def test_rest_frames_need_half_a_second():
    a = text(0, "a", 0, 0, 10, 10)
    moving = [frame(k / 8, [text(0, "a", k * 10, 0, 10, 10)]) for k in range(4)]
    still = [frame(0.5 + k / 8, [a]) for k in range(5)]
    idx = rest_frames(moving + still)
    assert idx == list(range(4, 9))


def test_sentence_mapping_and_idle():
    sentences = [{"id": "s1", "start": 0.0, "end": 1.0}, {"id": "s2", "start": 1.0, "end": 2.0}]
    assert sentence_of(0.5, sentences) == "s1"
    assert sentence_of(1.5, sentences) == "s2"
    frames = [frame(k / 8, [text(0, "a", 10 + 10 * min(k, 6), 0, 10, 10)]) for k in range(16)]
    assert idle_sentences(frames, sentences) == ["s2"]
