import net from 'node:net';
import dns from 'node:dns/promises';

/**
 * Deterministic SSRF guard used before outbound HTTP backlink probing in GEO Workbench.
 * Zero external dependencies (Node.js 20+).
 */
const ALLOWED_PROTOCOLS = new Set(['http:', 'https:']);

export function isPrivateOrReservedIPv4(ip) {
  const parts = ip.split('.').map(Number);
  if (parts.length !== 4 || parts.some((n) => Number.isNaN(n) || n < 0 || n > 255)) {
    return true;
  }
  const [a, b] = parts;
  if (a === 0 || a === 10 || a === 127) return true;
  if (a === 100 && b >= 64 && b <= 127) return true; // CGNAT 100.64.0.0/10
  if (a === 169 && b === 254) return true;           // Link-local / Cloud metadata 169.254.169.254
  if (a === 172 && b >= 16 && b <= 31) return true;  // Private 172.16.0.0/12
  if (a === 192 && b === 168) return true;           // Private 192.168.0.0/16
  if (a >= 224) return true;                         // Multicast & reserved
  return false;
}

export function isPrivateOrReservedIPv6(ip) {
  const norm = ip.toLowerCase();
  if (norm === '::1' || norm === '::') return true;
  if (norm.startsWith('fc') || norm.startsWith('fd')) return true; // Unique local fc00::/7
  if (norm.startsWith('fe8') || norm.startsWith('fe9') || norm.startsWith('fea') || norm.startsWith('feb')) {
    return true; // Link-local fe80::/10
  }
  if (norm.startsWith('::ffff:')) {
    const mapped = norm.slice('::ffff:'.length);
    if (net.isIPv4(mapped)) return isPrivateOrReservedIPv4(mapped);
  }
  return false;
}

export function isBlockedIp(ip) {
  const family = net.isIP(ip);
  if (family === 4) return isPrivateOrReservedIPv4(ip);
  if (family === 6) return isPrivateOrReservedIPv6(ip);
  return true;
}

/**
 * Validates target URL syntactically and against DNS resolution results.
 * Inject custom `lookupFn` in unit tests to verify DNS-rebinding & private-IP blocking deterministically.
 */
export async function assertSafeProbeUrl(rawUrl, lookupFn = dns.lookup) {
  let parsed;
  try {
    parsed = new URL(rawUrl);
  } catch {
    throw new Error('INVALID_URL');
  }

  if (!ALLOWED_PROTOCOLS.has(parsed.protocol)) {
    throw new Error(`BLOCKED_PROTOCOL:${parsed.protocol}`);
  }
  if (parsed.username || parsed.password) {
    throw new Error('BLOCKED_CREDENTIALS_IN_URL');
  }

  const host = parsed.hostname.replace(/^\[|\]$/g, '').toLowerCase();
  if (!host || host === 'localhost' || host.endsWith('.local') || host.endsWith('.internal')) {
    throw new Error(`BLOCKED_HOST:${host}`);
  }

  if (net.isIP(host)) {
    if (isBlockedIp(host)) throw new Error(`BLOCKED_IP:${host}`);
    return { url: parsed.toString(), resolvedIps: [host] };
  }

  const records = await lookupFn(host, { all: true });
  if (!records || records.length === 0) {
    throw new Error(`DNS_EMPTY:${host}`);
  }
  const resolvedIps = records.map((r) => r.address);
  for (const ip of resolvedIps) {
    if (isBlockedIp(ip)) {
      throw new Error(`BLOCKED_RESOLVED_IP:${ip}`);
    }
  }
  return { url: parsed.toString(), resolvedIps };
}
