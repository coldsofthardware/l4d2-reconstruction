# Offline Steam Surface Inventory (Windows)

`replacements/steam/steam_api_l4d2.cpp` is generated directly from L4D2's 2013 `public/steam/isteam*.h` headers via `replacements/steam/gen_steam_api.py` and linked with MSVC 2010 (`v100`) to `bin/steam_api.dll` (60 C exports). Generating directly against the game's headers guarantees compiler-verified vtable layouts across all 17 Steamworks interfaces with zero manual slot-offset drift.

## Runtime Tracing

Set `L4D2_STEAM_TRACE=<path>` in the environment before launching `left4dead2.exe` or `srcds.exe`. On first hit of each unique export, interface lookup, or virtual method, `steam_api.dll` logs `FIRST <kind>|<name>[|<detail>]` and flushes per-symbol call counts on `SteamAPI_Shutdown` / `SteamGameServer_Shutdown` / `DLL_PROCESS_DETACH`.

## Runtime-Observed Interfaces (15 Requested at Boot + Map Load)

Verified across:
- `left4dead2.exe -windowed -w 1280 -h 720 -novid +mat_queue_mode 0 +map c1m1_hotel` (without `-insecure`, full auth + spawn + clean `quit`)
- `left4dead2.exe` on `c2m1_highway` and `c5m1_waterfront` (without `-insecure`)
- `srcds.exe -console -game left4dead2 -port 27016 +maxplayers 4 +map c1m1_hotel`

| Interface Version | Category | Implemented Behavior |
|---|---|---|
| `SteamUser016` | Boot + Auth | `GetSteamID` (configurable via `L4D2_STEAM_ID`), `BLoggedOn` (`true`), `GetAuthSessionTicket` + `InitiateGameConnection` (32-byte deterministic offline ticket + `GetAuthSessionTicketResponse_t`), `BeginAuthSession` (`ValidateAuthTicketResponse_t` OK), `EndAuthSession`, `CancelAuthTicket`, `UserHasLicenseForApp` (`HasLicense`), `GetUserDataFolder` |
| `SteamFriends013` | Boot + UI | `GetPersonaName` / `GetFriendPersonaName` (configurable via `L4D2_PLAYER_NAME`, default `"Survivor"`), `GetPersonaState` (`Online`), `GetFriendCount` (`0`), `GetClanCount` (`0`), empty-string safe clan/rich-presence accessors |
| `SteamUtils005` | Boot | `GetAppID` (`550`), `GetConnectedUniverse` (`k_EUniversePublic`), `GetIPCountry` (`"US"`), `GetSteamUILanguage` (`"english"`), `GetSecondsSinceAppActive`, `GetServerRealTime`, `GetIPCCallCount`, `IsOverlayEnabled` (`false`), `SetOverlayNotificationPosition` |
| `SteamApps005` (`STEAMAPPS_INTERFACE_VERSION005`) | Boot | `BIsSubscribed` (`true`), `BIsSubscribedApp` (`true`), `BIsDlcInstalled` (`true`), `BIsLowViolence` (`false`), `BIsSubscribedFromFreeWeekend` (`false`), `GetCurrentGameLanguage` / `GetAvailableGameLanguages` (`"english"`), `GetAppOwner` |
| `SteamNetworking005` | Boot + Listen/Server + Co-op | Real UDP transport (`replacements/steam/steam_networking_l4d2.h`, ported from Portal 2 `90d8634` for MSVC 2010 `v100`): slots 0–7 P2P (`SendP2PPacket`, `IsP2PPacketAvailable`, `ReadP2PPacket`, `GetP2PSessionState`, `AcceptP2PSessionWithUser`, `CloseP2PSessionWithUser`, `CloseP2PChannelWithUser`); slots 8–21 legacy socket API over reserved channel 7 `SN1` frames (`type 1` CONNECT, `2` ACK, `3` DATA, `4` CLOSE), connect retry + timeout thread, `SocketStatusCallback_t` (cb=1201) on connect/disconnect, `CreateListenSocket`, `CreateP2PConnectionSocket`, `DestroySocket`, `DestroyListenSocket`, `SendDataOnSocket`, `IsDataAvailableOnSocket`, `RetrieveDataFromSocket`, `IsDataAvailable`, `RetrieveData`, `GetSocketInfo`, `GetListenSocketInfo`, `GetSocketConnectionType`, `GetMaxPacketSize=1200`. Same-host peer discovery via `steam_fake_network\peers\<steamid>` (`L4D2_STEAM_PEERS_DIR`); cross-host override via `L4D2_STEAM_PEERS` / `STEAM_FAKE_PEERS="id=ip:port,..."`. Verified with two-process harness `replacements/steam/test_networking.cpp`. |
| `SteamGameServer011` | Listen + `srcds.exe` | `InitGameServer` (`true`), `LogOn` / `LogOnAnonymous` (queues `SteamServersConnected_t` cb=101 + `GSPolicyResponse_t` cb=115), `LogOff`, `BLoggedOn`, `BSecure` (`false`), `GetSteamID`, `GetPublicIP` (`127.0.0.1`), `SendUserConnectAndAuthenticate` (parses offline ticket + queues `GSClientApprove_t` cb=206), `BeginAuthSession` (queues `ValidateAuthTicketResponse_t` cb=143), `CreateUnauthenticatedUserConnection`, `BUpdateUserData`, `UserHasLicenseForApp`, metadata setters (`SetProduct`, `SetGameDescription`, `SetDedicatedServer`, `SetModDir`, `SetMaxPlayerCount`, `SetBotPlayerCount`, `SetPasswordProtected`, `SetServerName`, `SetMapName`, `SetGameTags`, `SetGameData`, `SetRegion`, `SetKeyValue`, `ClearAllKeyValues`, `EnableHeartbeats`, `ForceHeartbeat`, `GetNextOutgoingPacket`, `WasRestartRequested`) |
| `SteamUserStats011` (`STEAMUSERSTATS_INTERFACE_VERSION011`) | Boot + Gameplay | `RequestCurrentStats` (queues `UserStatsReceived_t` cb=1101 with `k_EResultOK`), `StoreStats` (`true`), `GetStat` / `GetAchievement` (typed fail-closed defaults) |
| `SteamRemoteStorage010` (`STEAMREMOTESTORAGE_INTERFACE_VERSION010`) | Boot + Config | `GetQuota` (100 MiB), `GetFileSize`, `GetFileNameAndSize`, `EnumerateUserSubscribedFiles`, `FileWrite` (fail-closed `false`, engine falls back to local disk `cfg/config.cfg`) |
| `SteamScreenshots002` (`STEAMSCREENSHOTS_INTERFACE_VERSION002`) | Boot | `HookScreenshots` (no-op; engine writes JPEGs directly to `left4dead2/screenshots/`) |
| `SteamGameCoordinator001` | Boot | `IsMessageAvailable` (`false`), `SendMessage` (fail-closed) |
| `SteamMatchMaking009` | Context Init | `GetLobbyOwner` (local SteamID), empty-string safe `GetLobbyData` / `GetLobbyMemberData`; lobby network calls fail closed |
| `SteamMatchMakingServers002` | Context Init | Typed fail-closed stubs (incompatible retail `serverbrowser.dll` is skipped in `gameui`) |
| `SteamGameServerStats001` | Context Init | Typed fail-closed stubs |
| `SteamHTTP002` (`STEAMHTTP_INTERFACE_VERSION002`) | Context Init | Typed fail-closed stubs |
| `SteamUnifiedMessages001` (`STEAMUNIFIEDMESSAGES_INTERFACE_VERSION001`) | Context Init | Typed fail-closed stubs |

