# Cross-Machine LAN Discovery & Lobby Design

Status: **Phase 1 implemented and validated on BOTH Linux (`libsteam_api.so`, isolated `ip netns` + `veth` + `AF_PACKET` — Section 44 of `docs/LINUX_TOGL_INVENTORY.md`) AND Windows (`steam_api.dll`, Win32 `lan_only` + bidirectional live Cross-OS: Windows Host <-> WSL2 Linux Client AND WSL2 Linux Host <-> Windows Client + `AF_PACKET` — Sections 19–20 of `docs/WINDOWS_RUNTIME_INVENTORY.md`).**
Scope: **LAN-only (`TTL=1`, local subnet) cross-machine discovery and joining without manual `connect`. Internet/WAN matchmaking, internet server browser, Steam invites, favorites/history, Cloud, Workshop, and global stats remain fail-closed.**

> **Implementation Notes (Linux & Windows):**
> - `L4D2_LAN_MM_MODE=lan_only` performs zero lobby file reads/writes. When `L4D2_LAN_MM_MODE` is unset and `L4D2_STEAM_LOBBIES_DIR` is explicitly set, `GetLanMMMode()` preserves legacy `file_only` semantics for backward compatibility with existing file-mode harnesses.
> - **Win32 multi-homed broadcast enumeration & non-blocking `connect()`:** On Windows, `SendLanQuery()` uses Winsock2 `WSAIoctl(..., SIO_GET_INTERFACE_LIST, ...)` to send `TTL=1` `L4D2_LAN_QUERY` to `255.255.255.255:27045` plus every UP non-loopback IPv4 interface's directed broadcast (e.g. Hyper-V `172.29.207.255:27045`), alongside `L4D2_LAN_BIND_IP` / `L4D2_LAN_BROADCAST_IP` overrides. Non-blocking client TCP `connect()` completes via `select(..., &wfds, &efds, &tv0)` + `SO_ERROR` before calling `send()`/`recv()`, avoiding Winsock2 `WSAENOTCONN` during in-progress handshakes.
> - **Observed listen-server `+ip` & Linux `/etc/hosts` `127.0.1.1` behavior:** Passing `+ip <lan_ip>` on either OS prevents a listen-server host's own local client from reaching `127.0.0.1:27015` (leave `+ip` unset so `NS_SERVER` binds `0.0.0.0:27015`). On real Debian/Ubuntu/WSL Linux hosts where `/etc/hosts` maps `$(hostname)` to `127.0.1.1`, `engine.so`'s `NET_GetLocalAddress()` advertises `127.0.1.1:27015` unless `/etc/hosts` maps `$(hostname)` to its reachable LAN IPv4 (proven live on WSL2 -> Windows with zero engine edits).

---

## 1. L4D2 2013 Source Discovery & Session Trace

Inspection of the 2013 L4D2 source tree (`matchmaking/`, `serverbrowser/`, `engine/`) shows two distinct discovery paths and confirms that **L4D2's main game UI does not contain a built-in LAN lobby broadcast layer** — it delegates all lobby discovery, metadata, membership, and pre-game RPCs to Steamworks `ISteamMatchmaking009`.

### 1.1 Main UI Lobby Flow (`Play Campaign` / `Quick Match` / `Play With Friends` / `START THE GAME`)
- **Discovery (`matchmaking/match_searcher.cpp:350-542`):**
  - `CMatchSearcher` applies string, numerical, near-value, and available-slot filters via `ISteamMatchmaking009::AddRequestLobbyList*Filter()`, then calls `RequestLobbyList()`.
  - Results arrive via `LobbyMatchList_t` (`Steam_OnLobbyMatchListReceived`), and `CMatchSearcher` inspects each candidate via `GetLobbyByIndex()` / `GetLobbyData()`.
