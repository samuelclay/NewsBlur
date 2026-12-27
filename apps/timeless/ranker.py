"""apps/timeless/ranker.py: Adaptive session ranker (flow-v1) for Timeless Reads.

Implements continuous pace-normalized dwell & reading-depth signals, multi-interest
LogSumExp pull, asymmetric fast-flick & mute repulsion, short-term MMR near-clone
cooldown, Bayesian ridge value scoring V(x) with pessimistic LCB on exploit slots
and optimistic UCB/TS on exploration slots, reading-length rhythm pacing, and
exact Boltzmann top-K slate sampling.
"""

import base64
import math
import random
import re

import numpy as np

FLOW_VERSION = "flow-v1"

PACE_PRIOR_LOG = 0.7925  # ln(1 + 1.21s), median folded scroll dwell prior
PACE_PRIOR_N = 2
DWELL_PRIOR_WEIGHT = 4
VALUE_PRIOR_M0 = 2

VEC_DIM = 64
VAL_SCALARS = 4  # [1, log1p(saves)/5, log1p(minutes)/4, log1p(chars)/7]
VAL_DIM = VAL_SCALARS + VEC_DIM

IDLE_FOLDED_MS = 180_000
PACE_CAP_MS = 30_000
SIGNAL_CAP_MS = 60_000

REGION_WEIGHT = 2.0
NEAR_LIFT = 1.4
SITE_FATIGUE = 1.5
SAVES_BOOST = 0.35
NOV_WEIGHT = 0.12
JUNK_WEIGHT = 0.55

LSE_BETA = 3.2
PUSH_TAU = 0.22
MMR_TAU = 0.68
FLOW_VAL_W = 5.0
FLOW_PESS_C = 1.2
FLOW_OPT_C = 0.55
FLOW_OOD_W = 0.85
LOG1P_10 = math.log1p(10.0)

# Read outcome guards (mirrors readforever reaction.js)
CHARS_A_SECOND = 23.0
STAY_SHARE = 0.4
STAY_MIN_MS = 4000
SKIP_MS = 2000
MAX_READ_WPM = 650
BOUNCE_MS = 10_000
READ_MIN_MS = 15_000
DEEP_MS = 30_000

_PROJECTION_CACHE = {}


def _clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


def norm_title(title):
    return re.sub(r"[^a-z0-9]+", " ", str(title or "").lower()).strip()


def _log_dwell_seconds(ms, cap_ms):
    clamped = min(max(0.0, float(ms or 0.0)), float(cap_ms))
    return math.log1p(clamped / 1000.0)


def _get_z_projection(input_dim):
    """Fixed-seed deterministic projection matrix from embedding dim to 64-d z space."""
    mat = _PROJECTION_CACHE.get(input_dim)
    if mat is None:
        rng = np.random.RandomState(20260401 + int(input_dim))
        raw = rng.normal(0.0, 1.0 / math.sqrt(VEC_DIM), (VEC_DIM, input_dim)).astype(np.float32)
        norms = np.linalg.norm(raw, axis=1, keepdims=True) + 1e-8
        mat = raw / norms
        _PROJECTION_CACHE[input_dim] = mat
    return mat


def encode_z(vec):
    """Quantize a 64-d vector to unit-length base64 int8 (64 raw bytes)."""
    if vec is None:
        return ""
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    if arr.size != VEC_DIM:
        return ""
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-8:
        return ""
    q = np.clip(np.round((arr / norm) * 127.0), -127, 127).astype(np.int8)
    return base64.b64encode(q.tobytes()).decode("ascii")


def decode_z(b64):
    """Decode a 64-byte base64 int8 taste vector into a unit-length float32 array."""
    if not isinstance(b64, str) or not b64:
        return None
    try:
        raw = base64.b64decode(b64)
    except Exception:
        return None
    if len(raw) != VEC_DIM:
        return None
    q = np.frombuffer(raw, dtype=np.int8).astype(np.float32)
    norm = float(np.sqrt(np.dot(q, q) + 1e-6))
    return q / norm


def project_embedding_to_z(embedding):
    """Project an arbitrary dense embedding (e.g. 1536-d or 256-d) to base64 64-d int8 z."""
    if embedding is None:
        return ""
    arr = np.asarray(embedding, dtype=np.float32).reshape(-1)
    if arr.size == VEC_DIM:
        return encode_z(arr)
    if arr.size < VEC_DIM:
        return ""
    proj = _get_z_projection(arr.size)
    z = np.dot(proj, arr)
    return encode_z(z)


def update_taste_z(current_z, story_z, weight):
    """Update a user's decayed 64-d taste direction from a single interaction."""
    if not story_z or not weight:
        return current_z or ""
    v = decode_z(story_z)
    if v is None:
        return current_z or ""
    cur = decode_z(current_z) if current_z else None
    if cur is None and weight < 0:
        return current_z or ""
    decay = 0.85 if weight > 0 else 0.92
    nxt = (decay * cur if cur is not None else np.zeros(VEC_DIM, dtype=np.float32)) + float(weight) * v
    encoded = encode_z(nxt)
    return encoded or (current_z or "")


def card_reaction(linger_ms, opened, chars):
    """Classify a folded or opened card interaction as liked, skipped, or passed."""
    if opened:
        return "liked"
    if linger_ms > IDLE_FOLDED_MS:
        return "passed"
    read_ms = (max(1.0, float(chars or 600)) / CHARS_A_SECOND) * 1000.0
    if linger_ms >= max(STAY_MIN_MS, STAY_SHARE * read_ms):
        return "liked"
    return "skipped" if linger_ms < SKIP_MS else "passed"


