import { createBrowserRouter, createMemoryRouter, Navigate } from 'react-router-dom';
import type { RouteObject } from 'react-router-dom';
import { AcceptInvitePage } from '@/modules/auth/AcceptInvitePage';
import { AuthLayout } from '@/modules/auth/AuthLayout';
import { ForgotPasswordPage } from '@/modules/auth/ForgotPasswordPage';
import { MfaSetupPage } from '@/modules/auth/MfaSetupPage';
import { ResetPasswordPage } from '@/modules/auth/ResetPasswordPage';
import { SignInPage } from '@/modules/auth/SignInPage';
import { NotBuiltState } from '@/components/states';
import { PageHeading } from '@/components/PageHeading';
import { NotFoundState, RequireSignedIn, RouteGuard } from './guards';
import { NotBuiltPage, Titled } from './pages';
import { publicRoutes, signedInRoutes } from './routes';
import type { RouteDef } from './routes';

/** Pages that exist. A route not listed here renders the "not built yet" state, whatever its `built` flag. */
const builtPages: Record<string, () => React.ReactNode> = {
  P1: () => <SignInPage />,
  P2: () => <MfaSetupPage />,
  P3a: () => <ForgotPasswordPage />,
  P3b: () => <ResetPasswordPage />,
  P4: () => <AcceptInvitePage />,
};

function PublicNotBuilt({ route }: { route: RouteDef }) {
  return (
    <AuthLayout>
      <PageHeading>{route.title}</PageHeading>
      <NotBuiltState title={route.title} />
    </AuthLayout>
  );
}

function publicRoute(route: RouteDef): RouteObject {
  const page = route.built ? builtPages[route.id]?.() : undefined;
  return {
    // Secure and surveyor links carry their token in the fragment, after a path segment-less URL.
    path: route.path,
    element: <Titled title={route.title}>{page ?? <PublicNotBuilt route={route} />}</Titled>,
  };
}

function signedInRoute(route: RouteDef): RouteObject {
  const page = route.built ? builtPages[route.id]?.() : undefined;
  return {
    path: route.path,
    element: (
      <Titled title={route.title}>
        <RouteGuard route={route}>{page ?? <NotBuiltPage route={route} />}</RouteGuard>
      </Titled>
    ),
  };
}

export const routeObjects: RouteObject[] = [
  ...publicRoutes.map(publicRoute),
  {
    element: <RequireSignedIn />,
    children: [
      ...signedInRoutes.map(signedInRoute),
      { path: '/access', element: <Navigate to="/access/users" replace /> },
      {
        path: '*',
        element: (
          <Titled title="Page not found">
            <NotFoundState />
          </Titled>
        ),
      },
    ],
  },
];

export const createAppRouter = () => createBrowserRouter(routeObjects);
export const createTestRouter = (path: string) =>
  createMemoryRouter(routeObjects, { initialEntries: [path] });
