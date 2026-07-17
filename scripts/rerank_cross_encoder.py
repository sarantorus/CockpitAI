#!/usr/bin/env python3
"""
rerank_cross_encoder.py — optional local cross-encoder rerank stage.

Adopted 2026-07-09 (assessment text-ranking…ms-marco-minilm, fit 78): a 22.7M
param MiniLM cross-encoder (ms-marco-MiniLM-L6-v2) re-scores the top-N scored
bookmarks against the owner-interest query and blends the result into the
final ordering before tier assignment. Sharpens must_try promotion without an
API call — fully local, CPU-viable on the M3.

GUARDED: if sentence-transformers is missing, the model fails to load, or
XAI_CE_RERANK=0, `rerank()` is a no-op returning the input unchanged. The
pipeline never breaks on this stage.

Standalone check:
  python3 scripts/rerank_cross_encoder.py --sample 10
"""
from __future__ import annotations

import os
import sys

# Mirrors the relevance rubric in score_bookmarks._llm_score_minimax
OWNER_QUERY = (
    "actionable, novel, high-signal content for a senior software engineer "
    "interested in AI agents, LLM tooling, and self-improving systems"
)
MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L6-v2"

_model = None


def _load():
    global _model
    if _model is not None:
        return _model
    from sentence_transformers import CrossEncoder  # noqa: PLC0415
    _model = CrossEncoder(MODEL_NAME)
    return _model


def rerank(tweets: list[dict], top_n: int = 25, weight: float = 0.3) -> list[dict]:
    """Blend cross-encoder relevance into the top-N ordering.

    blended = total*(1-weight) + ce_normalized*weight, applied to the first
    `top_n` items only (the promotion zone); the tail keeps its order.
    Stores the raw ce score at t["score"]["ce"] for calibration.
    """
    if os.environ.get("XAI_CE_RERANK", "1") == "0" or len(tweets) < 2:
        return tweets
    head, tail = tweets[:top_n], tweets[top_n:]
    try:
        model = _load()
        pairs = [(OWNER_QUERY, (t.get("text") or "")[:512]) for t in head]
        raw = [float(s) for s in model.predict(pairs)]
    except Exception as e:  # noqa: BLE001 — any failure = no-op stage
        print(f"[rerank] cross-encoder unavailable ({e.__class__.__name__}: "
              f"{e}) — keeping original order", file=sys.stderr)
        return tweets

    lo, hi = min(raw), max(raw)
    spread = (hi - lo) or 1.0
    for t, s in zip(head, raw):
        ce_norm = (s - lo) / spread * 100.0
        sc = t.setdefault("score", {})
        sc["ce"] = round(s, 4)
        sc["total"] = round(
            float(sc.get("total", 0.0)) * (1 - weight) + ce_norm * weight, 2)
    head.sort(key=lambda t: t["score"]["total"], reverse=True)
    print(f"[rerank] cross-encoder blended over top {len(head)} "
          f"(weight={weight})", file=sys.stderr)
    return head + tail


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    ap = argparse.ArgumentParser(description="standalone rerank sanity check")
    ap.add_argument("--sample", type=int, default=10)
    args = ap.parse_args()

    src = Path(__file__).resolve().parent.parent / "knowledge" / "_scored_bookmarks.json"
    items = json.loads(src.read_text())[: args.sample]
    for t in items:  # adapt stored shape (flat number OR dict) to pipeline shape
        s = t.get("score", 0)
        total = float(s.get("total", 0) or 0) if isinstance(s, dict) else float(s or 0)
        t["score"] = {"total": total}
    out = rerank(items, top_n=args.sample)
    for t in out:
        print(f"{t['score']['total']:6.1f} ce={t['score'].get('ce', '—')} "
              f"{(t.get('text') or '')[:70]!r}")
