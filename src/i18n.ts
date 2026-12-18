export type Language = "ru" | "en";

const translations = {
  en: {
    title: "V-Deck",
    addVpn: "Add VPN",
    premiumLimit:
      "All Premium slots are in use. Open Premium subscription → Active devices to free a slot.",
    premiumExpired:
      "Premium has expired. Renew your subscription, then refresh your account.",
    premiumUncertain:
      "No confirmation from Amnezia. Check Active devices before trying again. Automatic replay is disabled.",
    settings: "Settings",
    updates: "Updates",
    updateShared:
      "Decky will restart. If V-Deck is open in Steam, reopen it after the update.",
    coreOffline:
      "VPN status unknown. Check the V-Deck service or run Setup again.",
    coreMismatch: "Update both interfaces with the V-Deck installer.",
    prereleases: "Include pre-releases",
    checkUpdates: "Check for updates",
    checkingUpdates: "Checking GitHub…",
    noUpdates: "No new versions found.",
    noStableUpdates: "No new stable versions found.",
    updateAvailable: "Available",
    updatePreview: "Pre-release",
    updateTo: "Update to",
    updatePreparing: "Downloading and verifying the ZIP…",
    updateConfirm: "Confirm in Decky. If you cancel, you can try again here.",
    updateRetry: "Retry installation",
    updateInstaller:
      "The Decky installer is unavailable. Install the ZIP from GitHub manually in Decky → Developer.",
    updateVPN:
      "Turn off the VPN before installing. Wait for the network to be restored.",
    updateNetwork:
      "Could not reach GitHub. Check your connection and try again.",
    updateInvalid: "Could not verify this release. Installation stopped.",
    updateChanged: "The release changed. Check for updates again.",
    updateStorage: "Not enough space for the update.",
    updateSystemSpace:
      "Low space on system partition /var. Games use separate storage.",
    updateCacheSpace: "Not enough space in the Decky download cache.",
    updatePluginSpace: "Not enough space to install the Decky plugin.",
    updatePermissions:
      "Cannot write to the update folder. Check folder permissions.",
    updateIO: "Could not read or write the update. Try again.",
    updateSignature:
      "Could not verify the update signature. Installation stopped. Check for updates again later.",
    updateInstallFailed:
      "Could not start the installer. Check the VPN status and try again.",
    updateBusy:
      "An update operation is already in progress. Try again shortly.",
    updateLimit: "GitHub request limit reached. Try again later.",
    updateFailed: "Could not complete the update. Check for updates again.",
    back: "Back",
    cancel: "Cancel",
    save: "Save",
    confirm: "Confirm",
    delete: "Delete",
    rename: "Rename",
    diagnostics: "Diagnostics",
    refresh: "Refresh",
    exportReport: "Export diagnostic report",
    noConnections: "Add a VPN configuration to get started.",
    chooseProtocol: "Choose protocol",
    chooseFile: "Choose configuration file",
    connectionName: "Connection name",
    username: "Username",
    password: "Password",
    passphrase: "Private-key passphrase",
    import: "Import",
    imported: "VPN imported",
    importFailed: "Failed to import configuration",
    importDebugLog: "Import debug log",
    showImported: "Show saved profile",
    importWorking: "Import in progress…",
    importNameRequired: "Enter a connection name to enable Import.",
    fileNotAccessible: "The selected configuration file is not accessible",
    reportSaved: "Diagnostic report saved",
    autoConnect: "Auto-connect",
    killSwitch: "Kill Switch",
    enableKillSwitch: "Enable Kill Switch",
    notificationMode: "Decky notifications",
    notificationsErrors: "Errors only",
    notificationsAll: "All",
    notificationsOff: "Off",
    resetError: "Clear error",
    errorCode: "Error code",
    importAgain: "Check your file and import the profile again.",
    checkCredentials: "Check the login details and import the profile again.",
    retryNetwork: "Check Wi-Fi and try again.",
    retryLater: "Wait a moment and try again.",
    retryDiagnostics: "Try again. If it still fails, open Diagnostics.",
    dnsSetupFailed: "Could not configure DNS for the VPN",
    serverTimeout: "The VPN server did not respond",
    pluginUnavailable: "Could not reach V-Deck",
    language: "Language",
    automatic: "Automatic",
    russian: "Русский",
    english: "English",
    killWarning:
      "If an established VPN connection is unexpectedly lost, direct internet access stays blocked until recovery or manual VPN OFF.",
    deleteConfirm: "Delete this connection and its saved credentials?",
    disconnected: "Disconnected",
    connecting: "Connecting…",
    connected: "Connected",
    disconnecting: "Disconnecting…",
    recovering: "Recovering…",
    recoveryAttempt: "Restoring VPN · attempt {attempt} of {limit}",
    recoveryStopped: "Could not restore the VPN",
    retryDisconnect: "Finish disconnecting",
    cleanupPending: "Some VPN network settings still need to be restored.",
    recoveryHelp:
      "Check Wi-Fi, then retry. Turn VPN off to allow a direct connection.",
    retryRecovery: "Retry VPN",
    lastFailure: "Last failure",
    checkingNetwork: "Checking VPN connection…",
    unknownStatus: "Status unknown",
    vpnToggle: "Use VPN",
    statusUnavailable: "VPN status unavailable. Checking again…",
    dnsProbeFailed: "DNS did not respond through the VPN",
    trafficUnconfirmed: "Could not verify traffic through the VPN",
    endpointUnresolved: "Could not resolve the VPN server address",
    error: "Connection error",
    ping: "Ping through VPN",
    session: "Session",
    received: "Received",
    sent: "Sent",
    tunnel: "Tunnel",
    handshake_state: "Handshake / State",
    traffic: "Data transfer",
    routing: "Routing",
    internet: "Internet through VPN",
    ipv4: "IPv4",
    ipv6: "IPv6",
    external_ip: "External IP",
    deviceExternalIp: "Device external IPv4",
    checkExternalIp: "Check external IPv4 now",
    ipBefore: "V-Deck OFF · last check",
    ipAfter: "V-Deck connected · last check",
    ipChanged: "The measured IPv4 addresses differ.",
    ipUnchanged: "The measured IPv4 addresses are the same.",
    ipPrivacy:
      "Only on click: HTTPS to ipify, with icanhazip as fallback. The service sees your public IP; VPN keys and configuration are never sent. Samples stay in memory until the plugin restarts.",
    ipRoutingNote:
      "Check once with V-Deck OFF, then connect and check again. Uses current system routing; does not bypass Kill Switch. Another VPN or split routing may affect the result. This IPv4 comparison is not a full leak test.",
    ipCheckFailed: "Could not check the external IP",
    ipTlsFailed:
      "Could not verify the IP service's TLS certificate. Check device time and the technical log.",
    ipCaUnavailable: "Could not load the system's trusted CA certificates.",
    ipNetworkChanged: "The network changed during the check. Try again.",
    ipVpnBusy:
      "Wait for VPN recovery or manually turn V-Deck off before checking.",
    loading: "Loading…",
    validationFailed: "Configuration validation failed",
    migrationFailed: "Migration failed",
    genericError: "Operation failed",
    invalidConfig: "The VPN configuration is invalid or unsupported",
    credentialsRequired: "VPN credentials are required",
    authenticationFailed: "VPN authentication failed",
    handshakeTimeout: "The VPN server did not complete a handshake",
    operationInProgress: "Another VPN operation is still in progress",
    networkSetupFailed: "VPN network setup failed",
    copiedPath: "Saved to",
  },
  ru: {
    title: "V-Deck",
    addVpn: "Добавить VPN",
    premiumLimit:
      "Все места Premium заняты. Чтобы освободить место, откройте «Подписка Premium» → «Активные устройства».",
    premiumExpired:
      "Срок подписки Premium истёк. Продлите подписку и обновите данные.",
    premiumUncertain:
      "Нет подтверждения от Amnezia. Проверьте список активных устройств. Запрос не повторится автоматически.",
    settings: "Настройки",
    updates: "Обновления",
    updateShared:
      "Decky перезапустится. Если V-Deck открыт в Steam, запустите его заново после обновления.",
    coreOffline:
      "Состояние VPN неизвестно. Проверьте службу V-Deck или запустите установщик ещё раз.",
    coreMismatch: "Обновите оба интерфейса через установщик V-Deck.",
    prereleases: "Предварительные версии",
    checkUpdates: "Проверить обновления",
    checkingUpdates: "Проверяем GitHub…",
    noUpdates: "Новых версий нет.",
    noStableUpdates: "Новых стабильных версий нет.",
    updateAvailable: "Доступна версия",
    updatePreview: "Предварительная версия",
    updateTo: "Обновить до",
    updatePreparing: "Скачиваем и проверяем ZIP…",
    updateConfirm:
      "Подтвердите установку в Decky. Если отменили, можно повторить.",
    updateRetry: "Повторить установку",
    updateInstaller:
      "Установщик Decky недоступен. Установите ZIP с GitHub вручную через Decky → Developer.",
    updateVPN:
      "Перед установкой выключите VPN и дождитесь восстановления сети.",
    updateNetwork:
      "Нет связи с GitHub. Проверьте интернет и повторите попытку.",
    updateInvalid:
      "Не удалось проверить файлы обновления. Установка остановлена.",
    updateChanged: "Релиз изменился. Проверьте обновления ещё раз.",
    updateStorage: "Недостаточно места для обновления.",
    updateSystemSpace:
      "Мало места в системном разделе /var. Игры хранятся отдельно.",
    updateCacheSpace: "Мало места в кэше загрузок Decky.",
    updatePluginSpace: "Мало места для установки плагина Decky.",
    updatePermissions:
      "Запись в папку обновлений недоступна. Проверьте права доступа.",
    updateIO: "Ошибка чтения или записи обновления. Повторите попытку.",
    updateSignature:
      "Не удалось проверить подпись обновления. Установка остановлена. Проверьте обновления позже.",
    updateInstallFailed:
      "Не удалось запустить установку. Проверьте состояние VPN и повторите попытку.",
    updateBusy: "Обновление уже выполняется. Повторите попытку чуть позже.",
    updateLimit: "Достигнут лимит запросов к GitHub. Попробуйте позже.",
    updateFailed: "Произошла ошибка. Проверьте обновления ещё раз.",
    back: "Назад",
    cancel: "Отмена",
    save: "Сохранить",
    confirm: "Подтвердить",
    delete: "Удалить",
    rename: "Переименовать",
    diagnostics: "Диагностика",
    refresh: "Обновить",
    exportReport: "Экспортировать отчёт",
    noConnections: "Добавьте VPN-конфигурацию, чтобы начать.",
    chooseProtocol: "Выберите протокол",
    chooseFile: "Выбрать файл конфигурации",
    connectionName: "Название подключения",
    username: "Имя пользователя",
    password: "Пароль",
    passphrase: "Пароль приватного ключа",
    import: "Импортировать",
    imported: "VPN импортирован",
    importFailed: "Не удалось импортировать конфигурацию",
    importDebugLog: "Журнал импорта",
    showImported: "Показать сохранённый профиль",
    importWorking: "Выполняется импорт…",
    importNameRequired:
      "Введите название подключения, чтобы включить кнопку импорта.",
    fileNotAccessible: "Выбранный файл конфигурации недоступен",
    reportSaved: "Диагностический отчёт сохранён",
    autoConnect: "Автоподключение",
    killSwitch: "Kill Switch",
    enableKillSwitch: "Включить Kill Switch",
    notificationMode: "Уведомления Decky",
    notificationsErrors: "Только ошибки",
    notificationsAll: "Все",
    notificationsOff: "Выключены",
    resetError: "Сбросить ошибку",
    errorCode: "Код ошибки",
    importAgain: "Проверьте файл и импортируйте профиль заново.",
    checkCredentials:
      "Проверьте данные для входа и импортируйте профиль заново.",
    retryNetwork: "Проверьте Wi-Fi и повторите попытку.",
    retryLater: "Подождите немного и повторите попытку.",
    retryDiagnostics:
      "Повторите попытку. Если ошибка останется, откройте диагностику.",
    dnsSetupFailed: "Не удалось настроить DNS для VPN",
    serverTimeout: "Сервер VPN не ответил",
    pluginUnavailable: "Нет связи с V-Deck",
    language: "Язык",
    automatic: "Автоматически",
    russian: "Русский",
    english: "English",
    killWarning:
      "Если уже установленное VPN-соединение неожиданно пропадёт, прямой интернет останется заблокирован до восстановления VPN или ручного выключения.",
    deleteConfirm: "Удалить подключение и сохранённые данные для входа?",
    disconnected: "Отключено",
    connecting: "Подключение…",
    connected: "Подключено",
    disconnecting: "Отключение…",
    recovering: "Восстановление…",
    recoveryAttempt: "Восстанавливаем VPN · попытка {attempt} из {limit}",
    recoveryStopped: "Не удалось восстановить VPN",
    retryDisconnect: "Завершить отключение",
    cleanupPending: "Часть сетевых настроек VPN ещё требуется восстановить.",
    recoveryHelp:
      "Проверьте Wi-Fi и повторите попытку. Чтобы разрешить прямое подключение, выключите VPN.",
    retryRecovery: "Повторить подключение",
    lastFailure: "Последняя ошибка",
    checkingNetwork: "Проверяем соединение VPN…",
    unknownStatus: "Состояние неизвестно",
    vpnToggle: "Использовать VPN",
    statusUnavailable: "Состояние VPN неизвестно. Проверяем ещё раз…",
    dnsProbeFailed: "DNS не ответил через VPN",
    trafficUnconfirmed: "Не удалось подтвердить передачу данных через VPN",
    endpointUnresolved: "Не удалось определить адрес VPN-сервера",
    error: "Ошибка подключения",
    ping: "Пинг через VPN",
    session: "Сессия",
    received: "Получено",
    sent: "Отправлено",
    tunnel: "Туннель",
    handshake_state: "Handshake / состояние",
    traffic: "Передача данных",
    routing: "Маршрутизация",
    internet: "Интернет через VPN",
    ipv4: "IPv4",
    ipv6: "IPv6",
    external_ip: "Внешний IP",
    deviceExternalIp: "Внешний IPv4 устройства",
    checkExternalIp: "Проверить внешний IPv4",
    ipBefore: "V-Deck выключен · последняя проверка",
    ipAfter: "V-Deck подключён · последняя проверка",
    ipChanged: "Измеренные IPv4-адреса различаются.",
    ipUnchanged: "Измеренные IPv4-адреса совпадают.",
    ipPrivacy:
      "Только по нажатию: HTTPS-запрос к ipify, при ошибке — к icanhazip. Сервис видит ваш внешний IP; ключи и конфигурация VPN не отправляются. Результаты хранятся в памяти до перезапуска плагина.",
    ipRoutingNote:
      "Проверьте IP с выключенным V-Deck, затем подключитесь и повторите проверку. Используется текущий системный маршрут без обхода Kill Switch. Другой VPN или split tunnel могут влиять на результат. Сравнение IPv4 не заменяет проверку всех утечек.",
    ipCheckFailed: "Не удалось проверить внешний IP",
    ipTlsFailed:
      "Не удалось проверить TLS-сертификат сервиса IP. Проверьте время устройства и технический лог.",
    ipCaUnavailable:
      "Не удалось загрузить системные доверенные CA-сертификаты.",
    ipNetworkChanged: "Во время проверки сеть изменилась. Повторите запрос.",
    ipVpnBusy:
      "Дождитесь восстановления VPN или вручную выключите V-Deck перед проверкой.",
    loading: "Загрузка…",
    validationFailed: "Конфигурация не прошла проверку",
    migrationFailed: "Ошибка миграции",
    genericError: "Операция не выполнена",
    invalidConfig: "Конфигурация VPN некорректна или не поддерживается",
    credentialsRequired: "Требуются учётные данные VPN",
    authenticationFailed: "Ошибка аутентификации VPN",
    handshakeTimeout: "Сервер VPN не подтвердил подключение",
    operationInProgress: "Другая VPN-операция ещё выполняется",
    networkSetupFailed: "Не удалось настроить сеть VPN",
    copiedPath: "Сохранено в",
  },
} as const;

