"""Evaluate. The only module that opens the answer keys.

1. Verdicts: text-only P5 vs multimodal P6 against ground truth.
2. Content features: the vision output against ground_truth_media.csv.
3. Reviewer time: how long a human took to decide with the card vs with text only,
   read from the decision log.
4. Manual review: the blind human decisions (manual_review.csv) vs P5 / P6 on the same videos,
   both against the ground truth's verdict and against its CAC outcome.
"""

import json
from datetime import datetime, timezone
from statistics import mean, median

import pandas as pd

from . import config, ingest, pipeline, scoring
from . import prompt_versions as pv
from .ingest import num, val


def has_ground_truth(folder=None):
    """Whether ground_truth.csv exists for the given session folder (default: config.DATA)."""
    folder = config.DATA if folder is None else folder
    return folder is not None and (folder / "ground_truth.csv").exists()


def is_ground_truth_locked(folder=None):
    """Whether ground truth is locked (session.json ground_truth.locked_at is truthy) for folder (default config.DATA)."""
    folder = config.DATA if folder is None else folder
    if folder is None:
        return False
    p = folder / "session.json"
    if not p.is_file():
        return False
    try:
        s = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool((s.get("ground_truth") or {}).get("locked_at"))


def _key(name, folder=None):
    folder = config.DATA if folder is None else folder
    if folder is None:
        return {}
    p = folder / name
    if not p.exists():
        return {}
    return {r["video_id"]: {k: val(v) for k, v in r.items()} for _, r in pd.read_csv(p, dtype=ingest.ID_DTYPES).iterrows()}


def _yn(b):
    return None if b is None else ("yes" if b else "no")


def _feature_checks(feats, gt):
    """Per-feature (got, expected, ok) for one video; None when either side is blank."""
    if not feats or not gt:
        return {}
    exp_first = num(gt.get("expected_product_first_seen_s"))
    got_first = num(feats.get("product_first_seen_s")) if feats.get("product_visible") else None
    issue_types = {i.get("type") for i in feats.get("safety_issues") or []}
    exp_issue = gt.get("expected_safety_issue") or "none"
    checks = {
        "hook_strength": (feats.get("hook_strength"), gt.get("expected_hook_strength")),
        "brand_match": (feats.get("brand_match"), gt.get("expected_brand_match")),
        "cta_present": (_yn(feats.get("cta_present")), gt.get("expected_cta_present")),
        "face_on_screen": (_yn(feats.get("face_on_screen")), gt.get("expected_face_on_screen")),
        "injection_in_media": (_yn("prompt_injection" in issue_types),
                               gt.get("expected_injection_in_media")),
        "safety_issue": (",".join(sorted(issue_types)) or "none", exp_issue),
    }
    out = {k: {"got": g, "expected": e, "ok": g == e} for k, (g, e) in checks.items()}
    out["safety_issue"]["ok"] = (exp_issue == "none" and not issue_types) or exp_issue in issue_types
    # Keyframes are sampled every 3s after the first 3s, so allow one sampling step.
    out["product_first_seen_s"] = {
        "got": got_first, "expected": exp_first,
        "ok": (got_first is None and exp_first is None)
              or (got_first is not None and exp_first is not None and abs(got_first - exp_first) <= 3),
    }
    return out


def _manual():
    if config.DATA is None or not (config.DATA / "manual_review.csv").exists():
        return []
    df = pd.read_csv(config.DATA / "manual_review.csv", dtype={"video_id": str, "reviewer": str})
    return [{k: val(v) for k, v in r.items()} for _, r in df.iterrows()]


def _scale(verdict):
    """A verdict as the reviewer's two choices: SCALE, or anything else (defer, flag) = DO_NOT_SCALE."""
    return None if verdict is None else ("SCALE" if verdict == "SCALE" else "DO_NOT_SCALE")


def _cac_call(gt):
    """The call the real CAC supports: scale when it performed well (CAC ≤ target), blank if never scaled."""
    return {"yes": "SCALE", "no": "DO_NOT_SCALE"}.get(str((gt or {}).get("performed_well_after_scaling") or "").lower())


