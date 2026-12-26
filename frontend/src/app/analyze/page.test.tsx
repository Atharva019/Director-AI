import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AnalyzePage from "./page";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn() }),
}));
vi.mock("@/lib/auth-context", () => ({
  useAuth: () => ({ firebaseUser: { displayName: "Alex" }, loading: false }),
}));
vi.mock("@/lib/api", () => ({
  apiGet: async (path: string) => path.endsWith("usage") ? { plan: "pro" } : [],
  apiUpload: async () => ({
    image_path: "",
    analysis_result: { lighting_style: "Soft light", lights: [{ label: "Window", angle: 90 }] },
    confidence_score: 0.83,
  }),
}));

beforeEach(() => {
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL() { return "blob:preview"; }
    static revokeObjectURL() {}
  });
});
afterEach(() => vi.unstubAllGlobals());

function selectImage() {
  const { container } = render(<AnalyzePage />);
  fireEvent.change(container.querySelector('input[type="file"]')!, {
    target: { files: [new File(["test"], "scene.png", { type: "image/png" })] },
  });
}

it("keeps the preview and reports an unsaved image alongside the analysis", async () => {
  selectImage();
  fireEvent.click(screen.getByRole("button", { name: /Analyze Image/ }));
  expect(await screen.findByText("Soft light")).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent(/image could not be saved/i);
  expect(screen.getByAltText("Analyzed Scene")).toHaveAttribute("src", "blob:preview");
  expect(screen.getByText("83%")).toBeInTheDocument();
  const diagram = screen.getByRole("img", { name: "Estimated overhead lighting positions" });
  expect(diagram.querySelector("line")).toHaveAttribute("x1", "245");
  expect(screen.getByText("Window")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /New Analysis/ }));
  expect(screen.queryByAltText("Selected")).toBeNull();
});

it("cannot upload a removed file", async () => {
  selectImage();
  fireEvent.click(await screen.findByRole("button", { name: /Remove/ }));
  expect(screen.getByRole("button", { name: /Analyze Image/ })).toBeDisabled();
});