- **Host Lobby Creation (`matchmaking/sys_session.cpp:1565-1816`):**
  - `CSysSessionHost` calls `ISteamMatchmaking009::CreateLobby(eType, numSlots)`, receives `LobbyCreated_t` + `LobbyEnter_t`, and publishes lobby metadata (`Game:campaign`, `Game:Mode`, `Options:server`, `System:access`, etc.) via `SetLobbyData()`.
- **Client Join & Binary Session RPCs (`matchmaking/sys_session.cpp:575-610, 2304-2854`):**
  - `CSysSessionClient` calls `ISteamMatchmaking009::JoinLobby(lobbyID)` and receives `LobbyEnter_t` + `LobbyChatUpdate_t`.
  - **Critical finding:** L4D2 uses `ISteamMatchmaking009::SendLobbyChatMsg()` as its **binary KeyValues RPC bus** (`sys_session.cpp:575-596` serializes `KeyValues::WriteAsBinary` plus optional `Binary/ptr` payload directly into `SendLobbyChatMsg`). Lobby readiness, character selection, settings updates, and the `START THE GAME` server handoff all travel over `SendLobbyChatMsg` -> `LobbyChatMsg_t` (standard listen-server lobbies do **not** require `ISteamNetworking` P2P).
- **Listen-Server Handoff & Reservation (`matchmaking/mm_session_online_host.cpp:426-442`, `engine/baseserver.cpp:864-876`):**
  - When Host clicks `START THE GAME` with `Options:server = listen`, `CMatchSessionOnlineHost` calls `INetSupport::GetServerInfo(&si)`, writes `Server/adrlocal = si.m_netAdr.ToString()` and `Server/adronline = si.m_netAdr.ToString()`, calls `UpdateServerReservation(uiReservationCookie)`, and broadcasts the binary `KeyValues` update via `SendLobbyChatMsg`.
  - Clients parse `Server/adrlocal` + `Server/reservationid` and send UDP `C2S_CONNECT` directly to the Host's game port (`27015`) with `nReservationCookie`, which `CBaseServer::ProcessConnectionlessPacket()` (`engine/baseserver.cpp:864-876`) validates against `m_nReservationCookie`.

### 1.2 Legacy Server Browser LAN Tab (`openserverbrowser`)
- `serverbrowser/basegamespage.cpp:1305-1320` dispatches each tab to `ISteamMatchmakingServers002`:
  - LAN tab -> `RequestLANServerList(550, this)` + `PingServer()` / `PlayerDetails()` (`dialoggameinfo.cpp:133, 481`).
  - Internet / Favorites / History / Friends / Spectator tabs -> `RequestInternetServerList`, `RequestFavoritesServerList`, etc.
- The main L4D2 campaign/lobby UI never calls `ISteamMatchmakingServers002`; supporting `RequestLANServerList` is therefore **optional (Phase 2)** and independent of Quick Match / Lobby UI.

---

## 2. Current Replacement Inventory & Same-Machine Boundaries

| Component | Current Implementation | Cross-Machine Ready? | Same-Machine Limitation |
|---|---|---|---|
| `ISteamMatchmaking009` (`replacements/steam/steam_matchmaking_l4d2.h`) | Flat files (`lobby_<id>.ini` + `lobby_<id>.chat`) in `L4D2_STEAM_LOBBIES_DIR`, polled in `SteamAPI_RunCallbacks()` | **No** | Shared local filesystem directory is inherently same-machine only |
| `ISteamMatchmakingServers002` (`replacements/steam/steam_api_l4d2.cpp:749-769`) | All methods return `0` / `NULL` (fail-closed) | **No** (LAN tab returns 0 servers) | Stubbed; optional Phase 2 for `openserverbrowser` LAN tab |
| `CBaseServer` UDP game server & `m_nReservationCookie` (`engine/baseserver.cpp`) | Full Source UDP listen server (`27015`), reservation cookie enforcement | **Yes** | Must bind/advertise non-loopback LAN IPv4 (avoid `127.0.0.1` in `si.m_netAdr`) |
| `GetAuthSessionTicket` / `BeginAuthSession` (`steam_api_l4d2.cpp:469-484`) | Offline ticket issuance + validation by SteamID | **Yes** (LAN trust) | No cryptographic Steam auth (expected for offline/LAN) |
| Lobby-to-server handoff (`mm_session_online_host.cpp:431`) | Publishes `si.m_netAdr.ToString()` + `reservationid` via `SendLobbyChatMsg` | **Yes** once `ISteamMatchmaking009` crosses LAN | Depends on `ISteamMatchmaking009` delivering `SendLobbyChatMsg` over LAN |