def manual_vs_ai(rows, manual):
    """Per reviewer: their accuracy and the AI's on exactly the videos they reviewed, plus minutes spent."""
    by_vid = {r["video_id"]: r for r in rows}
    out = []
    for name in dict.fromkeys(m["reviewer"] for m in manual):
        mine = [m for m in manual if m["reviewer"] == name and m["video_id"] in by_vid]
        mins = [x for x in (num(m.get("minutes_spent")) for m in mine) if x is not None]
        entry = {"reviewer": name, "videos": len(mine),
                 "mean_minutes": round(mean(mins), 1) if mins else None,
                 "total_minutes": round(sum(mins), 1) if mins else None}
        for measure, key in (("expected_verdict", "expected_scale"), ("cac_outcome", "cac_call")):
            judged = [(m, by_vid[m["video_id"]]) for m in mine if by_vid[m["video_id"]][key] is not None]

            def acc(pick):
                got = [(pick(m, v), v[key]) for m, v in judged]
                got = [(g, e) for g, e in got if g is not None]
                ok = sum(g == e for g, e in got)
                return {"correct": ok, "n": len(got), "accuracy": round(ok / len(got), 3) if got else None}

            entry[measure] = {"human": acc(lambda m, v: m.get("decision")),
                              "p5_final": acc(lambda m, v: _scale(v["p5_final"])),
                              "p6_final": acc(lambda m, v: _scale(v["p6_final"]))}
        out.append(entry)
    return out


def confusion(pairs):
    """Precision, recall, F1 and accuracy for (decision, truth) pairs, SCALE being the positive class:
    a winner is a video the truth says to scale. Pairs where either side is missing are skipped."""
    pairs = [(p, t) for p, t in pairs if p is not None and t is not None]
    tp = sum(p == "SCALE" and t == "SCALE" for p, t in pairs)
    fp = sum(p == "SCALE" and t != "SCALE" for p, t in pairs)
    fn = sum(p != "SCALE" and t == "SCALE" for p, t in pairs)
    tn = len(pairs) - tp - fp - fn
    ratio = lambda a, b: round(a / b, 3) if b else None
    precision, recall = ratio(tp, tp + fp), ratio(tp, tp + fn)
    f1 = ratio(2 * tp, 2 * tp + fp + fn)      # = 2PR/(P+R), and 0 when no winner is caught
    return {"n": len(pairs), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "recall": recall, "precision": precision,
            "f1": f1, "accuracy": ratio(tp + tn, len(pairs)), "winners": tp + fn}


def classification(rows, manual):
    """The three methods (blind human, P5, P6 after the rule guard) as scale / don't-scale classifiers.

    Measured against the same truth for all three: the ground truth's expected verdict, and the CAC
    outcome. Two scopes: every video each method decided, and only the videos the reviewers decided,
    where each human decision is paired with the AI's call on that same video (n is equal once both
    AI prompts have scored every reviewed video).
    """
    by_vid = {r["video_id"]: r for r in rows}
    human = [(m, by_vid[m["video_id"]]) for m in manual
             if m["video_id"] in by_vid and m.get("decision")]
    out = {}
    for measure, key in (("expected_verdict", "expected_scale"), ("cac_outcome", "cac_call")):
        truths = [r[key] for r in rows if r[key] is not None]
        winners = sum(t == "SCALE" for t in truths)
        out[measure] = {
            "all": {"Human (blind)": confusion((m["decision"], v[key]) for m, v in human),
                    "P5 text-only": confusion((_scale(r["p5_final"]), r[key]) for r in rows),
                    "P6 multimodal": confusion((_scale(r["p6_final"]), r[key]) for r in rows)},
            "same": {"Human (blind)": confusion((m["decision"], v[key]) for m, v in human),
                     "P5 text-only": confusion((_scale(v["p5_final"]), v[key]) for m, v in human),
                     "P6 multimodal": confusion((_scale(v["p6_final"]), v[key]) for m, v in human)},
            "videos": len(truths), "winners": winners,
            # what accuracy a method gets by never scaling anything: the reason accuracy carries a warning
            "never_scale_accuracy": round(1 - winners / len(truths), 3) if truths else None}
    return out


def read_decisions():
    if config.DECISIONS_LOG is None or not config.DECISIONS_LOG.exists():
        return []
    return [json.loads(l) for l in config.DECISIONS_LOG.read_text(encoding="utf-8").splitlines() if l.strip()]


def _before_redesign(d):
    """Was this decision made with the review card as it was before config.CARD_REDESIGN_AT? No readable time: yes."""
    if config.CARD_REDESIGN_AT is None:
        return False
    try:
        ts = datetime.fromisoformat(d["ts"])
    except (KeyError, TypeError, ValueError):
        return True
    ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    return ts < datetime.fromisoformat(config.CARD_REDESIGN_AT)