def read_outcome(read_ms=0, depth=0.0, words=0, vote=0):
    """Judge an unfolded essay read from time, scroll depth, word count, and explicit vote."""
    ms = max(0.0, float(read_ms or 0))
    d = _clamp(float(depth or 0.0), 0.0, 1.0)
    w = max(0, int(words or 0))
    words_read = round(w * d)
    wpm = min(2000, round((words_read / ms) * 60000.0)) if (ms >= 3000 and words_read > 20) else None

    if vote == 1:
        return {"wpm": wpm, "bounced": False, "engaged": True, "reaction": "liked"}
    if vote == -1:
        return {"wpm": wpm, "bounced": False, "engaged": False, "reaction": "skipped"}

    scrolled_past = wpm is not None and wpm > MAX_READ_WPM
    bounced = (ms < 9000 and d < 0.12) or (ms < BOUNCE_MS and (wpm is None or scrolled_past))
    engaged = (not bounced) and (ms >= DEEP_MS or (ms >= READ_MIN_MS and d >= 0.35 and not scrolled_past))
    return {
        "wpm": wpm,
        "bounced": bounced,
        "engaged": engaged,
        "reaction": "skipped" if bounced else ("liked" if engaged else None),
    }


def dwell_credit(y):
    """Continuous [0, 1] online reward credit centered at 0.50 for median pace."""
    return round(_clamp(0.5 + 0.5 * math.tanh(float(y or 0.0)), 0.0, 1.0), 4)


def dwell_quality(story):
    """Online Bayesian dwell quality in [0, 1], neutral 0.50 when unseen."""
    n = max(0.0, float(story.get("dwell_n") or 0.0))
    s = max(0.0, float(story.get("dwell_sum") or 0.0))
    return (DWELL_PRIOR_WEIGHT * 0.5 + s) / (DWELL_PRIOR_WEIGHT + n)


def page_features(story):
    """Build the 68-d feature vector x(story) shared by V(x) fitting and scoring."""
    x = np.zeros(VAL_DIM, dtype=np.float32)
    x[0] = 1.0
    x[1] = math.log1p(max(0.0, float(story.get("saves") or 0.0))) / 5.0
    x[2] = math.log1p(max(0.0, float(story.get("minutes") or 1.0))) / 4.0
    x[3] = math.log1p(max(0.0, float(story.get("chars") or 600.0))) / 7.0
    z = story.get("z_vec")
    if z is None:
        z = decode_z(story.get("z"))
    if z is not None:
        x[VAL_SCALARS:] = z
    return x


def score_value(story, value_model):
    """Predict expected continuous dwell_credit and posterior std from learned ridge V(x)."""
    if not value_model:
        return None
    if int(value_model.get("n") or 0) < 10:
        return None
    w = value_model.get("w")
    if not w or len(w) != VAL_DIM:
        return None
    se = value_model.get("se")
    has_se = bool(se and len(se) == VAL_DIM)

    x = page_features(story)
    w_arr = np.asarray(w, dtype=np.float32)
    dot = float(np.dot(x, w_arr))
    if has_se:
        se_arr = np.asarray(se, dtype=np.float32)
        var_sum = float(np.dot(x * se_arr, x * se_arr))
        prior_std = _clamp(math.sqrt(max(0.0, var_sum)), 0.01, 0.35)
    else:
        prior_std = 0.08

    mean = _clamp(dot, 0.05, 0.95)
    dn = max(0.0, float(story.get("dwell_n") or 0.0))
    ds = max(0.0, float(story.get("dwell_sum") or 0.0))
    post = (VALUE_PRIOR_M0 * mean + ds) / (VALUE_PRIOR_M0 + dn)
    std = prior_std / math.sqrt(1.0 + dn / 1.5)
    return {"mean": mean, "post": post, "std": std}


def continuous_signals(trace):
    """Compute continuous pace-normalized engagement signals y_k for a session trace."""
    trace = trace or []
    n = len(trace)
    logs = [None] * n
    idle = [False] * n
    sum_l = 0.0
    count_l = 0

    for i, r in enumerate(trace):
        raw = r.get("dwell_ms") if r.get("dwell_ms") is not None else r.get("linger_ms")
        if raw is not None:
            try:
                ms = max(0.0, float(raw))
            except (TypeError, ValueError):
                continue
            if not r.get("opened") and ms > IDLE_FOLDED_MS:
                idle[i] = True
                continue
            logs[i] = _log_dwell_seconds(ms, SIGNAL_CAP_MS)
            sum_l += _log_dwell_seconds(ms, PACE_CAP_MS)
            count_l += 1

    pace_log = (sum_l + PACE_PRIOR_N * PACE_PRIOR_LOG) / (count_l + PACE_PRIOR_N)
    pace_ms = round(math.expm1(pace_log) * 1000.0)
    y = [0.0] * n

    for i, r in enumerate(trace):
        vote = int(r.get("vote") or 0)
        if vote > 0:
            y[i] = 1.2
        elif vote < 0:
            y[i] = -1.2
        elif r.get("saved") or r.get("shared"):
            y[i] = 1.1
        elif r.get("bounced") or r.get("kind") == "bounced":
            y[i] = -1.0
        elif r.get("opened"):
            read_ms = max(0.0, float(r.get("read_ms") or 0.0))
            depth = _clamp(float(r.get("depth") or 0.0), 0.0, 1.0)
            rereads = max(0, int(r.get("rereads") or 0))
            reread_boost = min(0.25, 0.08 * math.log1p(rereads)) if rereads > 0 else 0.0
            y[i] = 0.9 + 0.35 * math.log1p(read_ms / 10_000.0) * (0.4 + 0.6 * depth) + reread_boost
        elif idle[i]:
            y[i] = 0.0
        elif logs[i] is not None:
            y[i] = math.tanh(logs[i] - pace_log)
        elif r.get("kind") == "liked":
            y[i] = 0.85
        elif r.get("kind") == "skipped":
            y[i] = -0.65
        else:
            y[i] = 0.0

    return {"n": n, "pace_log": pace_log, "pace_ms": pace_ms, "y": y, "idle": idle}


