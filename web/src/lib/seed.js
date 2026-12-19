const STORAGE_KEY = "oak-doc:comment-seed";
const encoder = new TextEncoder();

export function bytesToHex(bytes) {
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function hexToBytes(value) {
  if (typeof value !== "string" || !/^(?:[0-9a-f]{2})+$/i.test(value)) {
    throw new Error("Invalid hexadecimal value.");
  }
  return Uint8Array.from(value.match(/.{2}/g), (byte) => parseInt(byte, 16));
}

function validateSeed(seed) {
  const bytes = hexToBytes(seed);
  if (bytes.length !== 32) throw new Error("Invalid comment seed.");
  return seed.toLowerCase();
}

export function peekSeed() {
  const seed = localStorage.getItem(STORAGE_KEY);
  return seed === null ? null : validateSeed(seed);
}

export function getSeed() {
  const existing = peekSeed();
  if (existing) return existing;

  const seed = bytesToHex(crypto.getRandomValues(new Uint8Array(32)));
  localStorage.setItem(STORAGE_KEY, seed);
  return seed;
}

export async function ownerSecret(seed, commentId) {
  // Node KAT: synthetic key and mixed-case ID yield tag 9e1cdabdd512a682574d07645d47875438808da7bf6601f58a4f2198e7649a50.
  const key = await crypto.subtle.importKey(
    "raw",
    hexToBytes(validateSeed(seed)),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = await crypto.subtle.sign(
    "HMAC",
    key,
    encoder.encode(`oak-doc-comment-owner-v1:${commentId}`),
  );
  return bytesToHex(new Uint8Array(signature));
}

export async function ownerTag(secret) {
  const tag = await crypto.subtle.digest("SHA-256", hexToBytes(secret));
  return bytesToHex(new Uint8Array(tag));
}

async function recoveryChecksum(seed) {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    encoder.encode(`oak-doc-recovery-v1:${seed}`),
  );
  return bytesToHex(new Uint8Array(digest)).slice(0, 8);
}

export async function exportRecovery() {
  const seed = peekSeed();
  if (!seed) throw new Error("No comment seed is stored in this browser.");
  return `${seed}-${await recoveryChecksum(seed)}`;
}

export async function importRecovery(code) {
  const match = /^([0-9a-f]{64})-([0-9a-f]{8})$/i.exec(code.trim());
  if (!match) throw new Error("Invalid recovery code.");

  const seed = validateSeed(match[1]);
  if ((await recoveryChecksum(seed)) !== match[2].toLowerCase()) {
    throw new Error("Invalid recovery code checksum.");
  }

  localStorage.setItem(STORAGE_KEY, seed);
  return seed;
}
