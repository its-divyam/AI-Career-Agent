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

import Nav from "@/components/Nav";
import { setToken } from "@/lib/auth";

beforeEach(() => {
  localStorage.clear();
  push.mockClear();
});

describe("responsive navigation", () => {
  it("hides desktop links on small screens and exposes a mobile menu", async () => {
    setToken("test-token");
    const user = userEvent.setup();
    render(<Nav />);

    const dashboard = screen.getByRole("link", { name: "Dashboard" });
    const desktopLinks = dashboard.closest("div");
    expect(desktopLinks?.className).toContain("hidden");
    expect(desktopLinks?.className).toContain("md:flex");

    const trigger = screen.getByRole("button", { name: "Open menu" });
    expect(trigger.className).toContain("md:hidden");
    await user.click(trigger);
    const mobileMenu = document.getElementById("mobile-menu");
    expect(mobileMenu?.className).toContain("md:hidden");
    expect(screen.getAllByRole("link", { name: "Dashboard" })).toHaveLength(2);
    expect(screen.getAllByRole("link", { name: "Recommended" })[1]).toHaveAttribute(
      "href",
      "/jobs/recommended"
    );
  });
});
