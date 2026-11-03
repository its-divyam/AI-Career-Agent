import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { TextField } from "@/components/ui/Field";
import { ToastProvider, useToast } from "@/components/ui/Toast";

describe("Button", () => {
  it("renders children and forwards clicks", async () => {
    const onClick = vi.fn();
    const user = userEvent.setup();
    render(<Button onClick={onClick}>Save</Button>);
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("is disabled and busy while loading", () => {
    render(<Button loading>Save</Button>);
    const button = screen.getByRole("button", { name: "Save" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
  });

  it("defaults to type=button so it cannot submit forms by accident", () => {
    render(<Button>Save</Button>);
    expect(screen.getByRole("button", { name: "Save" })).toHaveAttribute(
      "type",
      "button"
    );
  });
});

describe("Badge", () => {
  it("applies the tone colour and renders its label", () => {
    render(<Badge tone="success">applied</Badge>);
    const badge = screen.getByText("applied");
    expect(badge).toHaveClass("bg-emerald-100");
  });
});

describe("EmptyState", () => {
  it("renders the title, description and action", () => {
    render(
      <EmptyState
        title="No resumes"
        description="Upload one to begin."
        action={<a href="/upload">Upload</a>}
      />
    );
    expect(screen.getByText("No resumes")).toBeInTheDocument();
    expect(screen.getByText("Upload one to begin.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Upload" })).toBeInTheDocument();
  });
});

describe("TextField", () => {
  it("associates its label and reports errors accessibly", () => {
    render(
      <TextField label="Email" value="" onChange={() => {}} error="Required" />
    );
    const input = screen.getByLabelText("Email");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAttribute("aria-describedby", `${input.id}-error`);
    expect(screen.getByRole("alert")).toHaveTextContent("Required");
  });
});

function ToastTrigger() {
  const toast = useToast();
  return (
    <button type="button" onClick={() => toast.success("Saved!")}>
      Show toast
    </button>
  );
}

describe("Toast", () => {
  it("shows a toast from a child and can dismiss it", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <ToastTrigger />
      </ToastProvider>
    );
    await user.click(screen.getByRole("button", { name: "Show toast" }));
    expect(await screen.findByText("Saved!")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Dismiss notification" })
    );
    expect(screen.queryByText("Saved!")).not.toBeInTheDocument();
  });

  it("is a safe no-op outside a provider", async () => {
    const user = userEvent.setup();
    render(<ToastTrigger />);
    await user.click(screen.getByRole("button", { name: "Show toast" }));
    expect(screen.queryByText("Saved!")).not.toBeInTheDocument();
  });
});
