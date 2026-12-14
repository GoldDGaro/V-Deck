import { displayRpcError, type Language, type TranslationKey } from "./i18n";
import type { RpcResponse } from "./types";

export class DisplayedRpcError extends Error {}

export function ensureSuccess(
  response: RpcResponse,
  language: Language = "en",
  heading: TranslationKey = "genericError",
): void {
  if (!response.success) {
    throw new DisplayedRpcError(displayRpcError(language, response, heading));
  }
}
