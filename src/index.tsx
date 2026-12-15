import { staticClasses } from "@decky/ui";
import { definePlugin } from "@decky/api";
import { FaNetworkWired } from "react-icons/fa";
import { VDeckContent } from "./panel";
import { listenForNotifications } from "./vpn-events";

export default definePlugin(() => {
  const onDismount = listenForNotifications();
  return {
    name: "V-Deck",
    // Decky removes content when QAM is hidden unless this is set. Keep the
    // pending file-picker promise and validated form attached to the same instance.
    alwaysRender: true,
    titleView: <div className={staticClasses.Title}>V-Deck</div>,
    content: <VDeckContent />,
    icon: <FaNetworkWired />,
    onDismount,
  };
});
