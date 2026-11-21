import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { QueryChips } from "./query-chips";

const query = { currency: "USD" as const, keywords: ["rtx", "3090"], max_price: 700, radius_miles: 30, location: "Fullerton, CA", exclude: ["mining"], platforms: ["ebay", "offerup", "facebook"] };

test("shows every parsed field as a chip", () => {
  render(<QueryChips query={query} onChange={() => {}} />);
  expect(screen.getByRole("button", { name: /Item: rtx 3090/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Price: ≤ \$700/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Within: 30 mi · Fullerton, CA/ })).toBeInTheDocument();
  expect(screen.getByText("mining")).toBeInTheDocument();
});

test("editing the price emits the full updated query", async () => {
  const onChange = vi.fn();
  render(<QueryChips query={query} onChange={onChange} />);
  await userEvent.click(screen.getByRole("button", { name: /Price/ }));
  const max = await screen.findByLabelText(/Max/);
  await userEvent.clear(max);
  await userEvent.type(max, "650{Enter}");
  expect(onChange).toHaveBeenCalledWith({ ...query, min_price: null, max_price: 650 });
});

test("removing an exclusion and toggling pickup", async () => {
  const onChange = vi.fn();
  render(<QueryChips query={query} onChange={onChange} />);
  await userEvent.click(screen.getByRole("button", { name: "Remove exclusion mining" }));
  expect(onChange).toHaveBeenLastCalledWith({ ...query, exclude: [] });
  await userEvent.click(screen.getByRole("button", { name: "Pickup only" }));
  expect(onChange).toHaveBeenLastCalledWith({ ...query, pickup_only: true });
});
