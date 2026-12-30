import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

const push = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  usePathname: () => "/dashboard",
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...rest
  }: {
    href: string;
    children: ReactNode;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("next/image", () => ({
  default: ({ alt }: { alt: string }) => (
    // eslint-disable-next-line @next/next/no-img-element -- test double for next/image
    <img alt={alt} />
  ),
}));

vi.mock("@/lib/api", () => ({
  api: {
    notifications: { unreadCount: vi.fn().mockRejectedValue(new Error("offline")) },
  },
}));

import Nav from "@/components/Nav";
import { setToken } from "@/lib/auth";

beforeEach(() => {
  localStorage.clear();
  push.mockClear();
});

describe("responsive navigation", () => {
  it("renders a fixed desktop sidebar and a mobile drawer behind one trigger", async () => {
    setToken("test-token");
    const user = userEvent.setup();
    render(<Nav />);

    // Desktop sidebar: hidden by default, shown from the lg breakpoint up.
    const sidebar = screen.getByRole("link", { name: "Dashboard" }).closest("aside");
    expect(sidebar?.className).toContain("hidden");
    expect(sidebar?.className).toContain("lg:flex");

    // The drawer trigger is only visible below the lg breakpoint.
    const trigger = screen.getByRole("button", { name: "Open menu" });
    expect(trigger.className).toContain("lg:hidden");

    await user.click(trigger);
    const drawer = document.getElementById("mobile-menu");
    expect(drawer?.className).toContain("lg:hidden");
    // Both the sidebar and the drawer expose the same nav items.
    expect(screen.getAllByRole("link", { name: "Recommended" })).toHaveLength(2);
    expect(screen.getAllByRole("link", { name: "Recommended" })[1]).toHaveAttribute(
      "href",
      "/jobs/recommended"
    );

    // The same trigger becomes the close control (it sits above the drawer).
    await user.click(screen.getByRole("button", { name: "Close menu" }));
    expect(screen.getAllByRole("link", { name: "Recommended" })).toHaveLength(1);
  });
});
