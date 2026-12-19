export interface UsersBase {
  /** API collection: /users, /group/users or /platform/users. */
  api: '/users' | '/group/users' | '/platform/users';
  /** App path of the add and edit pages. */
  app: string;
  noun: string;
  nounSingular: string;
  /** Company users have roles, plants and an on-behalf withdrawal. */
  company: boolean;
}

export const COMPANY_USERS: UsersBase = {
  api: '/users',
  app: '/access/users',
  noun: 'people',
  nounSingular: 'person',
  company: true,
};
export const GROUP_ADMINS: UsersBase = {
  api: '/group/users',
  app: '/group/admins',
  noun: 'Group Admins',
  nounSingular: 'Group Admin',
  company: false,
};
export const PLATFORM_USERS: UsersBase = {
  api: '/platform/users',
  app: '/platform/users',
  noun: 'Platform users',
  nounSingular: 'Platform user',
  company: false,
};
