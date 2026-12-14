import { ButtonItem, PanelSectionRow } from "@decky/ui";
import { useEffect, useState } from "react";
import { getImportLog, subscribeImportLog } from "./import-log";
import { t, type Language } from "./i18n";
import { cardStyle } from "./panel-ui";

export function ImportDebugLog({
  language,
}: {
  language: Language;
}): React.ReactElement | null {
  const [lines, setLines] = useState(getImportLog);
  useEffect(() => {
    setLines(getImportLog());
    return subscribeImportLog(() => setLines(getImportLog()));
  }, []);
  const [expanded, setExpanded] = useState(false);
  if (!lines.length) return null;
  return (
    <PanelSectionRow>
      <ButtonItem layout="below" onClick={() => setExpanded(!expanded)}>
        {t(language, "importDebugLog")}
      </ButtonItem>
      {expanded ? (
        <pre
          style={{
            ...cardStyle,
            whiteSpace: "pre-wrap",
            overflowWrap: "anywhere",
            fontSize: 11,
          }}
        >
          {lines.join("\n")}
        </pre>
      ) : null}
    </PanelSectionRow>
  );
}
