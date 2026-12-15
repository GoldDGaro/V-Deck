// Decky Loader 3.3.1 exposes this route to its own UI, outside @decky/api.
// Keep the dependency here so a missing bridge only disables installation.
type InstallerBridge = {
  call: (
    route: "utilities/install_plugin",
    artifact: string,
    name: "V-Deck",
    version: string,
    hash: string,
    installType: 2,
  ) => Promise<void>;
};

function bridge(): InstallerBridge | undefined {
  return (window as Window & { DeckyBackend?: InstallerBridge }).DeckyBackend;
}

export function hasInstaller(): boolean {
  return typeof bridge()?.call === "function";
}

export async function requestInstall(
  uri: string,
  version: string,
  sha256: string,
): Promise<void> {
  const installer = bridge();
  if (
    typeof installer?.call !== "function" ||
    !/^file:\/\/\/[^/]/.test(uri) ||
    /[\0\r\n]/.test(uri) ||
    uri.split("/").includes("..") ||
    !/^[0-9a-f]{64}$/.test(sha256) ||
    !uri.endsWith(`/vdeck-update-${sha256}.zip`) ||
    !/^\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?$/.test(version)
  ) {
    throw new Error("Decky installer or verified package unavailable");
  }
  // UPDATE = 2. Decky opens the raw path after file://, including spaces.
  // The response only acknowledges the prompt. Decky handles OK and Cancel.
  await installer.call(
    "utilities/install_plugin",
    uri,
    "V-Deck",
    version,
    sha256,
    2,
  );
}