def flow_state(y):
    """Adaptive explore/exploit controller driven by the last 3 cards."""
    recent = (y or [])[-3:]
    if not recent:
        return {"flow": 0.0, "boredom": 0.5, "explore_eps": 0.10}
    flow = _clamp(sum(recent) / len(recent), -1.0, 1.0)
    boredom = 1.0 / (1.0 + math.exp(2.2 * flow))
    explore_eps = round(0.06 + 0.19 * boredom, 4)
    return {"flow": flow, "boredom": boredom, "explore_eps": explore_eps}


def _center_unit(v, mu):
    c = v - mu
    ns = float(np.dot(c, c))
    if ns <= 1e-8:
        return None
    return c / math.sqrt(ns)


def _to_vec(raw):
    if raw is None:
        return None
    if isinstance(raw, np.ndarray) and raw.size == VEC_DIM:
        return raw.astype(np.float32)
    if isinstance(raw, str):
        return decode_z(raw)
    return None


def _build_flow_affinity(trace, y, candidates, interest_vecs=None, mute_vecs=None, taste_z=None):
    """Multi-interest LogSumExp pull + asymmetric push + short-term MMR in centered 64-d z space."""
    mu = np.zeros(VEC_DIM, dtype=np.float32)
    raw_cands = {}
    for p in candidates:
        v = p.get("z_vec") if p.get("z_vec") is not None else decode_z(p.get("z"))
        if v is None:
            continue
        raw_cands[p["id"]] = v
        mu += v
    if not raw_cands:
        return None
    mu /= float(len(raw_cands))

    cand_unit = {}
    for cid, v in raw_cands.items():
        cu = _center_unit(v, mu)
        if cu is not None:
            cand_unit[cid] = cu

    pos_anchors = []
    neg_anchors = []
    recent_vecs = []
    n = len(trace)
    prev_l = None

    for i, t in enumerate(trace):
        v = _to_vec(t.get("z_vec") if t.get("z_vec") is not None else t.get("taste_z") or t.get("z"))
        raw = t.get("dwell_ms") if t.get("dwell_ms") is not None else t.get("linger_ms")
        cur_l = _log_dwell_seconds(raw, SIGNAL_CAP_MS) if raw is not None else None
        dv = (cur_l - prev_l) if (cur_l is not None and prev_l is not None) else 0.0
        if cur_l is not None:
            prev_l = cur_l
        if v is None:
            continue
        cu = _center_unit(v, mu)
        if cu is None:
            continue
        age = n - 1 - i
        if age < 2:
            recent_vecs.append((cu, 1.0 if age == 0 else 0.6))
        if y[i] > 0.05:
            vel_boost = 1.0 + 0.30 * math.tanh(dv)
            w = y[i] * math.exp(-0.18 * age) * vel_boost
            pos_anchors.append((cu, w))
        elif y[i] < -0.25:
            w = abs(y[i]) * math.exp(-0.12 * age)
            neg_anchors.append((cu, w))

    tv = _to_vec(taste_z)
    if tv is not None:
        cu = _center_unit(tv, mu)
        if cu is not None:
            pos_anchors.append((cu, 0.55 * math.exp(-0.20 * n)))

    for raw in interest_vecs or []:
        v = _to_vec(raw)
        if v is None:
            continue
        cu = _center_unit(v, mu)
        if cu is not None:
            pos_anchors.append((cu, 1.65))

    for raw in mute_vecs or []:
        v = _to_vec(raw)
        if v is None:
            continue
        cu = _center_unit(v, mu)
        if cu is not None:
            neg_anchors.append((cu, 1.9))

    if not pos_anchors and not neg_anchors and not recent_vecs:
        return None
    return {
        "cand_unit": cand_unit,
        "pos_anchors": pos_anchors,
        "neg_anchors": neg_anchors,
        "recent_vecs": recent_vecs,
    }


def _eval_flow_affinity(state, cid):
    if not state:
        return 0.0, 0.0, 0.0
    cx = state["cand_unit"].get(cid)
    if cx is None:
        return 0.0, 0.0, 0.0

    pull = 0.0
    pos = state["pos_anchors"]
    if pos:
        dots = [float(np.dot(c, cx)) for c, _ in pos]
        max_d = max(dots)
        num = 0.0
        den = 0.0
        for (_, w), d in zip(pos, dots):
            num += w * math.exp(LSE_BETA * (d - max_d))
            den += w
        if den > 0.0 and num > 0.0:
            pull = max_d + math.log(num / den) / LSE_BETA

    push = 0.0
    for c, w in state["neg_anchors"]:
        excess = float(np.dot(c, cx)) - PUSH_TAU
        if excess > 0.0:
            pen = w * excess
            if pen > push:
                push = pen

    mmr = 0.0
    for c, decay in state["recent_vecs"]:
        excess = float(np.dot(c, cx)) - MMR_TAU
        if excess > 0.0:
            pen = decay * excess
            if pen > mmr:
                mmr = pen

    return pull, push, mmr


