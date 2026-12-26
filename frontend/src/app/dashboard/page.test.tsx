import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import DashboardPage from "./page";
import HistoryPage from "../history/page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn() }) }));
vi.mock("@/lib/auth-context", () => ({
  useAuth: () => ({ firebaseUser: { displayName: "Alex" }, loading: false }),
}));
vi.mock("@/lib/firebase", () => ({
  getFirebaseAuth: () => ({ currentUser: null, authStateReady: async () => {} }),
}));

afterEach(() => vi.unstubAllGlobals());

it.each([["dashboard", DashboardPage], ["history", HistoryPage]] as const)("shows an API outage instead of empty data on %s", async (_, Page) => {
  vi.stubGlobal("fetch", async () => new Response("Internal Server Error", {
    status: 500, statusText: "Internal Server Error",
  }));
  render(<Page />);
  expect((await screen.findAllByRole("alert"))[0]).toHaveTextContent(/Director AI API/i);
  expect(screen.queryByText(/Create your first project|No analyses yet|No History Yet|0 projects/i)).toBeNull();
});