**Conclusion:** The **only** piece preventing real cross-machine `Play Campaign` -> `Quick Match` -> `START THE GAME` today is the `L4D2OfflineMM` filesystem transport inside `replacements/steam/steam_matchmaking_l4d2.h`.

---

## 3. Recommended Minimal LAN-Only Design

Implement a self-contained, daemon-free, **host-authoritative LAN backend** (`replacements/steam/steam_lan_matchmaking.h`, C++98, Winsock2 + POSIX sockets, zero external dependencies) selectable alongside or replacing the filesystem backend (`L4D2_LAN_MM_MODE=auto|lan_only|file_only`).

### 3.1 Phase 1 (Required): Cross-Machine `ISteamMatchmaking009` over LAN
1. **Discovery — UDP Subnet Broadcast (`UDP 27045`, configurable via `L4D2_LAN_MM_PORT`):**
   - `RequestLobbyList()` sends a bounded `L4D2_LAN_QUERY` datagram (`magic`, `proto_ver=1`, `app_id=550`, `nonce`) to `255.255.255.255:27045` (and per-interface directed broadcast addresses) with `SO_BROADCAST=1`, `SO_REUSEADDR=1`, and **`IP_TTL=1`** so discovery packets never leave the L2 subnet.
   - Any process currently hosting a `public` (and `joinable`) lobby listens on `UDP 27045` (`SO_REUSEADDR`/`SO_REUSEPORT` where supported) and replies **unicast** to the requester's `(src_ip, src_port)` with `L4D2_LAN_OFFER`: `{lobbyID, ownerID, hostTcpPort, lobbyType, maxMembers, memberCount, joinable, rev, KV metadata}` (capped to <= 1400 B to avoid IP fragmentation).
   - Client collects `L4D2_LAN_OFFER` replies for a short non-blocking window (`~300 ms`), deduplicates by `lobbyID`, applies existing `m_strFilters` / `m_numFilters` / `m_minSlotsFilter`, caches `(lobbyID -> hostIP:hostTcpPort)`, and dispatches `LobbyMatchList_t`.
2. **Lobby State, Membership & Binary `SendLobbyChatMsg` RPCs — Host-Authoritative TCP (`TCP 27046` or ephemeral):**
   - **Source of truth:** The lobby owner (`CreateLobby`) opens a non-blocking TCP listener (`hostTcpPort`) and is the **sole authority** for lobby state (eliminates split-brain and multi-writer races).
   - **Join handshake:** `JoinLobby(lobbyID)` connects non-blocking TCP to `(hostIP, hostTcpPort)` and sends `JOIN(steamID, playerName)`. Host checks `joinable`, `members.size() < maxMembers`, and duplicate SteamID; on success Host adds the member, sends `SNAPSHOT` (full metadata + members + memberData + gameServer binding) + `JOIN_OK` to the joiner (`LobbyEnter_t`), and broadcasts `MEMBER_JOINED` (`LobbyChatUpdate_t`) to existing members.
   - **Metadata & Game-Server Binding:** `SetLobbyData`, `DeleteLobbyData`, `SetLobbyMemberData`, `SetLobbyGameServer`, `SetLobbyJoinable` mutate state on Host (or forward to Host if called by member), increment `rev`, and push `DATA_UPDATE` (`LobbyDataUpdate_t`) / `GAME_CREATED` (`LobbyGameCreated_t`) to all connected members.
   - **Binary Chat / Session RPCs:** `SendLobbyChatMsg` sends framed `CHAT_MSG(uint32 len, bytes[<=4096])` to Host; Host assigns monotonic `chatID` and fans out to **all** members (including sender), preserving exact binary `KeyValues` payloads (`LobbyChatMsg_t`).
   - **Disconnect / Ownership / Cleanup:** Explicit `LEAVE` or TCP EOF / 10s keepalive timeout removes the member and notifies remaining peers (`LobbyChatUpdate_t`). If the Host exits, TCP closes and clients receive clean disconnect/leave notifications (no complex host migration required in Phase 1).
   - **Non-loopback Server Address:** When Host starts a listen server, verify `si.m_netAdr` carries the Host's reachable LAN IPv4 (never `127.0.0.1`) so `Server/adrlocal` in the `START THE GAME` broadcast connects remote LAN clients directly to `<hostLanIP>:27015` with the exact `reservationid`.