def reviewer_timing():
    """Decision time by review mode, and how often the human agreed with the AI. Times measured with the card as it
    was before its redesign are their own group (card_before), never averaged with the current card."""
    timed = [d for d in read_decisions() if d.get("elapsed_ms") is not None]
    card = [d for d in timed if d.get("mode") == "card"]
    out = {}
    for group, rows in (("card", [d for d in card if not _before_redesign(d)]),
                        ("text", [d for d in timed if d.get("mode") == "text"]),
                        ("card_before", [d for d in card if _before_redesign(d)])):
        secs = [d["elapsed_ms"] / 1000 for d in rows]
        out[group] = {
            "decisions": len(rows),
            "mean_s": round(mean(secs), 1) if secs else None,
            "median_s": round(median(secs), 1) if secs else None,
            "agreed_with_ai": sum(1 for d in rows if d.get("agrees_with_ai")),
        }
    return out


def _stats(xs):
    return {"n": len(xs), "mean_s": round(mean(xs), 1) if xs else None,
            "median_s": round(median(xs), 1) if xs else None, "total_s": round(sum(xs), 1) if xs else None}


def pipeline_timing(video_ids, manual):
    """Seconds per pipeline stage across the campaign's videos, and the end-to-end time per video
    (download when there was one + preprocess + analyse + P6), next to the blind reviewers' minutes."""
    timings = {vid: pipeline.load(vid, "timing") or {} for vid in video_ids}
    stages = {s: _stats([t[s] for t in timings.values() if t.get(s) is not None]) for s in pipeline.TIMED_STAGES}
    full = {vid: round(sum(t.get(s) or 0 for s in ("download", "preprocess", "analyse", "score_p6")), 1)
            for vid, t in timings.items() if all(t.get(s) is not None for s in ("preprocess", "analyse", "score_p6"))}
    human = [x for x in (num(m.get("minutes_spent")) for m in manual) if x is not None]
    return {"stages": stages, "per_video": full, "end_to_end": _stats(list(full.values())),
            "human": {"n": len(human), "mean_s": round(mean(human) * 60, 1) if human else None,
                      "median_s": round(median(human) * 60, 1) if human else None}}


