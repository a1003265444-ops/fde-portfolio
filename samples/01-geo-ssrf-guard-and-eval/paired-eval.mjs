/**
 * Paired Baseline vs D7/D14 Evaluation Engine with Control Group & HITL Ambiguity Quarantine.
 * Only samples matched by exact (questionId, platform, entryMode, round) enter paired diff calculation.
 */
export function evaluateSampleGate(sample) {
  const warnings = [];
  if (!sample.valid) warnings.push('INVALID_RESPONSE');
  if (sample.ambiguousBrand) warnings.push('AMBIGUOUS_BRAND');
  if (sample.unverifiedPriceOrAddress) warnings.push('UNVERIFIED_FACT');
  if (sample.mentioned && !sample.hasCitation) warnings.push('MISSING_CITATION');

  return {
    autoApproved: warnings.length === 0,
    route: warnings.length === 0 ? 'AUTO_APPROVED' : 'HITL_REVIEW_QUEUE',
    warnings,
  };
}

export function computePairedDiff(baselineSamples, retestSamples) {
  const keyOf = (s) => `${s.questionId}::${s.platform}::${s.entryMode}::${s.round}`;
  const baseMap = new Map();
  for (const s of baselineSamples) {
    if (s.approved) baseMap.set(keyOf(s), s);
  }

  const paired = { target: [], control: [] };
  for (const r of retestSamples) {
    if (!r.approved) continue;
    const b = baseMap.get(keyOf(r));
    if (!b) continue;
    const bucket = r.isControl ? paired.control : paired.target;
    bucket.push({ base: b, retest: r });
  }

  const summarize = (pairs) => {
    const n = pairs.length;
    if (n === 0) return { pairs: 0, baseRate: 0, retestRate: 0, deltaPp: 0 };
    const baseHits = pairs.filter((p) => p.base.mentioned).length;
    const retestHits = pairs.filter((p) => p.retest.mentioned).length;
    const baseRate = Number(((baseHits / n) * 100).toFixed(1));
    const retestRate = Number(((retestHits / n) * 100).toFixed(1));
    return {
      pairs: n,
      baseRate,
      retestRate,
      deltaPp: Number((retestRate - baseRate).toFixed(1)),
    };
  };

  return {
    target: summarize(paired.target),
    control: summarize(paired.control),
  };
}
