import { describe, expect, it } from "vitest";
import "./index";

describe("traderepublic dashboard bundle", () => {
  it("registers portfolio card and dashboard strategy", () => {
    expect(customElements.get("traderepublic-portfolio-card")).toBeDefined();
    expect(customElements.get("traderepublic-session-badge")).toBeDefined();
    expect(customElements.get("ll-strategy-dashboard-traderepublic-portfolio")).toBeDefined();
  });
});
