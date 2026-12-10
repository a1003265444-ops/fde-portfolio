import test from 'node:test';
import assert from 'node:assert/strict';
import { assertSafeProbeUrl, isBlockedIp } from '../ssrf-guard.mjs';
import { evaluateSampleGate, computePairedDiff } from '../paired-eval.mjs';

test('1. blocks cloud metadata IP 169.254.169.254', async () => {
  await assert.rejects(
    () => assertSafeProbeUrl('http://169.254.169.254/latest/meta-data/'),
    /BLOCKED_IP/
  );
});

test('2. blocks loopback, RFC1918 private networks and IPv6 ULA', () => {
  for (const ip of ['127.0.0.1', '10.0.0.8', '172.16.5.1', '192.168.1.20', '::1', 'fd12::1', '::ffff:127.0.0.1']) {
    assert.equal(isBlockedIp(ip), true, `Expected ${ip} to be blocked`);
  }
  assert.equal(isBlockedIp('93.184.216.34'), false);
});

test('3. blocks non-HTTP protocols such as file:// and gopher://', async () => {
  await assert.rejects(() => assertSafeProbeUrl('file:///etc/passwd'), /BLOCKED_PROTOCOL/);
  await assert.rejects(() => assertSafeProbeUrl('gopher://127.0.0.1:6379/_INFO'), /BLOCKED_PROTOCOL/);
});

test('4. blocks DNS rebinding resolving public hostname to internal IP', async () => {
  const fakeDns = async () => [{ address: '10.20.30.40', family: 4 }];
  await assert.rejects(
    () => assertSafeProbeUrl('https://evil-rebind.example.com/article', fakeDns),
    /BLOCKED_RESOLVED_IP/
  );
});

test('5. blocks embedded credentials in URL', async () => {
  await assert.rejects(
    () => assertSafeProbeUrl('https://user:pass@example.com/post'),
    /BLOCKED_CREDENTIALS_IN_URL/
  );
});

test('6. allows public HTTPS URL resolving to public IP', async () => {
  const fakeDns = async () => [{ address: '93.184.216.34', family: 4 }];
  const res = await assertSafeProbeUrl('https://news.example.com/report', fakeDns);
  assert.deepEqual(res.resolvedIps, ['93.184.216.34']);
});

test('7. routes ambiguous brand or missing citation samples to HITL review queue', () => {
  const clean = evaluateSampleGate({ valid: true, mentioned: true, hasCitation: true });
  assert.equal(clean.autoApproved, true);
  assert.equal(clean.route, 'AUTO_APPROVED');

  const risky = evaluateSampleGate({ valid: true, mentioned: true, hasCitation: false, ambiguousBrand: true });
  assert.equal(risky.autoApproved, false);
  assert.equal(risky.route, 'HITL_REVIEW_QUEUE');
  assert.deepEqual(risky.warnings, ['AMBIGUOUS_BRAND', 'MISSING_CITATION']);
});

test('8. computes paired target uplift while keeping control group stable', () => {
  const base = [
    { questionId: 'Q1', platform: 'doubao', entryMode: 'api', round: 1, approved: true, isControl: false, mentioned: false },
    { questionId: 'Q2', platform: 'deepseek', entryMode: 'api', round: 1, approved: true, isControl: false, mentioned: true },
    { questionId: 'C1', platform: 'doubao', entryMode: 'api', round: 1, approved: true, isControl: true, mentioned: true },
  ];
  const retest = [
    { questionId: 'Q1', platform: 'doubao', entryMode: 'api', round: 1, approved: true, isControl: false, mentioned: true },
    { questionId: 'Q2', platform: 'deepseek', entryMode: 'api', round: 1, approved: true, isControl: false, mentioned: true },
    { questionId: 'C1', platform: 'doubao', entryMode: 'api', round: 1, approved: true, isControl: true, mentioned: true },
  ];
  const diff = computePairedDiff(base, retest);
  assert.equal(diff.target.pairs, 2);
  assert.equal(diff.target.deltaPp, 50.0);
  assert.equal(diff.control.pairs, 1);
  assert.equal(diff.control.deltaPp, 0.0);
});

test('9. excludes unapproved or mismatched-entryMode samples from paired diff', () => {
  const base = [
    { questionId: 'Q1', platform: 'kimi', entryMode: 'api', round: 1, approved: true, isControl: false, mentioned: false },
  ];
  const retest = [
    { questionId: 'Q1', platform: 'kimi', entryMode: 'web', round: 1, approved: true, isControl: false, mentioned: true },
    { questionId: 'Q1', platform: 'kimi', entryMode: 'api', round: 1, approved: false, isControl: false, mentioned: true },
  ];
  const diff = computePairedDiff(base, retest);
  assert.equal(diff.target.pairs, 0);
});
