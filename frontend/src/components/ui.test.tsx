import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Modal, StatusBadge, Toggle } from "./ui";

describe("ui primitives", () => {
  it("labels statuses with text, never color alone", () => {
    render(<StatusBadge status="waiting_approval" />);
    expect(screen.getByText("Awaiting approval")).toBeInTheDocument();
  });

  it("toggle exposes switch semantics", () => {
    const onChange = vi.fn();
    render(<Toggle label="Use knowledge" checked={false} onChange={onChange} />);
    const sw = screen.getByRole("switch", { name: "Use knowledge" });
    expect(sw).toHaveAttribute("aria-checked", "false");
    fireEvent.click(sw);
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it("modal closes on Escape", () => {
    const onClose = vi.fn();
    render(<Modal open onClose={onClose} title="Edit agent"><p>body</p></Modal>);
    expect(screen.getByRole("dialog", { name: "Edit agent" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
});
