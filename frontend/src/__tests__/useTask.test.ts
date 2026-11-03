import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";

vi.mock("@/lib/api", () => ({
  api: {
    tasks: {
      status: vi.fn(),
    },
  },
}));

import { api } from "@/lib/api";
import { useTaskPoll } from "@/lib/useTask";

const mockedStatus = vi.mocked(api.tasks.status);

function renderPoll() {
  return renderHook(() => useTaskPoll(10, 3));
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});

afterEach(() => {
  vi.clearAllMocks();
  vi.useRealTimers();
});

describe("useTaskPoll", () => {
  it("starts idle", () => {
    const { result } = renderPoll();
    expect(result.current.state.status).toBe("idle");
  });

  it("immediate SUCCESS (broker-down sync fallback) resolves without polling", async () => {
    mockedStatus.mockResolvedValue({
      task_id: "t1",
      status: "SUCCESS",
      result: { have: ["Python"] },
    });
    const { result } = renderPoll();

    // The sync fallback returns SUCCESS directly from the enqueue call.
    await act(async () => {
      await result.current.start(async () => ({
        task_id: "t1",
        status: "SUCCESS",
        result: { have: ["Python"] },
      }));
    });

    expect(result.current.state.status).toBe("success");
    if (result.current.state.status === "success") {
      expect(result.current.state.result).toEqual({ have: ["Python"] });
    }
    // No polling happened — status never called.
    expect(mockedStatus).not.toHaveBeenCalled();
  });

  it("PENDING then SUCCESS: polls until success", async () => {
    mockedStatus
      .mockResolvedValueOnce({ task_id: "t1", status: "PENDING" })
      .mockResolvedValueOnce({ task_id: "t1", status: "SUCCESS", result: { ok: 1 } });
    const { result } = renderPoll();

    await act(async () => {
      await result.current.start(async () => ({ task_id: "t1", status: "PENDING" }));
    });
    expect(result.current.state.status).toBe("pending");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });

    await waitFor(() => expect(result.current.state.status).toBe("success"));
    expect(mockedStatus.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("FAILURE surfaces the task error", async () => {
    mockedStatus.mockResolvedValue({ task_id: "t1", status: "FAILURE", error: "boom" });
    const { result } = renderPoll();

    await act(async () => {
      await result.current.start(async () => ({ task_id: "t1", status: "PENDING" }));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });

    await waitFor(() => expect(result.current.state.status).toBe("error"));
    if (result.current.state.status === "error") {
      expect(result.current.state.error).toBe("boom");
    }
  });

  it("times out after maxAttempts", async () => {
    mockedStatus.mockResolvedValue({ task_id: "t1", status: "PENDING" });
    const { result } = renderPoll();

    await act(async () => {
      await result.current.start(async () => ({ task_id: "t1", status: "PENDING" }));
    });
    // 3 attempts of PENDING -> timeout
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30);
    });

    await waitFor(() => expect(result.current.state.status).toBe("error"));
    if (result.current.state.status === "error") {
      expect(result.current.state.error).toMatch(/timed out/i);
    }
  });

  it("enqueue failure surfaces the message", async () => {
    const { result } = renderPoll();
    await act(async () => {
      await result.current.start(async () => {
        throw new Error("Enqueue failed");
      });
    });
    expect(result.current.state.status).toBe("error");
    if (result.current.state.status === "error") {
      expect(result.current.state.error).toBe("Enqueue failed");
    }
  });
});
