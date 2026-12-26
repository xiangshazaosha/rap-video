"""Local evidence, not a biometric classifier or a lip-sync verdict. Optional NumPy/OpenCV."""
import numpy as np

FPS = 25
RATE = 16000
ALERT_MS = 120


def unknown(reason):
    return {'status': 'unknown', 'reason': reason}


def lag(reference, observed, hz, *, minimum=0.60):
    """Positive = observed occurs later. Reject weak, repeated and boundary peaks."""
    x, y = (np.asarray(v, dtype=float) for v in (reference, observed))
    n = min(len(x), len(y))
    if n < hz * 1.5:
        return unknown('有效区间不足 1.5 秒')
    if not all(np.isfinite(v).all() and np.ptp(v) > 1e-5 for v in (x, y)):
        return unknown('静音、静帧或信号缺失')
    limit = min(n // 4, hz)
    scores = []
    for offset in range(-limit, limit + 1):
        start, stop = max(0, -offset), min(len(x), len(y) - offset)
        a, b = x[start:stop], y[start+offset:stop+offset]
        a, b = a - a.mean(), b - b.mean()
        denom = np.linalg.norm(a) * np.linalg.norm(b)
        scores.append((float(a @ b / denom) if denom > 1e-8 else 0., offset))
    peak, shift = max(scores)
    runner = max((s for s, d in scores if abs(d-shift) >= round(hz * .12)), default=0.)
    if peak < minimum or peak - runner < .09 or abs(shift) == limit:
        return unknown('相关性偏弱、重复节奏多解或超出搜索窗口')
    # A single isolated cut/transient must not decide alignment for the shot.
    start, stop = max(0, -shift), min(len(x), len(y)-shift)
    halves = np.array_split(np.arange(start, stop), 2)
    for idx in halves:
        a, b = x[idx], y[idx+shift]
        if min(a.std(), b.std()) < 1e-5 or np.corrcoef(a, b)[0, 1] < .30:
            return unknown('前后段不能共同支持同一偏移')
    ms = round(shift * 1000 / hz)
    return dict(status='attention' if abs(ms) >= ALERT_MS else 'measured',
                offset_ms=ms, step_ms=round(1000/hz), correlation=round(peak, 3),
                separation=round(peak-runner, 3))


def envelope(samples, hz):
    size = RATE // hz
    blocks = np.asarray(samples[:len(samples)//size*size], dtype=float).reshape(-1, size)
    if not len(blocks):
        return np.array([])
    rms = np.sqrt(np.mean(blocks**2, axis=1))
    if rms.max() < .0001:
        return np.zeros(len(blocks))
    return np.log1p(20*rms/rms.max())


def keep(shot, hz):
    a = shot.get('content_offset', 0)
    return slice(round(a*hz), round((a + shot['duration'])*hz))


def motion(frames, track=None):
    """Motion energy in an optional time-varying mouth box, otherwise whole frame."""
    if track:
        points = np.asarray(track, dtype=float)
        if (points.ndim != 2 or points.shape[1] != 5 or not np.isfinite(points).all()
                or np.any(np.diff(points[:,0]) <= 0) or np.any(points[:,1:] < 0)
                or np.any(points[:,1:] > 1) or np.any(points[:,3:] <= points[:,1:3])):
            raise ValueError('invalid region')
    values, previous = [], None
    for i, frame in enumerate(frames):
        tile = frame
        if track:
            import cv2
            h, w = frame.shape
            x1,y1,x2,y2 = (round(np.interp(i/FPS, points[:,0], points[:,k])*s)
                           for k,s in enumerate((w,h,w,h), 1))
            if min(x2-x1, y2-y1) < 5:
                raise ValueError('region too small')
            tile = cv2.resize(frame[y1:y2, x1:x2], (48, 32))
        tile = tile.astype('float32')
        if previous is not None:
            values.append(float(np.mean(np.abs(tile - previous))))
        previous = tile
    if not values:
        return np.array([])
    # Suppress isolated cuts without fabricating activity in a still shot.
    levels = np.array([values[0], *values])
    return np.minimum(levels, np.percentile(levels, 97))


def synchrony(shot, profile, frames, reference, output, mouths=None):
    """Separate audio-vs-source, visible-motion-vs-sound, and word-window checks."""
    if shot.get('audio_requirement') == 'no_audio':
        return {'status': 'not_applicable', 'reason': '无声镜头'}
    muse = profile == 'muse_timeline'
    source = 'reference_clip' if muse else 'output_audio'
    result = {'motion_clock': source, 'timing_verified': shot.get('timing_verified') is True,
              'positive_means': '音轨相对原切片晚；画面动作相对所列声音或词窗晚',
              'alert_ms': ALERT_MS, 'mouth_or_motion': {}, 'word_windows': {}}
    if muse:
        result['audio_track'] = {'status':'not_applicable', 'reason':'Muse 忽略生成音轨'}
    elif output is None or reference is None:
        result['audio_track'] = unknown('缺输出音轨或参考切片')
    else:
        interval = keep(shot, 100)
        result['audio_track'] = lag(envelope(reference, 100)[interval], envelope(output, 100)[interval], 100)
    audio = reference if muse else output
    interval = keep(shot, FPS)
    tokens = shot.get('word_timeline', [])
    checks = [result['audio_track']]
    for name, track in (mouths or {'whole_frame': None}).items():
        visual = motion(frames, track)[interval]
        if audio is None:
            av = unknown('没有可用的声音时间基准')
        else:
            av = lag(envelope(audio, FPS)[interval], visual, FPS)
        av['proxy'] = 'mouth_region' if track else 'whole_frame'
        result['mouth_or_motion'][name] = av
        checks.append(av)
        if tokens:
            active = np.zeros(len(frames))
            for t in tokens:
                if not track or t['performer'] == name:
                    active[round(t['start']*FPS):round(t['end']*FPS)] = 1
            window = lag(active[interval], visual, FPS)
            result['word_windows'][name] = window
            checks.append(window)
    statuses = {v['status'] for v in checks}
    result['status'] = ('attention' if 'attention' in statuses else
                        'limited' if 'unknown' in statuses or not mouths else 'measured')
    return result


def features(gray):
    import cv2
    if max(gray.shape) > 960:
        s = 960/max(gray.shape)
        gray = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    points, descriptors = cv2.SIFT_create(nfeatures=800).detectAndCompute(gray, None)
    return np.array([p.pt for p in points], dtype='float32'), descriptors


def match(reference, target):
    """Return geometrically consistent support and a local descriptor crop for the next shot."""
    import cv2
    src, a = reference
    dst, b = target
    if a is None or b is None or min(len(a), len(b)) < 6:
        return 0, None
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(a, b, k=2)
    good = {m.trainIdx: m.queryIdx for m,n in pairs if m.distance < .73*n.distance}
    if len(good) < 6:
        return 0, None
    points = dst[list(good)]
    _, mask = cv2.estimateAffinePartial2D(src[list(good.values())], points, method=cv2.RANSAC,
                                         ransacReprojThreshold=4)
    if mask is None:
        return 0, None
    support = points[mask.ravel().astype(bool)]
    count = len(support)
    if count < max(6, .35*len(good)) or min(np.ptp(support, axis=0)) < 10:
        return 0, None
    low, high = support.min(axis=0)-6, support.max(axis=0)+6
    inside = np.all((dst >= low) & (dst <= high), axis=1)
    return count, (dst[inside], b[inside])


def samples(shot, frames):
    interval = keep(shot, FPS)
    stop = min(interval.stop, len(frames))
    if stop <= interval.start:
        return []
    indices = np.linspace(interval.start, stop-1, 7).round().astype(int)[1:-1]
    return [(round(i/FPS, 3), features(frames[i])) for i in sorted(set(indices.tolist()))]


def continuity(card, current, previous=None, previous_id=None):
    """Anchor previous-shot evidence on the same card, never the entire background."""
    ref = features(card)
    anchors = []
    for _, sample in previous or []:
        count, crop = match(ref, sample)
        if crop is not None:
            anchors.append((count, crop))
    anchors.sort(key=lambda x: -x[0])
    records = []
    for at, sample in current:
        count, _ = match(ref, sample)
        cross = max((match(crop, sample)[0] for _, crop in anchors[:2]), default=None)
        records.append(dict(at_s=at, card_inliers=count, prior_inliers=cross))
    present = sum(bool(r['card_inliers'] or r['prior_inliers']) for r in records)
    cross_hits = sum(bool(r['prior_inliers']) for r in records)
    status = 'limited'
    if len(records) >= 3:
        if not present or (anchors and not cross_hits):
            status = 'attention' if anchors else 'limited'
        elif present < len(records)*.6:
            status = 'attention'
        elif cross_hits >= len(records)*.6:
            status = 'supported'
    return dict(status=status, prior_shot=previous_id, prior_anchored=bool(anchors),
                card_or_prior_hits=present, cross_shot_hits=cross_hits, samples=records,
                inspect_at_s=[r['at_s'] for r in records if not (r['prior_inliers'] if anchors else r['card_inliers'])])