def length_pacing(minutes, prev_minutes, short_streak):
    """Avoid stacking back-to-back long essays; gently alternate pacing."""
    m = int(minutes or 0)
    if not m or not prev_minutes:
        return 1.0
    if prev_minutes >= 12:
        if m >= 12:
            return 0.84
        if m <= 6:
            return 1.16
        return 1.0
    if short_streak >= 2 and prev_minutes <= 5 and 7 <= m <= 18:
        return 1.10
    return 1.0


def score_candidates(
    candidates,
    trace=None,
    seen_sites=None,
    value_model=None,
    explore_slot=False,
    interest_vecs=None,
    mute_vecs=None,
    boosted_labels=None,
    muted_labels=None,
    taste_z=None,
    prev_minutes=None,
    short_streak=0,
    noise_scale=0.08,
    rng=None,
    prior_weight=12.0,
):
    """Score candidate essays using flow-v1."""
    rng = rng or random
    trace = trace or []
    seen_sites = seen_sites or {}
    boosted_set = {s.lower() for s in (boosted_labels or [])}
    muted_set = {s.lower() for s in (muted_labels or [])}

    sig = continuous_signals(trace)
    n = sig["n"]
    y = sig["y"]
    boredom = flow_state(y)["boredom"]

    pos_t, neg_t = {}, {}
    pos_r, neg_r, cnt_r = {}, {}, {}
    for i, item in enumerate(trace):
        topic = item.get("topic_id") if item.get("topic_id") is not None else item.get("topic")
        region = item.get("region_id") if item.get("region_id") is not None else item.get("region")
        yi = y[i]
        if region is not None:
            cnt_r[region] = cnt_r.get(region, 0) + 1
            if yi >= 0:
                pos_r[region] = pos_r.get(region, 0.0) + yi
            else:
                neg_r[region] = neg_r.get(region, 0.0) - yi
        if topic is not None:
            if yi >= 0:
                pos_t[topic] = pos_t.get(topic, 0.0) + yi
            else:
                neg_t[topic] = neg_t.get(topic, 0.0) - yi

    flow_aff = _build_flow_affinity(
        trace,
        y,
        candidates,
        interest_vecs=interest_vecs,
        mute_vecs=mute_vecs,
        taste_z=taste_z,
    )
    has_explicit = bool(interest_vecs or mute_vecs or boosted_set or muted_set)
    base_pull_w = 1.25 if has_explicit else 0.74
    pull_w = 0.35 if explore_slot else base_pull_w * (0.75 + 0.45 * (1.0 - boredom))
    flow_nov_w = NOV_WEIGHT + 0.30 * boredom

    ref_minutes = prev_minutes
    if ref_minutes is None and n > 0:
        ref_minutes = int(trace[-1].get("minutes") or 0) or None

    scored = []
    for page in candidates:
        prior = float(page.get("prior", 0.08))
        shown = max(0.0, float(page.get("shown") or 0.0))
        liked_count = max(0.0, float(page.get("liked") or 0.0))
        rate = (prior_weight * prior + liked_count) / (prior_weight + shown)
        saves = max(0.0, float(page.get("saves") or 0.0))
        save_factor = 1.0 + SAVES_BOOST * math.log1p(saves)

        junk_val = _clamp(float(page.get("junk") or 0.0), 0.0, 1.0)
        junk_mult = max(0.35, 1.0 - JUNK_WEIGHT * junk_val)

        region = page.get("region", 0)
        topic = page.get("topic", 0)
        pr = pos_r.get(region, 0.0)
        nr = neg_r.get(region, 0.0)
        reg_prob = (1.0 + pr) / (2.0 + pr + nr)
        pt = pos_t.get(topic, 0.0)
        nt = neg_t.get(topic, 0.0)
        taste_mult = (2.0 * (REGION_WEIGHT * reg_prob + pt)) / (REGION_WEIGHT + pt + nt)

        sat = cnt_r.get(region, 0) / float(n + 2)
        nov_mult = 1.0 + flow_nov_w * (1.0 - sat)
        fatigue = 1.0 / (1.0 + SITE_FATIGUE * seen_sites.get(page.get("site", ""), 0))

        # Exact tag/theme match lift and mute penalty complement vector affinity
        page_labels = {
            str(x).lower()
            for x in (
                [page.get("theme", "")]
                + list(page.get("subtopics") or [])
                + list(page.get("style_tags") or [])
            )
            if x
        }
        label_mult = 1.0
        if boosted_set and (page_labels & boosted_set):
            label_mult *= 1.85
        if muted_set and (page_labels & muted_set):
            label_mult *= 0.15

        learned = score_value(page, value_model)
        sat_support = min(1.0, math.log1p(saves) / LOG1P_10)
        if learned:
            if explore_slot:
                u_draw = abs(rng.gauss(0.0, 1.0)) if noise_scale > 0 else 1.0
                v_eff = _clamp(learned["post"] + FLOW_OPT_C * learned["std"] * u_draw, 0.05, 0.98)
            else:
                v_eff = _clamp(learned["post"] - FLOW_PESS_C * learned["std"], 0.05, 0.95)
            val_mult = math.exp(
                _clamp(FLOW_VAL_W * (v_eff - 0.5) + FLOW_OOD_W * (sat_support - 1.0), -8.0, 8.0)
            )
        else:
            val_mult = rate * save_factor * (0.5 + dwell_quality(page))

        pull, push, mmr = _eval_flow_affinity(flow_aff, page["id"])
        aff_mult = math.exp(_clamp(pull_w * pull - 1.25 * push - 0.90 * mmr, -8.0, 8.0))
        pace_mult = length_pacing(page.get("minutes"), ref_minutes, short_streak)
        soft_taste = math.pow(max(0.2, taste_mult), 0.5)
        evergreen_mult = 0.75 + 0.5 * _clamp(float(page.get("evergreen", 0.7)), 0.0, 1.0)

        base_score = (
            val_mult
            * junk_mult
            * aff_mult
            * soft_taste
            * nov_mult
            * pace_mult
            * fatigue
            * label_mult
            * evergreen_mult
        )
        jitter = 1.0 + noise_scale * (rng.random() - 0.5) * 2.0 if noise_scale > 0 else 1.0
        scored.append({"page": page, "base_score": base_score, "score": base_score * jitter})

    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored


