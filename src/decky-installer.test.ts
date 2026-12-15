import { afterEach, expect, it, vi } from "vitest";
import { hasInstaller, requestInstall } from "./decky-installer";

const hash = "ba".repeat(32);
const uri = `file:///home/test user/updates/vdeck-update-${hash}.zip`;

afterEach(() => vi.unstubAllGlobals());

it("asks Decky for an update prompt with the local file and SHA-256", async () => {
  const call = vi.fn().mockResolvedValue(undefined);
  const DeckyBackend = { call };
  vi.stubGlobal("window", { DeckyBackend });
  expect(hasInstaller()).toBe(true);
  await requestInstall(uri, "0.4.1-rc.2", hash);
  expect(call).toHaveBeenCalledExactlyOnceWith(
    "utilities/install_plugin",
    uri,
    "V-Deck",
    "0.4.1-rc.2",
    hash,
    2,
  );
  expect(call.mock.contexts[0]).toBe(DeckyBackend);
});

it("reports unavailable and rejected Decky calls without falling back to a URL", async () => {
  vi.stubGlobal("window", {});
  expect(hasInstaller()).toBe(false);
  await expect(requestInstall(uri, "0.4.1", hash)).rejects.toThrow();
  const call = vi.fn().mockRejectedValue(new Error("route unavailable"));
  vi.stubGlobal("window", { DeckyBackend: { call } });
  await expect(requestInstall(uri, "0.4.1", hash)).rejects.toThrow(
    "route unavailable",
  );
});

it("refuses nonlocal and mismatched installer payloads", async () => {
  const call = vi.fn();
  vi.stubGlobal("window", { DeckyBackend: { call } });
  for (const invalid of [
    uri.replace("file://", "https://github.com"),
    uri.replace("file://", "file://server"),
    uri.replace("updates", ".."),
    uri + ".bak",
    uri.replace(hash, "ff".repeat(32)),
  ]) {
    await expect(requestInstall(invalid, "0.4.1", hash)).rejects.toThrow();
  }
  await expect(requestInstall(uri, "dev", hash)).rejects.toThrow();
  await expect(requestInstall(uri, "0.4.1", "")).rejects.toThrow();
  expect(call).not.toHaveBeenCalled();
});
