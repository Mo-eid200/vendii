import { describe, expect, it } from "vitest";
import { bookingHref, gatewayRate, payoutTone } from "./payouts";

describe("payments ledger helpers", () => {
  it("links each entry to its booking", () => {
    expect(bookingHref({ source: "car_rental", source_id: "abc" })).toBe("/account/car-rentals?tab=host&id=abc");
  });
  it("writes the gateway rate as a percentage", () => {
    expect(gatewayRate({ gateway_fee_bps: 290 })).toBe("2.9%");
    expect(gatewayRate({ gateway_fee_bps: 150 })).toBe("1.5%");
  });
  it("marks money to act on apart from money on its way", () => {
    expect(payoutTone("due")).not.toBe(payoutTone("held"));
    expect(payoutTone("owed")).toContain("amber");
  });
});