def sample_boltzmann(eligible, tau=0.25, max_k=5, explore_eps=0.05, scores=None, rng=None):
    """Exact scale-invariant Boltzmann top-K sampling mixed with uniform exploration."""
    if not eligible:
        return None
    rng = rng or random
    k = min(max(1, max_k), len(eligible))
    if k == 1 or tau <= 0:
        return {"item": eligible[0], "prob": 1.0}
    draw_set = eligible[:k]
    eps = _clamp(float(explore_eps or 0.0), 0.0, 0.5)

    raw_scores = [scores.get(p["id"]) if scores else p.get("_score") for p in draw_set]
    has_scores = all(s is not None and s > 0 for s in raw_scores)
    probs = [0.0] * k
    if has_scores:
        logs = [math.log(max(float(s), 1e-9)) for s in raw_scores]
        max_log = max(logs)
        weights = [math.exp(_clamp((lv - max_log) / tau, -40.0, 0.0)) for lv in logs]
        total = sum(weights) or 1.0
        for i in range(k):
            probs[i] = (1.0 - eps) * (weights[i] / total) + eps / k
    else:
        for i in range(k):
            probs[i] = ((1.0 - eps) if i == 0 else 0.0) + eps / k

    u = rng.random()
    acc = 0.0
    picked_idx = k - 1
    for i, prob in enumerate(probs):
        acc += prob
        if u < acc:
            picked_idx = i
            break
    return {"item": draw_set[picked_idx], "prob": round(_clamp(probs[picked_idx], 1e-5, 1.0), 5)}


def _precompute_flow_affinities(
    trace, y, candidates, decoded_vecs, interest_vecs=None, mute_vecs=None, taste_z=None
):
    """Vectorized LogSumExp pull + asymmetric push + short-term MMR for all candidates at once."""
    cids = []
    vecs = []
    for p in candidates:
        pid = p["id"]
        v = decoded_vecs.get(pid)
        if v is not None:
            cids.append(pid)
            vecs.append(v)
    if not vecs:
        return {}

    mat = np.vstack(vecs).astype(np.float32)
    mu = mat.mean(axis=0)
    centered = mat - mu
    norms = np.sqrt(np.einsum("ij,ij->i", centered, centered))
    valid_mask = norms > 1e-4
    if not np.any(valid_mask):
        return {}

    valid_cids = [c for c, ok in zip(cids, valid_mask) if ok]
    cand_unit_mat = centered[valid_mask] / norms[valid_mask, np.newaxis]

    pos_vecs = []
    pos_weights = []
    neg_vecs = []
    neg_weights = []
    rec_vecs = []
    rec_weights = []
    n = len(trace)
    prev_l = None

    for i, t in enumerate(trace):
        v = _to_vec(t.get("z_vec") if t.get("z_vec") is not None else t.get("taste_z") or t.get("z"))
        raw = t.get("dwell_ms") if t.get("dwell_ms") is not None else t.get("linger_ms")
        cur_l = _log_dwell_seconds(raw, SIGNAL_CAP_MS) if raw is not None else None
        dv = (cur_l - prev_l) if (cur_l is not None and prev_l is not None) else 0.0
        if cur_l is not None:
            prev_l = cur_l
        if v is None:
            continue
        cu = _center_unit(v, mu)
        if cu is None:
            continue
        age = n - 1 - i
        if age < 2:
            rec_vecs.append(cu)
            rec_weights.append(1.0 if age == 0 else 0.6)
        if y[i] > 0.05:
            vel_boost = 1.0 + 0.30 * math.tanh(dv)
            pos_vecs.append(cu)
            pos_weights.append(y[i] * math.exp(-0.18 * age) * vel_boost)
        elif y[i] < -0.25:
            neg_vecs.append(cu)
            neg_weights.append(abs(y[i]) * math.exp(-0.12 * age))

    tv = _to_vec(taste_z)
    if tv is not None:
        cu = _center_unit(tv, mu)
        if cu is not None:
            pos_vecs.append(cu)
            pos_weights.append(0.55 * math.exp(-0.20 * n))

    for raw in interest_vecs or []:
        v = _to_vec(raw)
        if v is None:
            continue
        cu = _center_unit(v, mu)
        if cu is not None:
            pos_vecs.append(cu)
            pos_weights.append(1.65)

    for raw in mute_vecs or []:
        v = _to_vec(raw)
        if v is None:
            continue
        cu = _center_unit(v, mu)
        if cu is not None:
            neg_vecs.append(cu)
            neg_weights.append(1.9)

    if not pos_vecs and not neg_vecs and not rec_vecs:
        return {}

    m = len(valid_cids)
    pulls = np.zeros(m, dtype=np.float64)
    if pos_vecs:
        w_pos = np.asarray(pos_weights, dtype=np.float64)
        den = float(w_pos.sum())
        if den > 0.0:
            dots = (cand_unit_mat @ np.vstack(pos_vecs).astype(np.float32).T).astype(np.float64)
            max_d = dots.max(axis=1, keepdims=True)
            num = (np.exp(LSE_BETA * (dots - max_d)) * w_pos).sum(axis=1)
            positive = num > 0.0
            pulls[positive] = max_d[positive, 0] + np.log(num[positive] / den) / LSE_BETA

    pushes = np.zeros(m, dtype=np.float64)
    if neg_vecs:
        w_neg = np.asarray(neg_weights, dtype=np.float64)
        dots = (cand_unit_mat @ np.vstack(neg_vecs).astype(np.float32).T).astype(np.float64)
        excess = np.maximum(0.0, dots - PUSH_TAU) * w_neg
        pushes = excess.max(axis=1)

    mmrs = np.zeros(m, dtype=np.float64)
    if rec_vecs:
        w_rec = np.asarray(rec_weights, dtype=np.float64)
        dots = (cand_unit_mat @ np.vstack(rec_vecs).astype(np.float32).T).astype(np.float64)
        excess = np.maximum(0.0, dots - MMR_TAU) * w_rec
        mmrs = excess.max(axis=1)

    return {cid: (float(pulls[i]), float(pushes[i]), float(mmrs[i])) for i, cid in enumerate(valid_cids)}


