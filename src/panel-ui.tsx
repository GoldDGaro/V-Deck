import { PanelSectionRow } from "@decky/ui";

export const panelStyle: React.CSSProperties = {
  maxHeight: "calc(100vh - 150px)",
  overflowY: "auto",
  overflowX: "hidden",
};
export const cardStyle: React.CSSProperties = {
  width: "100%",
  boxSizing: "border-box",
  padding: "10px 12px",
  borderRadius: 8,
  background: "rgba(255,255,255,0.06)",
  overflow: "hidden",
};
export const rowStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 8,
  minWidth: 0,
};
export const actionStyle: React.CSSProperties = {
  minWidth: 0,
  width: "100%",
  boxSizing: "border-box",
  padding: "8px 10px",
  height: "auto",
  minHeight: 38,
  fontSize: 14,
  lineHeight: "20px",
  whiteSpace: "normal",
  overflowWrap: "anywhere",
  overflow: "hidden",
};

export function PanelAlert({ message }: { message: string }) {
  if (!message) return null;
  return (
    <PanelSectionRow>
      <div
        role="alert"
        style={{
          ...cardStyle,
          color: "#ff9d9d",
          overflowWrap: "anywhere",
          whiteSpace: "pre-wrap",
        }}
      >
        {message}
      </div>
    </PanelSectionRow>
  );
}
