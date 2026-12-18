/**
 * Hand-written shapes for the assumed endpoints. This is the single place to swap for types
 * generated into ./schema.gen.ts (`npm run gen:api-types`) once docs/openapi.json exists.
 */
export type { components, paths } from './schema.gen';

export type Tier = 'platform' | 'group' | 'company';
export type ThemePreference = 'system' | 'light' | 'dark';

export interface Scope {
  id: string;
  name: string;
  alias: string;
}

export interface SupportSession {
  company_name: string;
  mode: 'read_only' | 'read_write';
  ends_at: string;
}

export interface CurrentUser {
  id: string;
  name: string;
  tier: Tier;
  is_admin: boolean;
  permissions: string[];
  group: Scope | null;
  company: Scope | null;
  theme_preference: ThemePreference;
  email_notifications: boolean;
  support_session: SupportSession | null;
}

export interface AppNotification {
  id: string;
  title: string;
  body: string;
  link: string | null;
  created_at: string;
  read_at: string | null;
}

export interface NotificationPage {
  items: AppNotification[];
  unread_count: number;
}

export interface CompanyOption {
  id: string;
  name: string;
  alias: string;
}