def _precompute_candidate_invariants(
    candidates,
    trace,
    value_model=None,
    interest_vecs=None,
    mute_vecs=None,
    boosted_labels=None,
    muted_labels=None,
    taste_z=None,
    prior_weight=12.0,
):
    """Precompute all candidate-invariant ranker terms once before slate selection loops.

    apps/timeless/ranker.py: Eliminates repeated base64 decoding, numpy dot products,
    ridge V(x) projections, label set construction, and title normalization inside
    rank_slates()'s per-pick loop. The centering mean `mu` is intentionally fixed once
    across the initial candidate pool per rank_slates() call so late picks do not suffer
    mean collapse as the remaining pool empties.
    """
    boosted_set = {s.lower() for s in (boosted_labels or [])}
    muted_set = {s.lower() for s in (muted_labels or [])}

    sig = continuous_signals(trace)
    n = sig["n"]
    y = sig["y"]
    fstate = flow_state(y)
    boredom = fstate["boredom"]

    pos_t, neg_t = {}, {}
    pos_r, neg_r, cnt_r = {}, {}, {}
    for i, item in enumerate(trace):
        topic = item.get("topic_id") if item.get("topic_id") is not None else item.get("topic")
        region = item.get("region_id") if item.get("region_id") is not None else item.get("region")
        yi = y[i]
        if region is not None:
            cnt_r[region] = cnt_r.get(region, 0) + 1
            if yi >= 0:
                pos_r[region] = pos_r.get(region, 0.0) + yi
            else:
                neg_r[region] = neg_r.get(region, 0.0) - yi
        if topic is not None:
            if yi >= 0:
                pos_t[topic] = pos_t.get(topic, 0.0) + yi
            else:
                neg_t[topic] = neg_t.get(topic, 0.0) - yi

    decoded_vecs = {}
    for p in candidates:
        v = p.get("z_vec") if p.get("z_vec") is not None else decode_z(p.get("z"))
        if v is not None:
            decoded_vecs[p["id"]] = v

    aff_map = _precompute_flow_affinities(
        trace,
        y,
        candidates,
        decoded_vecs,
        interest_vecs=interest_vecs,
        mute_vecs=mute_vecs,
        taste_z=taste_z,
    )
    has_explicit = bool(interest_vecs or mute_vecs or boosted_set or muted_set)
    base_pull_w = 1.25 if has_explicit else 0.74
    pull_w_exploit = base_pull_w * (0.75 + 0.45 * (1.0 - boredom))
    pull_w_explore = 0.35
    flow_nov_w = NOV_WEIGHT + 0.30 * boredom

    # Vectorize ridge value model V(x) across all candidates in a single matrix multiply.
    has_value_model = bool(
        value_model
        and int(value_model.get("n") or 0) >= 10
        and value_model.get("w")
        and len(value_model.get("w")) == VAL_DIM
    )
    learned_by_id = {}
    if has_value_model and candidates:
        X = np.zeros((len(candidates), VAL_DIM), dtype=np.float32)
        X[:, 0] = 1.0
        for idx, p in enumerate(candidates):
            X[idx, 1] = math.log1p(max(0.0, float(p.get("saves") or 0.0))) / 5.0
            X[idx, 2] = math.log1p(max(0.0, float(p.get("minutes") or 1.0))) / 4.0
            X[idx, 3] = math.log1p(max(0.0, float(p.get("chars") or 600.0))) / 7.0
            z = decoded_vecs.get(p["id"])
            if z is not None:
                X[idx, VAL_SCALARS:] = z
        w_arr = np.asarray(value_model["w"], dtype=np.float32)
        dots = X @ w_arr
        se = value_model.get("se")
        if se and len(se) == VAL_DIM:
            se_arr = np.asarray(se, dtype=np.float32)
            scaled = X * se_arr
            prior_stds = np.clip(np.sqrt(np.maximum(0.0, np.einsum("ij,ij->i", scaled, scaled))), 0.01, 0.35)
        else:
            prior_stds = np.full(len(candidates), 0.08, dtype=np.float32)
        for idx, p in enumerate(candidates):
            mean = _clamp(float(dots[idx]), 0.05, 0.95)
            dn = max(0.0, float(p.get("dwell_n") or 0.0))
            ds = max(0.0, float(p.get("dwell_sum") or 0.0))
            post = (VALUE_PRIOR_M0 * mean + ds) / (VALUE_PRIOR_M0 + dn)
            std = float(prior_stds[idx]) / math.sqrt(1.0 + dn / 1.5)
            learned_by_id[p["id"]] = (post, std)

    trace_ref_minutes = int(trace[-1].get("minutes") or 0) or None if n > 0 else None

    prepared = []
    for page in candidates:
        pid = page["id"]
        prior = float(page.get("prior", 0.08))
        shown = max(0.0, float(page.get("shown") or 0.0))
        liked_count = max(0.0, float(page.get("liked") or 0.0))
        rate = (prior_weight * prior + liked_count) / (prior_weight + shown)
        saves = max(0.0, float(page.get("saves") or 0.0))
        save_factor = 1.0 + SAVES_BOOST * math.log1p(saves)

        junk_val = _clamp(float(page.get("junk") or 0.0), 0.0, 1.0)
        junk_mult = max(0.35, 1.0 - JUNK_WEIGHT * junk_val)

        region = page.get("region", 0)
        topic = page.get("topic", 0)
        pr = pos_r.get(region, 0.0)
        nr = neg_r.get(region, 0.0)
        reg_prob = (1.0 + pr) / (2.0 + pr + nr)
        pt = pos_t.get(topic, 0.0)
        nt = neg_t.get(topic, 0.0)
        taste_mult = (2.0 * (REGION_WEIGHT * reg_prob + pt)) / (REGION_WEIGHT + pt + nt)

        sat = cnt_r.get(region, 0) / float(n + 2)
        nov_mult = 1.0 + flow_nov_w * (1.0 - sat)

        label_mult = 1.0
        if boosted_set or muted_set:
            page_labels = {
                str(x).lower()
                for x in (
                    [page.get("theme", "")]
                    + list(page.get("subtopics") or [])
                    + list(page.get("style_tags") or [])
                )
                if x
            }
            if boosted_set and (page_labels & boosted_set):
                label_mult *= 1.85
            if muted_set and (page_labels & muted_set):
                label_mult *= 0.15

        pull, push, mmr = aff_map.get(pid, (0.0, 0.0, 0.0))
        aff_exploit = math.exp(_clamp(pull_w_exploit * pull - 1.25 * push - 0.90 * mmr, -8.0, 8.0))
        aff_explore = math.exp(_clamp(pull_w_explore * pull - 1.25 * push - 0.90 * mmr, -8.0, 8.0))

        soft_taste = math.pow(max(0.2, taste_mult), 0.5)
        evergreen_mult = 0.75 + 0.5 * _clamp(float(page.get("evergreen", 0.7)), 0.0, 1.0)
        common_mult = junk_mult * soft_taste * nov_mult * label_mult * evergreen_mult

        sat_support = min(1.0, math.log1p(saves) / LOG1P_10)
        learned = learned_by_id.get(pid)
        if learned is not None:
            post, std = learned
            v_eff_exploit = _clamp(post - FLOW_PESS_C * std, 0.05, 0.95)
            val_mult_exploit = math.exp(
                _clamp(FLOW_VAL_W * (v_eff_exploit - 0.5) + FLOW_OOD_W * (sat_support - 1.0), -8.0, 8.0)
            )
            exploit_base = val_mult_exploit * common_mult * aff_exploit
            explore_prefix = common_mult * aff_explore
        else:
            val_mult_static = rate * save_factor * (0.5 + dwell_quality(page))
            exploit_base = val_mult_static * common_mult * aff_exploit
            explore_prefix = val_mult_static * common_mult * aff_explore

        prepared.append(
            {
                "id": pid,
                "page": page,
                "site": page.get("site", ""),
                "region": region,
                "topic": topic,
                "minutes": int(page.get("minutes") or 0),
                "norm_title": norm_title(page.get("title")),
                "exploit_base": exploit_base,
                "explore_prefix": explore_prefix,
                "learned": learned,
                "sat_support": sat_support,
            }
        )

    return prepared, fstate["explore_eps"], trace_ref_minutes


