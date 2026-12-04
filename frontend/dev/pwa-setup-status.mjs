/** Read-only local setup check. Never returns certificate, key, email or file paths. */
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { X509Certificate, createPrivateKey, createPublicKey } from 'node:crypto';
import { isIP } from 'node:net';

const publicKey = key => createPublicKey(key).export({ type: 'spki', format: 'der' });

export async function readPwaSetupStatus(directory) {
  if (!directory) return { state: 'missing' };
  let settings;
  try { settings = await readFile(join(directory, 'settings.json'), 'utf8'); }
  catch (error) { return { state: error.code === 'ENOENT' ? 'missing' : 'incomplete' }; }
  try {
    const config = JSON.parse(settings);
    const origin = new URL(config.origin);
    if (![1, 2].includes(config.settingsVersion ?? 1) || origin.protocol !== 'https:' ||
        origin.username || origin.password || origin.pathname !== '/' || origin.search || origin.hash ||
        Number(origin.port || 443) !== config.httpsPort ||
        !/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(config.contact ?? '')) throw Error('CONFIG');
    const [caPem, caKeyPem, leafPem, leafKeyPem, vapidPem] = await Promise.all([
      'tls/ca.pem', 'tls/ca-key.pem', 'tls/server.pem', 'tls/server-key.pem', 'push/private.pem',
    ].map(file => readFile(join(directory, file))));
    const ca = new X509Certificate(caPem), leaf = new X509Certificate(leafPem);
    const caKey = createPrivateKey(caKeyPem), leafKey = createPrivateKey(leafKeyPem), vapid = createPrivateKey(vapidPem);
    const now = Date.now();
    if (!ca.ca || !ca.verify(ca.publicKey) || !leaf.verify(ca.publicKey) ||
        [ca, leaf].some(cert => Date.parse(cert.validFrom) > now || Date.parse(cert.validTo) <= now) ||
        !publicKey(caKey).equals(ca.publicKey.export({ type: 'spki', format: 'der' })) ||
        !publicKey(leafKey).equals(leaf.publicKey.export({ type: 'spki', format: 'der' })) ||
        vapid.asymmetricKeyType !== 'ec' || vapid.asymmetricKeyDetails?.namedCurve !== 'prime256v1') throw Error('KEYS');
    const host = origin.hostname;
    if (isIP(host) ? !leaf.checkIP(host) : !host.endsWith('.local') || !leaf.checkHost(host)) throw Error('HOST');
    return { state: 'ready', origin: origin.origin };
  } catch { return { state: 'incomplete' }; }
}
