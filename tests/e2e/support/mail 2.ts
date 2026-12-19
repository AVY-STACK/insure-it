import { MAIL_URL } from './env';

export interface Mail {
  ID: string;
  Subject: string;
  From: { Address: string };
  To: { Address: string }[];
  Text: string;
  HTML: string;
  Attachments: { PartID: string; FileName: string; ContentType: string; Size: number }[];
}

async function get<T>(route: string): Promise<T> {
  const res = await fetch(`${MAIL_URL}/api/v1${route}`);
  if (!res.ok) throw new Error(`mail API answered ${res.status} for ${route}`);
  return (await res.json()) as T;
}

export async function mailsTo(address: string, subject?: RegExp): Promise<Mail[]> {
  const { messages } = await get<{ messages: Mail[] }>('/messages?limit=500');
  const wanted = messages.filter(
    (m) =>
      m.To.some((t) => t.Address.toLowerCase() === address.toLowerCase()) &&
      (!subject || subject.test(m.Subject)),
  );
  return Promise.all(wanted.map((m) => get<Mail>(`/message/${m.ID}`)));
}

/** The newest mail to this address. Use a new address per test instead of clearing the shared inbox. */
export async function waitForMail(address: string, subject?: RegExp, timeoutMs = 10_000): Promise<Mail> {
  const until = Date.now() + timeoutMs;
  for (;;) {
    const [newest] = await mailsTo(address, subject);
    if (newest) return newest;
    if (Date.now() > until) throw new Error(`no mail to ${address}${subject ? ` matching ${subject}` : ''}`);
    await new Promise((r) => setTimeout(r, 200));
  }
}

/** The link to one of the app's pages, e.g. linkIn(mail, '/accept-invite'), as path and fragment. */
export function linkIn(mail: Mail, page: string): string {
  const url = mail.Text.match(/https?:\/\/\S+/g)?.find((u) => new URL(u).pathname === page);
  if (!url) throw new Error(`no ${page} link in "${mail.Subject}"`);
  const { pathname, search, hash } = new URL(url);
  return pathname + search + hash;
}
