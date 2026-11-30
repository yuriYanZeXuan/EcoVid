<div align="center">

# EcoVid: Efficient Code to Video with a Token-Saving and Geometry-Aware Agent Harness

**Zexuan Yan<sup>1</sup>, Zhikai Wang<sup>2</sup>, Zhenkun Gao<sup>3</sup>, Yizhuo Jia<sup>4</sup>, Juncheng Zhou<sup>5</sup>, Xinyu Wang<sup>6</sup>,<br>Yuzhou Wu<sup>1</sup>, Jinghong Liu<sup>7</sup>, Yuanhuiyi Lyu<sup>8</sup>, Yue Ma<sup>8</sup>, Linfeng Zhang<sup>1</sup>**

<sup>1</sup>Shanghai Jiao Tong University · <sup>2</sup>Southern University of Science and Technology · <sup>3</sup>East China Normal University · <sup>4</sup>Fudan University<br>
<sup>5</sup>Nankai University · <sup>6</sup>Tsinghua University · <sup>7</sup>Renmin University of China · <sup>8</sup>The Hong Kong University of Science and Technology

[![License: MIT](https://img.shields.io/badge/License-MIT-16a34a?style=for-the-badge)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-2563eb?style=for-the-badge)](#installation)
[![Node.js 22+](https://img.shields.io/badge/Node.js-22%2B-0f766e?style=for-the-badge)](#installation)

</div>

<p align="center">
  <img src="assets/teaser.png" alt="EcoVid Teaser" width="100%" />
</p>

**EcoVid** (*Efficient code-to-Video*) is a carrier-agnostic, token-saving, and geometry-aware agent harness for generating narrated explainer videos as executable animation code across **Remotion**, **HyperFrames**, and **Manim**.

By offloading mechanical bookkeeping from the LLM to three deterministic runtime mechanisms—**Symbolic TTS Timing Binding**, **8 Hz Geometry-Aware Feedback (GAF)**, and **Cache-Aware Context Management**—EcoVid reduces token consumption by up to **84%** and API cost by up to **57%**, lowers static-frame layout defects to **2.8%**, and keeps visual transitions tightly synchronized with spoken narration.

---

## Architecture

<p align="center">
  <img src="assets/pipeline.png" alt="EcoVid Architecture" width="100%" />
</p>

| Mechanism | Implementation | Role |
|---|---|---|
| **Symbolic TTS Timing Binding** | `ecovid/core/script_anchors.py`, `ecovid/core/tts.py`, `ecovid/template/src/runtime/timeline.tsx`, `manim/runtime_manim.py` | Validates sentence anchors (`[[s1]]`, `[[s2]]`, …, optional `[[hl:name]]`) prior to speech synthesis, binds measured Edge-TTS word-boundary intervals $[t^{\text{start}}_m, t^{\text{end}}_m]$, and resolves local progress $t(s_m, \phi) = t^{\text{start}}_m + \phi(t^{\text{end}}_m - t^{\text{start}}_m)$ directly at render time. |
| **Geometry-Aware Feedback (GAF)** | `ecovid/template/src/runtime/DirectProbe.tsx`, `ecovid/remotion/check_direct.mjs`, `hyperframes/harness/check_hf.mjs`, `manim/harness/probe_manim.py`, `ecovid/core/geometry.py`, `ecovid/core/probe_report.py` | Samples the structured scene layout at 8 Hz without rasterizing pixels, flagging text overlaps ($\rho_{\text{ov}} > \tau_{\text{ov}}$), shape occlusions, canvas overflows ($\rho_{\text{out}} > 0$), low contrast ($< 2.5:1$), and small text as compact text residuals before rendering `out/video.mp4`. |
| **Cache-Aware Context Management** | `ecovid/extension/compact.ts` | Advances the compaction boundary only at discrete epochs $b_k = \lfloor \max(0, k - w) / s \rfloor \cdot s$ ($s = 4, w = 2$), keeping the compacted prefix byte-identical across turns to preserve prefix KV-cache reuse. |

---

## Repository Structure

```text
EcoVid/
├── ecovid.sh                 CLI entrypoint: setup / new / run / check / render / sync / test
├── .env.example              OpenAI-compatible API configuration template
├── requirements.txt          Core Python dependencies (edge-tts, numpy, pillow, pytest)
├── pi/                       Pinned PiAgent coding-agent runtime
├── ecovid/
│   ├── agent-home/           Default OpenAI-compatible provider config & agent settings
│   ├── core/                 Anchor gate, Edge-TTS timing binder, geometry checks & reports, themes
│   ├── extension/            PiAgent extension (c2v_check / baseline tools, carrier adapters, compaction)
│   ├── remotion/             Remotion headless Chromium probe & renderer (1280×720, 30 fps)
│   ├── template/             Remotion case template & harness-managed React/KaTeX runtime
│   ├── prompts/              System prompts (bind.md for EcoVid, llm_timing.md for Agent-VLM baseline)
│   ├── tests/                Unit tests, compaction replay self-test, cross-file contract checks
│   └── themes.json           Default style (obsidian-gold) + 5 visual palettes
├── hyperframes/              HyperFrames carrier (HTML/CSS/SVG + GSAP, 1920×1080, 30 fps)
├── manim/                    Manim Community carrier (Python dry-run probe & renderer, 1280×720)
├── eval/
│   ├── bench/                Bench60 (60 bilingual topics), MMMC-40 (40 held-out math topics), starter KC bank
│   ├── common.py             Shared video/frame helpers
│   ├── judge_client.py       OpenAI-compatible VLM judge client
│   ├── defect_rate.py        Static Frame Defect Rate (Def.) via independent 15 Hz layout probe
│   ├── visual_sync.py        Visual Synchronization (VS) via sentence-level clip matching
│   ├── visual_relevance.py   Visual Relevance (Vis-Rel) via 3×3 storyboard grounding
│   ├── knowledge_coverage.py Knowledge Coverage (KC) via two-stage evidence-verified quiz
│   ├── metrics.py            Multimodal Knowledge Coverage (M-KC) & Aesthetic Score (AES)
│   └── run_eval.sh           Runs the complete 5-metric evaluation stack
└── repro/
    └── run_e2e.py            Resumable multi-topic batch runner
```

---

## Installation

### Prerequisites
- **Node.js** `>= 22` and `npm`
- **Python** `>= 3.10`
- **FFmpeg** (`ffmpeg` and `ffprobe`)
- Headless Chromium shared libraries and CJK fonts (Ubuntu / Debian):
  ```bash
  sudo apt-get update && sudo apt-get install -y \
    ffmpeg fonts-noto-cjk \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
    libgbm1 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 \
    libxrandr2 libpango-1.0-0 libcairo2 libasound2
  ```
- *(Optional, for the Manim carrier only)* Cairo, Pango, and TeX Live with `dvisvgm`:
  ```bash
  sudo apt-get install -y \
    libcairo2-dev libpango1.0-dev pkg-config \
    texlive-latex-base texlive-latex-extra texlive-fonts-extra dvisvgm
  ```

### Setup

```bash
git clone https://github.com/yuriYanZeXuan/EcoVid.git
cd EcoVid

./ecovid.sh setup   # Installs Node deps (PiAgent, Remotion, HyperFrames), headless Chrome, and .venv
./ecovid.sh test    # Runs TypeScript check, pytest, compaction self-test, and carrier contract tests
```

---

## Configuration

EcoVid uses a single **OpenAI-compatible Chat Completions API** for both the coding agent and the evaluation VLM judge.

```bash
cp .env.example .env
```

Edit `.env`:

```bash
OPENAI_API_KEY="sk-..."
OPENAI_BASE_URL="https://api.openai.com/v1"   # Any OpenAI-compatible endpoint
OPENAI_MODEL="gpt-5.6"                        # Default model ID for the coding agent
EVAL_JUDGE_MODEL=""                           # Optional: VLM judge model for eval/ (defaults to OPENAI_MODEL)
```

---

## Quick Start

### Remotion (default, 1280×720)

```bash
./ecovid.sh new b01 --topic "The quadratic formula" --lang en --id b01
./ecovid.sh run b01 --mode bind --json
```

### HyperFrames (1920×1080) & Manim (1280×720)

```bash
# HyperFrames
./ecovid.sh new hf_b10 --topic "Breadth-first search" --lang en --id b10 --carrier hyperframes
./ecovid.sh run hf_b10 --mode bind --json

# Manim (with optional palette)
./ecovid.sh new mn_m10 --topic "Hamming error-correcting codes" --lang en --id m10 \
  --carrier manim --theme royal-blueprint
./ecovid.sh run mn_m10 --mode bind --json
```

- `--mode`: `bind` (**EcoVid**, default) or `llm_timing` (**Agent-VLM** baseline).
- `--model`: override `OPENAI_MODEL` per run; `--thinking`: `off | low | medium | high`; `--context`: `compact | full`.
- `--theme`: `obsidian-gold` *(default)*, `cream-textbook`, `nordic-pastel`, `forest-chalkboard`, `royal-blueprint`, `plum-spectral`.
- Rendered videos are saved to `cases/<case>/out/video.mp4`. Standalone probe & render commands: `./ecovid.sh check <case>` and `./ecovid.sh render <case>`.

---

## Benchmarks & Evaluation

Two topic suites are included under `eval/bench/`:
- **Bench60** (`eval/bench/bench60.json`): 60 bilingual topics (30 English, 30 Simplified Chinese) across 6 domains.
- **MMMC-40** (`eval/bench/mmmc40.json`): 40 held-out 3Blue1Brown mathematics topics adapted from *Code2Video* (Chen et al., ICML 2026).

```bash
# 1. Batch generation (resumable via manifest.json; pass --limit 4 for a quick smoke test)
python repro/run_e2e.py \
  --bench eval/bench/bench60.json \
  --methods bind,llm_timing --carrier remotion \
  --workers 4 --root cases/bench60_remotion

# 2. Build the 10-question MC bank for all 60 topics (a 10-topic starter bank is included)
python eval/knowledge_coverage.py --build-bank \
  --bench eval/bench/bench60.json --out eval/bench/kc_bank_bench60_full.json

# 3. Run the 5-metric evaluation stack (Def., VS, Vis-Rel, M-KC, AES)
eval/run_eval.sh cases/bench60_remotion \
  --bank eval/bench/kc_bank_bench60_full.json --resume --jobs 4
```

Per-case evaluation scores are written to `<case>/eval/{def,vs,visrel,kc,metrics}.json`.

---

## Citation

```bibtex
@article{yan2026ecovid,
  title   = {EcoVid: Efficient Code to Video with a Token-Saving and Geometry-Aware Agent Harness},
  author  = {Yan, Zexuan and Wang, Zhikai and Gao, Zhenkun and Jia, Yizhuo and Zhou, Juncheng and Wang, Xinyu and Wu, Yuzhou and Liu, Jinghong and Lyu, Yuanhuiyi and Ma, Yue and Zhang, Linfeng},
  journal = {arXiv preprint},
  year    = {2026}
}
```

---

## License

Released under the [MIT License](LICENSE).