def rank_slates(
    candidates,
    count=12,
    trace=None,
    value_model=None,
    interest_vecs=None,
    mute_vecs=None,
    boosted_labels=None,
    muted_labels=None,
    taste_z=None,
    seen_ids=None,
    serendipity=True,
    noise_scale=0.08,
    rng=None,
):
    """Select `count` diverse, paced essays in 4-card flow-v1 slates."""
    rng = rng or random
    trace = trace or []
    seen_ids = set(seen_ids or [])
    seen_titles = set()
    seen_sites = {}

    initial_remaining = []
    for p in candidates:
        pid = p.get("id")
        if not pid or pid in seen_ids:
            continue
        initial_remaining.append(p)
    if not initial_remaining or count <= 0:
        return []

    remaining, slot_eps, trace_ref_minutes = _precompute_candidate_invariants(
        initial_remaining,
        trace=trace,
        value_model=value_model,
        interest_vecs=interest_vecs,
        mute_vecs=mute_vecs,
        boosted_labels=boosted_labels,
        muted_labels=muted_labels,
        taste_z=taste_z,
    )

    chosen = []
    slate_count = 0
    slate_sites = set()
    slate_regions = set()
    slate_topics = set()
    prev_topic = None
    prev_minutes = None
    short_streak = 0

    while len(chosen) < count and remaining:
        if slate_count >= 4:
            slate_count = 0
            slate_sites = set()
            slate_regions = set()
            slate_topics = set()

        is_explore = bool(serendipity and slate_count == 3)
        ref_minutes = prev_minutes if prev_minutes is not None else trace_ref_minutes
        scored = []
        for entry in remaining:
            fatigue = 1.0 / (1.0 + SITE_FATIGUE * seen_sites.get(entry["site"], 0))
            pace_mult = length_pacing(entry["minutes"], ref_minutes, short_streak)
            if is_explore:
                learned = entry["learned"]
                if learned is not None:
                    post, std = learned
                    u_draw = abs(rng.gauss(0.0, 1.0)) if noise_scale > 0 else 1.0
                    v_eff = _clamp(post + FLOW_OPT_C * std * u_draw, 0.05, 0.98)
                    val_mult = math.exp(
                        _clamp(
                            FLOW_VAL_W * (v_eff - 0.5) + FLOW_OOD_W * (entry["sat_support"] - 1.0),
                            -8.0,
                            8.0,
                        )
                    )
                    base_score = entry["explore_prefix"] * val_mult * pace_mult * fatigue
                else:
                    base_score = entry["explore_prefix"] * pace_mult * fatigue
            else:
                base_score = entry["exploit_base"] * pace_mult * fatigue
            jitter = 1.0 + noise_scale * (rng.random() - 0.5) * 2.0 if noise_scale > 0 else 1.0
            scored.append((base_score * jitter, base_score, entry))

        scored.sort(key=lambda item: item[0], reverse=True)
        score_map = {entry["id"]: base_score for _, base_score, entry in scored}
        ordered = [entry["page"] for _, _, entry in scored]

        if is_explore:
            buckets = [
                [
                    p
                    for p in ordered
                    if p["site"] not in slate_sites
                    and p["region"] not in slate_regions
                    and p["topic"] != prev_topic
                ],
                [
                    p
                    for p in ordered
                    if p["site"] not in slate_sites
                    and p["topic"] not in slate_topics
                    and p["topic"] != prev_topic
                ],
                [p for p in ordered if p["site"] not in slate_sites],
                ordered,
            ]
            eps = slot_eps * 0.5
        elif slate_count == 0:
            buckets = [
                [p for p in ordered if p["site"] not in slate_sites and p["topic"] != prev_topic],
                [p for p in ordered if p["site"] not in slate_sites],
                ordered,
            ]
            eps = slot_eps
        else:
            buckets = [
                [p for p in ordered if p["site"] not in slate_sites and p["topic"] != prev_topic],
                [p for p in ordered if p["site"] not in slate_sites],
                ordered,
            ]
            eps = slot_eps * 0.5

        eligible = next((b for b in buckets if b), [])
        if not eligible:
            break
        draw = sample_boltzmann(eligible, tau=0.25, max_k=5, explore_eps=eps, scores=score_map, rng=rng)
        if not draw:
            break
        picked = draw["item"]
        picked_id = picked["id"]
        picked_out = dict(picked)
        picked_out["_score"] = round(score_map.get(picked_id, 0.0), 5)
        picked_out["_prob"] = draw["prob"]
        chosen.append(picked_out)

        # Update tracking & filter duplicates
        picked_title = norm_title(picked.get("title"))
        if picked_title:
            seen_titles.add(picked_title)
        seen_ids.add(picked_id)
        site = picked.get("site", "")
        seen_sites[site] = seen_sites.get(site, 0) + 1
        slate_sites.add(site)
        slate_regions.add(picked.get("region"))
        slate_topics.add(picked.get("topic"))
        prev_topic = picked.get("topic")
        mins = int(picked.get("minutes") or 0)
        prev_minutes = mins or prev_minutes
        short_streak = (short_streak + 1) if (0 < mins <= 5) else 0
        slate_count += 1

        remaining = [
            entry
            for entry in remaining
            if entry["id"] != picked_id
            and (not entry["norm_title"] or entry["norm_title"] not in seen_titles)
        ]

    return chosen