### 3.2 Phase 2 (Optional): `ISteamMatchmakingServers002::RequestLANServerList`
- Only needed if `openserverbrowser` -> LAN tab is desired in addition to the main L4D2 lobby UI.
- Send standard Source `A2S_INFO` (`\xFF\xFF\xFF\xFFTSource Engine Query\0`) UDP broadcasts to ports `27015..27020` (`TTL=1`), parse `S2A_INFO_SRC` (`0x49`) replies into `gameserveritem_t`, and invoke `ISteamMatchmakingServerListResponse::ServerResponded()` / `RefreshComplete()`.

### 3.3 Security, NAT & Trust Boundaries
- **Subnet-only enforcement:** Set `IP_TTL=1` on discovery broadcasts; reject non-private/non-link-local source IPs (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, plus `127.0.0.0/8` only in explicit local-loopback test mode).
- **NAT / Broadcast limitations:** L2 UDP broadcast does not cross routers/VLANs or WAN NATs — this is intentional for LAN-only scope. Multi-homed hosts should send discovery on each active IPv4 broadcast interface (or allow `L4D2_LAN_BIND_IP` override).
- **Strict framing & resource caps:** Validate magic header, protocol version, max payload `4096 B`, max `64` KV entries, max `16` members, per-peer rate limiting on `L4D2_LAN_QUERY`, and non-blocking I/O so a malformed/stalled peer cannot freeze the game thread.
- **Trust boundary:** Peers on the same LAN are assumed cooperative (no TLS/Steam cryptographic auth, no remote execution, no credentials transmitted).

---

## 4. Explicit Scope Split (Implementable Now vs Fail-Closed)

| Implementable Now (LAN-Only) | Must Remain Fail-Closed |
|---|---|
| `ISteamMatchmaking009` LAN UDP broadcast discovery (`RequestLobbyList`) | `RequestInternetServerList`, WAN/internet matchmaking |
| Host-authoritative TCP lobby join, membership, KV metadata, `SetLobbyGameServer` | `RequestFavoritesServerList`, `RequestHistoryServerList`, `RequestFriendsServerList`, `RequestSpectatorServerList` |
| Binary `SendLobbyChatMsg` fan-out (L4D2 session RPCs + `START THE GAME` handoff) | Steam friend invites, Steam Overlay invite dialogs, `ISteamNetworking` WAN P2P relay |
| Optional Phase 2: `ISteamMatchmakingServers002::RequestLANServerList` (`A2S_INFO` LAN) | Steam Cloud, Workshop downloads, VAC, global stats/leaderboards, achievements backend |

---

## 5. Practical Cross-Machine Validation Plan

To prove **genuine cross-machine behavior** rather than same-machine filesystem simulation:

