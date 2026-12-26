import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { AuthProvider } from "@/lib/auth-context";
import LandingPage from "./page";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));
vi.mock("@/lib/firebase", () => ({
  onAuthChange: vi.fn(),
  signInWithEmail: vi.fn(),
  signUpWithEmail: vi.fn(),
  signOutUser: vi.fn(),
  resetPassword: vi.fn(),
}));
import * as firebase from "@/lib/firebase";

beforeEach(() => {
  vi.clearAllMocks();
});

it("renders the email form before Firebase finishes restoring the session", () => {
  render(<AuthProvider><LandingPage /></AuthProvider>);
  expect(screen.getByLabelText("Email")).toBeInTheDocument();
  expect(screen.getByLabelText("Password")).toHaveAttribute("autocomplete", "current-password");
  expect(screen.queryByText(/Google/)).toBeNull();
  expect(screen.getByRole("button", { name: "Sign In" })).toBeDisabled();
});

it("signs in with email and lets new users create an account", async () => {
  vi.mocked(firebase.onAuthChange).mockImplementation((notify) => {
    notify(null);
    return () => {};
  });
  render(<AuthProvider><LandingPage /></AuthProvider>);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@example.com" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "example123" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign In" }));
  await waitFor(() => expect(firebase.signInWithEmail).toHaveBeenCalledWith("a@example.com", "example123"));
  fireEvent.click(screen.getByRole("button", { name: "Sign Up" }));
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Alex" } });
  fireEvent.click(screen.getByRole("button", { name: "Create Account" }));
  await waitFor(() => expect(firebase.signUpWithEmail).toHaveBeenCalledWith("a@example.com", "example123", "Alex"));
});

it("allows a returning user to request a password without signing in", async () => {
  vi.mocked(firebase.onAuthChange).mockImplementation((notify) => {
    notify(null);
    return () => {};
  });
  render(<AuthProvider><LandingPage /></AuthProvider>);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@example.com" } });
  fireEvent.click(screen.getByRole("button", { name: /reset password/i }));
  expect(await screen.findByRole("status")).toHaveTextContent(/email/i);
  expect(firebase.resetPassword).toHaveBeenCalledWith("a@example.com");
  expect(firebase.signInWithEmail).not.toHaveBeenCalled();
});