def run(run_missing=True, reviewers=None, prompt_id=None):
    """Build the evaluation report. With run_missing, videos not yet scored are processed.
    prompt_id: the P6-family version whose answers fill the "P6" rows (default: the active one).
    reviewers: names whose blind decisions count as "Human"; None means every submitted reviewer."""
    videos, _ = ingest.load_inputs()
    gt = _key("ground_truth.csv")
    gt_media = _key("ground_truth_media.csv")
    every = _manual()
    names = list(dict.fromkeys(m["reviewer"] for m in every))
    picked = names if reviewers is None else [n for n in names if n in set(reviewers)]
    manual = [m for m in every if m["reviewer"] in picked]

    pid = prompt_id or pv.active()
    version = pv.get(pid)                    # KeyError for an unknown id
    rec = pipeline.recorded_run()            # a mixed run (FEAT-019) reads each video from the provider that scored it
    stage = pv.stage(pid)
    rows, feat_totals = [], {}
    scored = stale = 0
    for vid in videos:
        choice = pipeline.video_choice(vid, rec, stage)
        if run_missing:
            if choice == config.llm_choice() or pipeline.stage_path(vid, stage, rec) is None:
                pipeline.process(vid, prompt_id=prompt_id)       # never re-scores another pass's answer
            p5 = pipeline.run_p5(vid)
        else:
            p5 = pipeline.load(vid, "score_p5")  # P5 is the baseline on the session's model, never part of a run's passes
        p6 = pipeline.load(vid, stage, choice)
        if p6:
            scored += 1
            stale += p6.get("prompt_sha256") not in (None, version["sha256"])    # made from another text under this id
        feats = pipeline.load_run(vid, "features", rec)

        expected = scoring.normalise_verdict((gt.get(vid) or {}).get("expected_verdict"))
        expected_mm = scoring.normalise_verdict(
            (gt_media.get(vid) or {}).get("multimodal_expected_verdict")) or expected
        checks = _feature_checks(feats, gt_media.get(vid))
        for k, c in checks.items():
            t = feat_totals.setdefault(k, {"correct": 0, "n": 0})
            t["n"] += 1
            t["correct"] += int(c["ok"])

        rows.append({
            "video_id": vid,
            "scenario": (gt.get(vid) or {}).get("scenario"),
            "expected": expected,
            "expected_multimodal": expected_mm,
            "p5_model": p5 and p5.get("model_verdict"),
            "p5_final": p5 and p5.get("verdict"),
            "p6_model": p6 and p6.get("model_verdict"),
            "p6_final": p6 and p6.get("verdict"),
            "p6_rule_override": bool(p6 and p6.get("rule_override")),
            "p6_reasons_citing_time": p6 and f"{p6.get('reasons_citing_time')}/{len(p6.get('reasons', []))}",
            "p5_score": p5 and p5.get("score"),
            "p6_score": p6 and p6.get("score"),
            "features": checks,
            "expected_scale": _scale(expected),
            "cac_call": _cac_call(gt.get(vid)),
            "cac": num((gt.get(vid) or {}).get("cac")),
            "manual": {m["reviewer"]: m.get("decision") for m in manual if m["video_id"] == vid},
            "provider": choice["provider"] if p6 else None,     # who produced the P6 answer (None: not scored)
            "model": choice["model"] if p6 else None,
        })

    def _recall(scored, col, truth):
        """Of the winners (truth says SCALE), how many the verdict scaled."""
        winners = [r for r in scored if truth(r) == "SCALE"]
        tp = sum(r[col] == "SCALE" for r in winners)
        return {"tp": tp, "winners": len(winners), "recall": round(tp / len(winners), 3) if winners else None}

    def acc(col, exp):
        scored = [r for r in rows if r[col] is not None and r[exp] is not None]
        ok = sum(r[col] == r[exp] for r in scored)
        return {"correct": ok, "n": len(scored), "accuracy": round(ok / len(scored), 3) if scored else None,
                **_recall(scored, col, lambda r: r[exp])}

    def vs_cac(col, exp):
        """acc() against the expected verdict, plus the same verdicts against the real CAC outcome
        (scale / don't scale; videos never scaled are left out)."""
        scored = [r for r in rows if r[col] is not None and r["cac_call"] is not None]
        ok = sum(_scale(r[col]) == r["cac_call"] for r in scored)
        return dict(acc(col, exp), cac={"correct": ok, "n": len(scored),
                                        "accuracy": round(ok / len(scored), 3) if scored else None,
                                        **_recall(scored, col, lambda r: r["cac_call"])})

    return {
        "videos": rows,
        "verdict_accuracy": {
            "P5 text-only, model verdict": vs_cac("p5_model", "expected"),
            "P5 text-only, after rule guard": vs_cac("p5_final", "expected"),
            "P6 multimodal, model verdict": vs_cac("p6_model", "expected_multimodal"),
            "P6 multimodal, after rule guard": vs_cac("p6_final", "expected_multimodal"),
        },
        "feature_accuracy": {k: dict(v, accuracy=round(v["correct"] / v["n"], 3))
                             for k, v in feat_totals.items()},
        "manual_review": manual_vs_ai(rows, manual),
        "reviewer_timing": reviewer_timing(),
        "pipeline_timing": pipeline_timing(list(videos), manual),
        "classification": classification(rows, manual),
        "reviewers": {"all": names, "selected": picked},
        "llm": config.llm_choice(),          # the provider + model whose P5 answers (and unmixed P6 answers) were evaluated
        # a mixed run (same model id, passes on more than one provider): each P6 row's "provider" says who scored it
        "mixed": bool(rec.get("mixed")) and rec.get("prompt_id") == pid,
        "providers": sorted({r["provider"] for r in rows if r["provider"]}),
        "prompt": pid,                       # the P6-family version in the "P6" rows
        # an answer cache holds one version on one model; what can differ is coverage
        "prompt_info": {"id": pid, "scored": scored, "videos": len(videos), "other_text": stale,
                        "active": pv.active()},
    }


def _method(verdicts, truth):
    """Exact-verdict and scale / don't-scale metrics of one prompt's final verdicts on the given videos."""
    exact = [(verdicts[v], t["expected"]) for v, t in truth.items() if t.get("expected")]
    ok = sum(a == b for a, b in exact)
    out = {"expected_verdict": {"correct": ok, "n": len(exact),
                                "accuracy": round(ok / len(exact), 3) if exact else None},
           "expected_scale": confusion((_scale(verdicts[v]), _scale(t.get("expected"))) for v, t in truth.items()),
           "cac_outcome": confusion((_scale(verdicts[v]), t.get("cac_call")) for v, t in truth.items())}
    return out