1. **Linux Network-Namespace Proof (Primary Automated Proof):**
   - Create two isolated Linux network namespaces (`l4d2_host` on `10.200.1.1/24`, `l4d2_client` on `10.200.1.2/24`) linked via a `veth` pair, with `L4D2_LAN_MM_MODE=lan_only` (filesystem backend disabled, `0` files in `L4D2_STEAM_LOBBIES_DIR`).
   - Run Host (`Play Campaign -> Create Public Local Server Lobby`) in `l4d2_host` and Client (`Play Campaign -> Quick Match`) in `l4d2_client`, click `START THE GAME`, and verify `c1m1_hotel` load, continuous session, movement/chat replication, and zero-retail `/proc/<pid>/maps`.
   - **Packet-capture proof (`tcpdump` on `veth`):** Verify on-the-wire `10.200.1.2 -> 10.200.1.255:27045` `L4D2_LAN_QUERY`, `10.200.1.1 -> 10.200.1.2` `L4D2_LAN_OFFER`, TCP `10.200.1.2 -> 10.200.1.1:27046` lobby join + binary chat RPCs, and UDP `10.200.1.2 -> 10.200.1.1:27015` `C2S_CONNECT` with reservation cookie.
2. **Windows + Cross-OS Validation:**
   - **Windows-only single-box:** Run two instances with `L4D2_LAN_MM_MODE=lan_only` (filesystem disabled) and `SO_REUSEADDR` UDP broadcast + distinct TCP/game ports, verifying zero filesystem lobby files and real socket traffic.
   - **True Cross-OS / Cross-IP on this workstation:** Windows Host (`172.x.x.x` Hyper-V vSwitch IP) <-> WSL2 Linux Client (`172.29.192.82`) over the Hyper-V virtual switch (two distinct OSes, distinct IPv4s, zero shared filesystem) — proves real cross-machine Windows <-> Linux lobby discovery, join, and gameplay!
3. **Proof Criteria (Cross-Machine vs Same-Machine Simulation):**
   - `L4D2_LAN_MM_MODE=lan_only` with zero files created in `L4D2_STEAM_LOBBIES_DIR`.
   - Distinct non-loopback IPv4s in Host `status`, `Server/adrlocal`, and packet capture.
   - Zero manual `connect` commands anywhere.
   - Dual zero-retail audits (Toolhelp on Windows, `/proc/<pid>/maps` on Linux).

---

## 6. Risks & Estimated Complexity

- **Key Risks:**
  1. **Windows Firewall / multi-homed broadcast routing:** Windows Defender Firewall may prompt/drop inbound UDP `27045` / TCP `27046` on real LANs; multi-homed hosts (VPN/WSL/Hyper-V adapters) can send `255.255.255.255` out the wrong NIC unless per-interface directed broadcasts or `L4D2_LAN_BIND_IP` are supported.
  2. **Same-machine multi-instance UDP port sharing:** On Windows, two processes binding `UDP 27045` with `SO_REUSEADDR` only deliver unicast replies to one socket; Clients must therefore send `L4D2_LAN_QUERY` from an **ephemeral** UDP port while only Hosts listen on `UDP 27045` (cleanly avoiding contention!).
  3. **`si.m_netAdr` loopback edge case:** If Host's engine reports `127.0.0.1` in `INetSupport::GetServerInfo`, remote LAN clients would fail to connect; verify/override with Host's bound LAN IPv4 when needed.
  4. **Main-thread blocking:** All socket I/O in `SteamAPI_RunCallbacks()` must be strictly non-blocking (`FIONBIO` / `O_NONBLOCK`, `select()` with `0` timeout) so frame pacing never stalls.
- **Estimated Complexity:**
  - **Phase 1 (`steam_lan_matchmaking.h` + `steam_api_l4d2.cpp` wiring + Linux netns/pcap + Windows/cross-OS validation):** ~600–850 LOC C++98 (Winsock2 + POSIX), **medium complexity (~1–2 focused sessions)**, zero changes required to `engine`, `server`, `client`, or `matchmaking` DLLs/SOs (only `steam_api.dll` / `libsteam_api.so` rebuild).
  - **Phase 2 (Optional `RequestLANServerList` `A2S_INFO`):** ~200–300 LOC C++98, **low complexity (<0.5 session)**.