## Callback Dispatch Queue

`SteamAPI_RegisterCallback`, `SteamAPI_UnregisterCallback`, `SteamAPI_RunCallbacks`, and `SteamGameServer_RunCallbacks` maintain a thread-safe callback registry and separate client/gameserver event queues (distinguishing `CCallbackBase::k_ECallbackFlagsGameServer` bit `0x02`).

Observed callbacks registered at boot: `101`, `102`, `103`, `113`, `115`, `143`, `206`, `207`, `304`, `331`, `332`, `333`, `504`, `702`, `1101`, `1102`, `1201`, `1321`, `1322`, `1701`, `2001`, `2002`, `2302`.

## Remaining Intentional Fail-Closed Surfaces & Transport Caveats

- **`ISteamNetworking005` caveats:**
  - `EP2PSend` / `bReliable` semantics are flattened to plain UDP datagrams (datagram-only / unreliable; the Source engine networking layer handles reliability and retransmission).
  - Channel `7` is reserved for `SN1` legacy socket control/data framing; P2P channels `0..6` carry `SendP2PPacket`/`ReadP2PPacket` payloads.
  - Direct IP/Port `CreateConnectionSocket` is intentionally fail-closed (returns `0`); L4D2's `engine/net_steamsocketmgr.cpp` uses SteamID-addressed `CreateP2PConnectionSocket`.
- **Voice capture/compression (`ISteamUser016::StartVoiceRecording` / `GetVoice` / `DecompressVoice`):** Fail closed (`k_EVoiceResultNotRecording` / `0`).
- **Steam Cloud / Workshop UGC (`ISteamRemoteStorage010`):** `FileWrite` / `FileRead` / UGC download fail closed; engine falls back cleanly to local `left4dead2/cfg/` and local `addons/`.
- **Matchmaking lobbies, leaderboards, achievements persistence, HTTP, and UnifiedMessages:** Typed fail-closed stubs with valid ABI signatures.