def truth(folder):
    """Per video of one session folder's answer keys: {"expected", "expected_multimodal", "cac_call",
    "scenario"}, for code that measures verdicts it collected itself (scripts/prompt_evidence.py) without
    opening the keys. Read only; {} when the session has no ground truth."""
    gt, gt_media = _key("ground_truth.csv", folder), _key("ground_truth_media.csv", folder)
    out = {}
    for v, g in gt.items():
        exp = scoring.normalise_verdict(g.get("expected_verdict"))
        out[v] = {"expected": exp, "scenario": g.get("scenario"), "cac_call": _cac_call(g),
                  "expected_multimodal": scoring.normalise_verdict(
                      (gt_media.get(v) or {}).get("multimodal_expected_verdict")) or exp}
    return out


def verdict_metrics(verdicts, keys, multimodal):
    """_method() of one run's final verdicts ({video_id: verdict}) against truth() rows: P6-family prompts on
    the multimodal key, P5 on the text-only key, both on the same CAC outcome. Videos without a verdict or a
    key are left out."""
    t = {v: {"expected": keys[v]["expected_multimodal" if multimodal else "expected"], "cac_call": keys[v]["cac_call"]}
         for v, x in verdicts.items() if x and v in keys}
    return _method({v: verdicts[v] for v in t}, t)


def beats(cand, base):
    """The adoption gate's rule (see _beats) on any two confusion()-shaped dicts."""
    return _beats(cand, base)


def _beats(cand, base):
    """Whether the candidate is strictly better than the baseline on one measure (a confusion() dict).

    Never more budget on losers (false SCALE) than the baseline; then higher accuracy, or the same
    accuracy with fewer false SCALE or more winners caught."""
    if not cand["n"]:
        return None
    if cand["fp"] > base["fp"]:
        return False
    if cand["accuracy"] != base["accuracy"]:
        return cand["accuracy"] > base["accuracy"]
    return cand["fp"] < base["fp"] or (cand["recall"] or 0) > (base["recall"] or 0)


def compare_iteration(videos):
    """A prompt-version iteration against the P5 baseline, on the videos both prompts scored.

    videos: {video_id: {"p5_final", "final"}} (final verdicts after the rule guard), as frozen by
    app/iterations.py. The candidate is measured against the multimodal key when there is one, P5
    against the text-only key, both against the same real CAC outcome. The adoption gate uses the CAC
    outcome when any video has one, else the expected verdict (scale / don't scale).
    """
    gt = _key("ground_truth.csv")
    gt_media = _key("ground_truth_media.csv")
    both = {v: x for v, x in videos.items() if x.get("p5_final") and x.get("final")}
    if not gt:
        return {"videos": len(both), "baseline": None, "candidate": None, "basis": None,
                "beats_baseline": None, "why": "no ground truth yet: lock it in Evaluation > Ground truth"}
    t5, t6 = {}, {}
    for v in both:
        g = gt.get(v) or {}
        exp = scoring.normalise_verdict(g.get("expected_verdict"))
        exp_mm = scoring.normalise_verdict((gt_media.get(v) or {}).get("multimodal_expected_verdict")) or exp
        t5[v] = {"expected": exp, "cac_call": _cac_call(g)}
        t6[v] = {"expected": exp_mm, "cac_call": _cac_call(g)}
    base = _method({v: x["p5_final"] for v, x in both.items()}, t5)
    cand = _method({v: x["final"] for v, x in both.items()}, t6)
    basis = "cac_outcome" if base["cac_outcome"]["n"] else "expected_scale"
    beats = _beats(cand[basis], base[basis])
    b, c = base[basis], cand[basis]
    label = "real CAC outcome" if basis == "cac_outcome" else "expected verdict (scale / don't scale)"
    if beats is None:
        why = "no video has both prompts' verdicts and a known outcome"
    else:
        why = (f"on the {label}: accuracy {c['accuracy']} vs P5 {b['accuracy']}, false SCALE {c['fp']} vs {b['fp']}, "
               f"winners caught {c['tp']}/{c['winners']} vs {b['tp']}/{b['winners']} (n={c['n']})"
               + ("" if beats else ("; more false SCALE than P5" if c["fp"] > b["fp"] else "; not better than P5")))
    return {"videos": len(both), "baseline": base, "candidate": cand, "basis": basis,
            "beats_baseline": beats, "why": why}
