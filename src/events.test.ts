import { describe, it, expect } from "vitest";
import { notification } from "./events";
import { sortConnections } from "./model";
import type { Connection } from "./types";

const events = (...kinds: string[]) =>
  kinds.map((kind, i) => ({
    id: String(i),
    kind,
    at: "",
    connection_id: "profile",
    code: null,
  }));
describe("Decky notifications", () => {
  it("skips initial history, retries, duplicates and disabled notifications", () => {
    const sequence = events("connected", "lost", "retry");
    expect(notification(sequence, null, "all")).toBeUndefined();
    expect(notification(sequence, "0", "errors")).toBe("lost");
    expect(notification(sequence, "1", "all")).toBeUndefined();
    expect(notification(sequence, "2", "all")).toBeUndefined();
    expect(notification(sequence, "0", "off")).toBeUndefined();
  });
  it("coalesces transient failures and reports exhausted recovery", () => {
    const sequence = events("connected", "lost", "retry", "recovered");
    expect(notification(sequence, "0", "errors")).toBeUndefined();
    expect(notification(sequence, "0", "all")).toBe("recovered");
    expect(
      notification(events("connected", "lost", "exhausted"), "0", "errors"),
    ).toBe("exhausted");
  });
  it("keeps the active profile ahead of favorites", () => {
    const profiles = ["ordinary", "favorite", "active"].map(
      (id) =>
        ({ id, favorite: id === "favorite", created_at: "" }) as Connection,
    );
    expect(sortConnections(profiles, "active").map((p) => p.id)).toEqual([
      "active",
      "favorite",
      "ordinary",
    ]);
  });
});
