"""Per-model token prices solved from Claude Code's own `cost-state` records.

Claude Code records, per session and model, the tokens used and the dollars it
computed for them. Those dollars are a linear function of five token counts,
so a least-squares fit recovers the prices Claude Code used. That keeps the
script free of a price table typed from memory: a model whose records do not
fit, or are too few to solve, stays unpriced and its dollars are left out.
"""
KEYS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
MIN_RECORDS = 5
MAX_RESIDUAL_USD = 0.01


def row(mu):
    cw = mu.get("cacheCreationInputTokens") or 0
    w5 = mu.get("cacheCreationEphemeral5mInputTokens")
    w1 = mu.get("cacheCreationEphemeral1hInputTokens") or 0
    if w5 is None:
        w5 = max(cw - w1, 0)
    return [float(mu.get("inputTokens") or 0), float(mu.get("outputTokens") or 0),
            float(mu.get("cacheReadInputTokens") or 0), float(w5), float(w1)]


def least_squares(xs, ys):
    """Solve min |X b - y| through scaled normal equations; None when X is rank-deficient."""
    n = len(xs[0])
    scale = [max(abs(x[j]) for x in xs) or 1.0 for j in range(n)]
    xs = [[x[j] / scale[j] for j in range(n)] for x in xs]
    a = [[sum(x[i] * x[j] for x in xs) for j in range(n)] + [sum(x[i] * y for x, y in zip(xs, ys))]
         for i in range(n)]
    for c in range(n):
        pivot = max(range(c, n), key=lambda r: abs(a[r][c]))
        if abs(a[pivot][c]) < 1e-9:
            return None
        a[c], a[pivot] = a[pivot], a[c]
        for r in range(n):
            if r != c:
                f = a[r][c] / a[c][c]
                a[r] = [v - f * w for v, w in zip(a[r], a[c])]
    return [a[i][n] / a[i][i] / scale[i] for i in range(n)]


def solve(cost_states):
    """{model: {key: USD per million tokens}} for every model whose records fit exactly."""
    by_model = {}
    for usage in cost_states:
        for model, mu in usage.items():
            if isinstance(mu, dict) and isinstance(mu.get("costUSD"), (int, float)):
                by_model.setdefault(model, []).append((row(mu), float(mu["costUSD"])))
    prices = {}
    for model, rows in by_model.items():
        if not model.startswith("claude-") or len(rows) < MIN_RECORDS:
            continue
        used = [j for j in range(len(KEYS)) if any(r[j] for r, _ in rows)]
        if not used:
            continue
        xs, ys = [[r[j] for j in used] for r, _ in rows], [y for _, y in rows]
        b = least_squares(xs, ys)
        if b is None or any(v < -1e-9 for v in b):
            continue
        if max(abs(sum(p * v for p, v in zip(b, x)) - y) for x, y in zip(xs, ys)) > MAX_RESIDUAL_USD:
            continue
        price = dict.fromkeys(KEYS)
        for j, v in zip(used, b):
            price[KEYS[j]] = round(max(v, 0.0) * 1e6, 6)
        prices[model] = price
    return prices


def dollars(usage, model, prices):
    """List-price dollars of one message's usage; an unpriced model or a null-priced column adds 0."""
    p = prices.get(model)
    if not p:
        return 0.0
    return sum(n * (p[k] or 0.0) for n, k in zip(split(usage), KEYS)) / 1e6


def split(usage):
    """(input, output, cache read, 5-minute write, 1-hour write); an unsplit write counts as 5-minute."""
    def n(v):
        return v if isinstance(v, (int, float)) else 0
    cw = n(usage.get("cache_creation_input_tokens"))
    cc = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
    w1 = n(cc.get("ephemeral_1h_input_tokens"))
    w5 = cc.get("ephemeral_5m_input_tokens")
    w5 = n(w5) if w5 is not None else max(cw - w1, 0)
    return (n(usage.get("input_tokens")), n(usage.get("output_tokens")),
            n(usage.get("cache_read_input_tokens")), w5, w1)
