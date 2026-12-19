import { createHash, createHmac } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { STATE } from './env';

const STEP_MS = 30_000;

export function base32Decode(text: string): Buffer {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const bytes: number[] = [];
  let bits = 0;
  let value = 0;
  for (const char of text.replace(/[\s=]/g, '').toUpperCase()) {
    const index = alphabet.indexOf(char);
    if (index < 0) throw new Error('not base32');
    value = ((value << 5) | index) & 0xfff;
    bits += 5;
    if (bits >= 8) {
      bits -= 8;
      bytes.push((value >> bits) & 0xff);
    }
  }
  return Buffer.from(bytes);
}

/** RFC 6238 with SHA-1, 30 seconds and 6 digits, as authenticator apps use. */
export function totpAt(secret: string, step: number): string {
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const mac = createHmac('sha1', base32Decode(secret)).update(counter).digest();
  const offset = mac[mac.length - 1]! & 0x0f;
  return String((mac.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, '0');
}

/**
 * The next code the server will accept for this secret. The server takes each time step once and one
 * step of clock drift, so back-to-back sign-ins use the next step, and wait when that is too far ahead.
 * The last step used is kept on disk because Playwright restarts workers after a failure.
 */
export async function nextCode(secret: string): Promise<string> {
  const file = path.join(STATE, `totp-${createHash('sha256').update(secret).digest('hex').slice(0, 16)}`);
  const last = fs.existsSync(file) ? Number(fs.readFileSync(file, 'utf8')) : 0;
  const now = () => Math.floor(Date.now() / STEP_MS);
  const step = Math.max(now(), last + 1);
  while (step > now() + 1) await new Promise((r) => setTimeout(r, 500));
  fs.mkdirSync(STATE, { recursive: true });
  fs.writeFileSync(file, String(step));
  return totpAt(secret, step);
}
