import fs from 'node:fs';
import path from 'node:path';
import type { APIRequestContext, APIResponse } from 'playwright/test';
import { STATE } from './env';
import { linkIn, waitForMail } from './mail';
import { nextCode } from './totp';

/** Throwaway test tenants, made through the real API by world.setup.ts. One tenant per project. */
export interface Person {
  tier: 'company' | 'group' | 'platform';
  alias?: string;
  name: string;
  email: string;
  password: string;
  /** Empty until the person has set up an authenticator. */
  secret: string;
}
export interface Tenant {
  group: string;
  companyId: string;
  companyName: string;
  platformAdmin: Person;
  groupAdmin: Person;
  companyAdmin: Person;
  /** Company users who were invited and have not yet opened the link. */
  invited: Person[];
}
export type World = Record<string, Tenant>;

const file = path.join(STATE, 'world.json');
export const saveWorld = (world: World) => {
  fs.mkdirSync(STATE, { recursive: true });
  fs.writeFileSync(file, JSON.stringify(world));
};
export const tenantFor = (project: string): Tenant => {
  const tenant = (JSON.parse(fs.readFileSync(file, 'utf8')) as World)[project];
  if (!tenant) throw new Error(`no tenant for project ${project}`);
  return tenant;
};

export const PASSWORD = 'Monsoon-Ledger-42';

async function ok<T>(response: APIResponse): Promise<T> {
  if (!response.ok()) throw new Error(`${response.status()} ${response.url()}: ${await response.text()}`);
  return (response.status() === 204 ? undefined : await response.json()) as T;
}

export class Api {
  constructor(
    private readonly http: APIRequestContext,
    private readonly token?: string,
  ) {}

  private headers(): Record<string, string> {
    return this.token ? { Authorization: `Bearer ${this.token}` } : {};
  }
  async get<T>(route: string): Promise<T> {
    return ok<T>(await this.http.get(`/api/v1${route}`, { headers: this.headers() }));
  }
  async post<T>(route: string, data: object = {}): Promise<T> {
    return ok<T>(await this.http.post(`/api/v1${route}`, { headers: this.headers(), data }));
  }

  /** Opens the invite mail, sets the password and the authenticator, and returns a signed-in client. */
  async enrol(person: Person): Promise<Api> {
    const link = linkIn(await waitForMail(person.email, /invited/i), '/accept-invite');
    const token = new URLSearchParams(link.split('#')[1]).get('t');
    const { challenge_token } = await this.post<{ challenge_token: string }>('/auth/invite/accept', {
      token,
      password: person.password,
    });
    const { secret } = await this.post<{ secret: string }>('/auth/mfa/setup', { challenge_token });
    person.secret = secret;
    const { access_token } = await this.post<{ access_token: string }>('/auth/mfa/setup/confirm', {
      challenge_token,
      code: await nextCode(secret),
    });
    return new Api(this.http, access_token);
  }

  async signIn(person: Person): Promise<Api> {
    const { tier, alias, email, password } = person;
    const { challenge_token } = await this.post<{ challenge_token: string }>('/auth/sign-in', {
      tier,
      alias,
      email,
      password,
    });
    const { access_token } = await this.post<{ access_token: string }>('/auth/mfa/verify', {
      challenge_token,
      code: await nextCode(person.secret),
    });
    return new Api(this.http, access_token);
  }
}
