/**
 * Shapes the app uses, taken straight from the generated schema (`npm run gen:api-types`,
 * source docs/openapi.json). Nothing is hand-written here, so a backend change shows up as a
 * type error instead of a runtime surprise.
 */
import type { components } from './schema.gen';

type S = components['schemas'];

export type { components, paths } from './schema.gen';

export type CurrentUser = S['CurrentUser'];
export type Tier = CurrentUser['tier'];
export type ThemePreference = CurrentUser['theme_preference'];
export type Scope = S['Scope'];
export type SupportSession = S['SupportSession'];
export type AppNotification = S['NotificationOut'];
export type NotificationPage = S['NotificationPage'];
export type CompanyOption = S['CompanyOption'];
export type CompanyOut = S['CompanyOut'];
export type CompanyCreate = S['CompanyCreate'];
export type GroupOut = S['GroupOut'];
export type GroupCreate = S['GroupCreate'];
export type SubscriptionOut = S['SubscriptionOut'];
export type UserOut = S['UserOut'];
export type UserCreate = S['UserCreate'];
export type UserUpdate = S['UserUpdate'];
export type RoleOut = S['RoleOut'];
export type RoleIn = S['RoleIn'];
export type PermissionOut = S['PermissionOut'];
export type PlantOut = S['PlantOut'];
export type StorageOut = S['StorageOut'];
export type DomainOut = S['DomainOut'];
export type GrantOut = S['GrantOut'];
export type GrantCreate = S['GrantCreate'];
export type AuditOut = S['AuditOut'];
export type ConsentOut = S['ConsentOut'];
export type ConsentIn = S['ConsentIn'];
export type NoticeOut = S['NoticeOut'];
export type RetentionRuleOut = S['RetentionRuleOut'];
export type PlatformOverview = S['PlatformOverview'];
export type SignInResult = S['ChallengeResponse'];
export type PolicySummary = S['PolicySummary'];
export type PolicyOut = S['PolicyOut'];
export type PolicyIn = S['PolicyIn'];
export type PolicyUpdate = S['PolicyUpdate'];
export type CoverageLineOut = S['CoverageLineOut'];
export type InstalmentOut = S['InstalmentOut'];
export type InsurerOut = S['InsurerOut'];
export type PolicyTypeOut = S['PolicyTypeOut'];