export type TranslationKey = keyof (typeof translations)["en"];

export function t(language: Language, key: TranslationKey): string {
  return translations[language][key];
}

const stableErrorKeys: Record<string, TranslationKey> = {
  PREMIUM_DEVICE_LIMIT: "premiumLimit",
  PREMIUM_SUBSCRIPTION_EXPIRED: "premiumExpired",
  PREMIUM_REQUEST_UNCERTAIN: "premiumUncertain",
  CORE_UNAVAILABLE: "coreOffline",
  CORE_INCOMPATIBLE: "coreMismatch",
  UPDATE_NETWORK: "updateNetwork",
  UPDATE_INVALID: "updateInvalid",
  UPDATE_SIGNATURE: "updateSignature",
  UPDATE_INSTALL_FAILED: "updateInstallFailed",
  UPDATE_CHANGED: "updateChanged",
  UPDATE_STORAGE: "updateStorage",
  UPDATE_PERMISSIONS: "updatePermissions",
  UPDATE_IO: "updateIO",
  UPDATE_VPN_ACTIVE: "updateVPN",
  UPDATE_BUSY: "updateBusy",
  UPDATE_RATE_LIMIT: "updateLimit",
  TUNNEL_MTU_UNSUPPORTED: "networkSetupFailed",
  XRAY_CONFIG_UNSUPPORTED: "invalidConfig",
  XRAY_TRAFFIC_UNCONFIRMED: "networkSetupFailed",
  XRAY_EXITED: "networkSetupFailed",
  EXTERNAL_IP_UNAVAILABLE: "ipCheckFailed",
  EXTERNAL_IP_TLS_FAILED: "ipTlsFailed",
  EXTERNAL_IP_CA_UNAVAILABLE: "ipCaUnavailable",
  EXTERNAL_IP_TIMEOUT: "ipCheckFailed",
  EXTERNAL_IP_NETWORK_CHANGED: "ipNetworkChanged",
  EXTERNAL_IP_VPN_BUSY: "ipVpnBusy",
  CREDENTIALS_REQUIRED: "credentialsRequired",
  PASSPHRASE_REQUIRED: "credentialsRequired",
  OPENVPN_AUTH_FAILED: "authenticationFailed",
  PASSPHRASE_INVALID: "authenticationFailed",
  HANDSHAKE_TIMEOUT: "handshakeTimeout",
  OPENVPN_CONNECT_TIMEOUT: "serverTimeout",
  DNS_APPLY_FAILED: "dnsSetupFailed",
  DNS_VERIFY_FAILED: "dnsSetupFailed",
  DNS_COMMAND_FAILED: "dnsSetupFailed",
  ENDPOINT_RESOLVE_TIMEOUT: "endpointUnresolved",
  START_FAILED: "error",
  BACKEND_NOT_CONNECTED: "error",
  OPERATION_RPC_FAILED: "pluginUnavailable",
  RECOVERY_EXHAUSTED: "recoveryStopped",
  OPERATION_IN_PROGRESS: "operationInProgress",
  DNS_UNAVAILABLE: "networkSetupFailed",
  ENDPOINT_RESOLVE_FAILED: "endpointUnresolved",
  CLEANUP_PENDING: "cleanupPending",
  DNS_PROBE_FAILED: "dnsProbeFailed",
  DNS_PROBE_TIMEOUT: "dnsProbeFailed",
  VPN_TRAFFIC_UNCONFIRMED: "trafficUnconfirmed",
  INTERFACE_CREATE_FAILED: "networkSetupFailed",
  COMMAND_FAILED: "networkSetupFailed",
  CONFIG_FILE_NOT_ACCESSIBLE: "fileNotAccessible",
};

