import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import { Navigate, Outlet, RouterProvider, createBrowserRouter, useLocation } from "react-router";
import { AppShell } from "./components/layout/AppShell";
import { Spinner } from "./components/ui";
import { ToastProvider } from "./components/ui/toast";
import "./index.css";
import { ApiError } from "./lib/api";
import { AuthProvider, useAuth } from "./lib/auth";
import { StoreProvider } from "./lib/store";
import { applyTheme } from "./lib/theme";
import { ChangePasswordPage, LoginPage } from "./pages/auth";
import { DashboardPage } from "./pages/dashboard";
import { NotFoundPage } from "./pages/not-found";

const ReservationsPage = lazy(() => import("./pages/reservations"));
const CustomersPage = lazy(() => import("./pages/customers"));
const CustomerDetailPage = lazy(() => import("./pages/customer-detail"));
const FollowUpsPage = lazy(() => import("./pages/follow-ups"));
const ClosingPage = lazy(() => import("./pages/closing"));
const ReportsPage = lazy(() => import("./pages/reports"));
const PlansPage = lazy(() => import("./pages/admin/plans"));
const StaffPage = lazy(() => import("./pages/admin/staff"));
const ShiftsPage = lazy(() => import("./pages/admin/shifts"));
const StoresPage = lazy(() => import("./pages/admin/stores"));
const BusinessPage = lazy(() => import("./pages/admin/business"));
const AuditPage = lazy(() => import("./pages/admin/audit"));
const AccountPage = lazy(() => import("./pages/account"));

applyTheme();
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => applyTheme());

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: true,
      retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
    },
  },
});

function RequireAuth({ admin }: { admin?: boolean }) {
  const { me, loading, isAdmin } = useAuth();
  const location = useLocation();
  if (loading) return <Spinner />;
  if (!me) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  if (me.must_change_password) return <Navigate to="/change-password" replace />;
  if (admin && !isAdmin) return <NotFoundPage />;
  return <Outlet />;
}

function Lazy() {
  return (
    <Suspense fallback={<Spinner />}>
      <Outlet />
    </Suspense>
  );
}

const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  { path: "/change-password", element: <ChangePasswordPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppShell />,
        children: [
          {
            element: <Lazy />,
            children: [
              { index: true, element: <DashboardPage /> },
              { path: "reservations", element: <ReservationsPage /> },
              { path: "customers", element: <CustomersPage /> },
              { path: "customers/:id", element: <CustomerDetailPage /> },
              { path: "follow-ups", element: <FollowUpsPage /> },
              { path: "closing", element: <ClosingPage /> },
              { path: "reports", element: <ReportsPage /> },
              { path: "ticket-plans", element: <PlansPage /> },
              { path: "settings/account", element: <AccountPage /> },
              {
                element: <RequireAuth admin />,
                children: [
                  { path: "staff", element: <StaffPage /> },
                  { path: "shifts", element: <ShiftsPage /> },
                  { path: "stores", element: <StoresPage /> },
                  { path: "settings/business", element: <BusinessPage /> },
                  { path: "audit", element: <AuditPage /> },
                ],
              },
              { path: "*", element: <NotFoundPage /> },
            ],
          },
        ],
      },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <StoreProvider>
            <RouterProvider router={router} />
          </StoreProvider>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
);
