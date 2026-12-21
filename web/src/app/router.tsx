import { createBrowserRouter, createMemoryRouter, Navigate } from 'react-router-dom';
import type { RouteObject } from 'react-router-dom';
import { AuthLayout } from '@/modules/auth/AuthLayout';
import { NotBuiltState } from '@/components/states';
import { PageHeading } from '@/components/PageHeading';
import { DesignGallery } from '@/modules/design/DesignGallery';
import { builtPages } from './builtPages';
import { NotFoundState, RequireSignedIn, RouteGuard } from './guards';
import { NotBuiltPage, Titled } from './pages';
import { publicRoutes, signedInRoutes } from './routes';
import type { RouteDef } from './routes';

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
      // Tab-style gallery: development builds only.
      ...(import.meta.env.DEV ? [{ path: '/design', element: <DesignGallery /> }] : []),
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
