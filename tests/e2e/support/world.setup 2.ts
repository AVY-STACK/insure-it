/** Builds the test tenants from an empty database, the way a real customer is set up. */
import { execSync } from 'node:child_process';
import fs from 'node:fs';
import { expect, test as setup } from 'playwright/test';
import { SEED_COMMAND, STATE } from './env';
import { Api, PASSWORD, saveWorld, type Person, type World } from './world';

const PURPOSE = 'run_insurance_claims';

setup('AC-06-17, AC-06-19, AC-03-36: platform, groups, companies and subscriptions', async ({ request }) => {
  for (const f of fs.existsSync(STATE) ? fs.readdirSync(STATE) : []) {
    if (f.startsWith('totp-')) fs.rmSync(`${STATE}/${f}`);
  }
  const person = (tier: Person['tier'], name: string, email: string, alias?: string): Person => ({
    tier,
    name,
    email,
    password: PASSWORD,
    secret: '',
    ...(alias ? { alias } : {}),
  });
  const root = person('platform', 'Root Operator', 'root@platform.example');
  execSync(`${SEED_COMMAND} --name "${root.name}" --email ${root.email}`, { stdio: 'pipe' });
  const anon = new Api(request);
  const platform = await anon.enrol(root);

  const { items } = await platform.get<{ items: { id: string; purpose: string; version: number }[] }>(
    '/consent-notices',
  );
  const notice = items.find((n) => n.purpose === PURPOSE);
  expect(notice, 'the seeded consent notice').toBeDefined();
  await platform.post(`/consent-notices/${notice!.id}/publish`);
  const consent = { notice_version: notice!.version, purpose: PURPOSE };

  const world: World = {};
  for (const [project, tag] of [
    ['desktop-live', 'D'],
    ['phone-live', 'P'],
  ] as const) {
    const mail = (who: string) => `${who}@${tag.toLowerCase()}-company.example`;
    const platformAdmin = person('platform', `Platform ${tag}`, `ops-${tag.toLowerCase()}@platform.example`);
    const groupAdmin = person('group', `Group Admin ${tag}`, mail('group'), `GRP${tag}`);
    const companyAdmin = person('company', `Company Admin ${tag}`, mail('admin'), `CO${tag}`);
    const who = ({ name, email }: Person) => ({ name, email });

    await platform.post('/platform/users', { ...who(platformAdmin), is_admin: true, consent });
    await anon.enrol(platformAdmin);
    await platform.post('/groups', {
      name: `Group ${tag}`,
      alias: groupAdmin.alias,
      admin: who(groupAdmin),
      consent,
    });
    const group = await anon.enrol(groupAdmin);

    const companyName = `Company ${tag}`;
    const company = await group.post<{ id: string }>('/companies', {
      name: companyName,
      alias: companyAdmin.alias,
      allowed_domains: [mail('').slice(1)],
      admin: who(companyAdmin),
      consent,
    });
    const subscription = await group.post<{ id: string }>(`/companies/${company.id}/subscription-requests`);
    const today = new Date(Date.now() + 5.5 * 3600_000).toISOString().slice(0, 10); // the date in India
    await platform.post(`/subscriptions/${subscription.id}/activate`, { starts_on: today });
    const admin = await anon.enrol(companyAdmin);

    const roles = await admin.get<{ items: { id: string; name: string }[] }>('/roles');
    expect(roles.items.length, 'AC-05-01: four starting roles').toBe(4);
    const invited: Person[] = [];
    for (const local of ['invitee', 'resetter', 'themer', 'wrongdoer']) {
      const user = person('company', `Test ${local}`, mail(local), `CO${tag}`);
      await admin.post('/users', { ...who(user), role_ids: [roles.items[0]!.id], consent });
      invited.push(user);
    }
    world[project] = {
      group: `Group ${tag}`,
      companyId: company.id,
      companyName,
      platformAdmin,
      groupAdmin,
      companyAdmin,
      invited,
    };
  }
  saveWorld(world);
});