export function rpcErrorMessage(
  language: Language,
  code?: string,
  fallback?: string,
): string {
  let key = code ? stableErrorKeys[code] : undefined;
  if (
    !key &&
    code &&
    (code.startsWith("CONFIG_") || code.startsWith("AMNEZIA_"))
  ) {
    key = "invalidConfig";
  }
  return key ? t(language, key) : fallback || t(language, "genericError");
}

// Keep transport details, raw backend messages and error codes out of the
// regular VPN controls. Diagnostics still includes the codes for support.
export function panelErrorMessage(language: Language, code: string): string {
  const detail = rpcErrorMessage(language, code);
  if (
    code.startsWith("UPDATE_") ||
    code === "CLEANUP_PENDING" ||
    (code.startsWith("PREMIUM_") && stableErrorKeys[code])
  )
    return detail;
  const reason = stableErrorKeys[code];
  let action: TranslationKey = "retryDiagnostics";
  if (reason === "credentialsRequired" || reason === "authenticationFailed")
    action = "checkCredentials";
  else if (detail === t(language, "invalidConfig")) action = "importAgain";
  else if (reason === "recoveryStopped") action = "recoveryHelp";
  else if (reason === "operationInProgress" || reason === "pluginUnavailable")
    action = "retryLater";
  else if (
    [
      "dnsSetupFailed",
      "dnsProbeFailed",
      "serverTimeout",
      "handshakeTimeout",
      "endpointUnresolved",
      "trafficUnconfirmed",
      "networkSetupFailed",
    ].includes(reason ?? "")
  )
    action = "retryNetwork";
  return `${detail}. ${t(language, action)}`;
}

export function displayRpcError(
  language: Language,
  response: { code?: string; message?: string },
  heading: TranslationKey = "genericError",
): string {
  const code = response.code || "RPC_FAILED";
  const title = t(language, heading);
  const detail = rpcErrorMessage(language, code, response.message);
  return [title, code, detail]
    .filter((value, index, values) => value && values.indexOf(value) === index)
    .join("\n");
}