def fit_ridge_value_model(stories, ridge_lambda=8.0):
    """Fit global ridge value model V(x) predicting dwell_credit from 68-d features."""
    rows = []
    targets = []
    weights = []
    for story in stories:
        dn = int(story.get("dwell_n") or 0)
        if dn <= 0:
            continue
        ds = float(story.get("dwell_sum") or 0.0)
        rows.append(page_features(story))
        targets.append(_clamp(ds / dn, 0.0, 1.0))
        weights.append(min(float(dn), 20.0))

    n = len(rows)
    if n < 10:
        return None

    X = np.vstack(rows).astype(np.float64)
    y = np.asarray(targets, dtype=np.float64)
    w_obs = np.asarray(weights, dtype=np.float64)
    sw = np.sqrt(w_obs)[:, np.newaxis]
    Xw = X * sw
    yw = y * sw[:, 0]

    gram = Xw.T @ Xw + ridge_lambda * np.eye(VAL_DIM, dtype=np.float64)
    gram[0, 0] -= ridge_lambda * 0.9  # lighter penalty on intercept
    inv_gram = np.linalg.inv(gram)
    coef = inv_gram @ (Xw.T @ yw)
    residuals = y - (X @ coef)
    sigma2 = float(np.sum(w_obs * residuals * residuals) / max(1.0, float(np.sum(w_obs)) - VAL_DIM))
    se = np.sqrt(np.maximum(1e-6, sigma2 * np.diag(inv_gram)))

    return {
        "version": FLOW_VERSION,
        "n": n,
        "w": [round(float(v), 6) for v in coef],
        "se": [round(float(v), 6) for v in se],
    }
