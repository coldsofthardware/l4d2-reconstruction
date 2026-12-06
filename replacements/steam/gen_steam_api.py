#!/usr/bin/env python3
"""Generate L4D2 offline steam_api_l4d2.cpp directly from public/steam/isteam*.h."""

import os
import re
import sys

HEADERS = [
    ("isteamclient.h", "ISteamClient", "CSteamClientOffline"),
    ("isteamuser.h", "ISteamUser", "CSteamUserOffline"),
    ("isteamfriends.h", "ISteamFriends", "CSteamFriendsOffline"),
    ("isteamutils.h", "ISteamUtils", "CSteamUtilsOffline"),
    ("isteamapps.h", "ISteamApps", "CSteamAppsOffline"),
    ("isteammatchmaking.h", "ISteamMatchmaking", "CSteamMatchmakingOffline"),
    ("isteammatchmaking.h", "ISteamMatchmakingServers", "CSteamMatchmakingServersOffline"),
    ("isteamuserstats.h", "ISteamUserStats", "CSteamUserStatsOffline"),
    ("isteamnetworking.h", "ISteamNetworking", "CSteamNetworkingOffline"),
    ("isteamremotestorage.h", "ISteamRemoteStorage", "CSteamRemoteStorageOffline"),
    ("isteamgamecoordinator.h", "ISteamGameCoordinator", "CSteamGameCoordinatorOffline"),
    ("isteamhttp.h", "ISteamHTTP", "CSteamHTTPOffline"),
    ("isteamscreenshots.h", "ISteamScreenshots", "CSteamScreenshotsOffline"),
    ("isteamgameserver.h", "ISteamGameServer", "CSteamGameServerOffline"),
    ("isteamgameserverstats.h", "ISteamGameServerStats", "CSteamGameServerStatsOffline"),
    ("isteamunifiedmessages.h", "ISteamUnifiedMessages", "CSteamUnifiedMessagesOffline"),
    ("isteamcontentserver.h", "ISteamContentServer", "CSteamContentServerOffline"),
]

OVERRIDES = {
    ("CSteamClientOffline", "CreateSteamPipe"): "return 1;",
    ("CSteamClientOffline", "BReleaseSteamPipe"): "return true;",
    ("CSteamClientOffline", "ConnectToGlobalUser"): "return 1;",
    ("CSteamClientOffline", "CreateLocalUser"): "if ( phSteamPipe ) *phSteamPipe = 1; return 1;",
    ("CSteamClientOffline", "GetISteamUser"): "return &g_SteamUser;",
    ("CSteamClientOffline", "GetISteamGameServer"): "return &g_SteamGameServer;",
    ("CSteamClientOffline", "GetISteamFriends"): "return &g_SteamFriends;",
    ("CSteamClientOffline", "GetISteamUtils"): "return &g_SteamUtils;",
    ("CSteamClientOffline", "GetISteamMatchmaking"): "return &g_SteamMatchmaking;",
    ("CSteamClientOffline", "GetISteamMatchmakingServers"): "return &g_SteamMatchmakingServers;",
    ("CSteamClientOffline", "GetISteamUserStats"): "return &g_SteamUserStats;",
    ("CSteamClientOffline", "GetISteamGameServerStats"): "return &g_SteamGameServerStats;",
    ("CSteamClientOffline", "GetISteamApps"): "return &g_SteamApps;",
    ("CSteamClientOffline", "GetISteamNetworking"): "return &g_SteamNetworking;",
    ("CSteamClientOffline", "GetISteamRemoteStorage"): "return &g_SteamRemoteStorage;",
    ("CSteamClientOffline", "GetISteamScreenshots"): "return &g_SteamScreenshots;",
    ("CSteamClientOffline", "GetISteamHTTP"): "return &g_SteamHTTP;",
    ("CSteamClientOffline", "GetISteamUnifiedMessages"): "return &g_SteamUnifiedMessages;",
    ("CSteamClientOffline", "GetISteamContentServer"): "return &g_SteamContentServer;",
    ("CSteamClientOffline", "GetISteamGenericInterface"): "return LookupGenericInterface( pchVersion );",
    ("CSteamClientOffline", "GetIPCCallCount"): "return ++g_IPCCallCount;",
    ("CSteamUserOffline", "GetHSteamUser"): "return 1;",
    ("CSteamUserOffline", "BLoggedOn"): "return true;",
    ("CSteamUserOffline", "GetSteamID"): "return GetLocalSteamID();",
    ("CSteamUserOffline", "InitiateGameConnection"): "return FillOfflineAuthTicket( pAuthBlob, cbMaxAuthBlob );",
    ("CSteamUserOffline", "TerminateGameConnection"): "return;",
    ("CSteamUserOffline", "GetAuthSessionTicket"): "return IssueOfflineAuthTicket( pTicket, cbMaxTicket, pcbTicket, false );",
    ("CSteamUserOffline", "BeginAuthSession"): "return HandleBeginAuthSession( pAuthTicket, cbAuthTicket, steamID, false );",
    ("CSteamUserOffline", "EndAuthSession"): "return;",
    ("CSteamUserOffline", "CancelAuthTicket"): "return;",
    ("CSteamUserOffline", "UserHasLicenseForApp"): "return k_EUserHasLicenseResultHasLicense;",
    ("CSteamUserOffline", "BIsBehindNAT"): "return false;",
    ("CSteamUserOffline", "GetUserDataFolder"): 'if ( pchBuffer && cubBuffer > 0 ) { strncpy( pchBuffer, ".", cubBuffer ); pchBuffer[cubBuffer - 1] = 0; return true; } return false;',
    ("CSteamFriendsOffline", "GetPersonaName"): "return GetLocalPersonaName();",
    ("CSteamFriendsOffline", "GetPersonaState"): "return k_EPersonaStateOnline;",
    ("CSteamFriendsOffline", "GetFriendPersonaName"): "return GetLocalPersonaName();",
    ("CSteamFriendsOffline", "GetFriendPersonaState"): "return k_EPersonaStateOffline;",
    ("CSteamFriendsOffline", "GetPlayerNickname"): "return NULL;",
    ("CSteamFriendsOffline", "GetClanName"): 'return "";',
    ("CSteamFriendsOffline", "GetClanTag"): 'return "";',
    ("CSteamFriendsOffline", "GetFriendRichPresence"): 'return "";',
    ("CSteamFriendsOffline", "GetFriendRichPresenceKeyByIndex"): 'return "";',
    ("CSteamUtilsOffline", "GetSecondsSinceAppActive"): "return ( GetTickCount() - g_StartTick ) / 1000;",
    ("CSteamUtilsOffline", "GetServerRealTime"): "return (uint32)time( NULL );",
    ("CSteamUtilsOffline", "GetAppID"): "return k_L4D2AppID;",
    ("CSteamUtilsOffline", "GetConnectedUniverse"): "return k_EUniversePublic;",
    ("CSteamUtilsOffline", "GetCurrentBatteryPower"): "return 255;",
    ("CSteamUtilsOffline", "GetIPCountry"): 'return "US";',
    ("CSteamUtilsOffline", "GetIPCCallCount"): "return ++g_IPCCallCount;",
    ("CSteamUtilsOffline", "IsOverlayEnabled"): "return false;",
    ("CSteamUtilsOffline", "GetSteamUILanguage"): 'return "english";',
    ("CSteamAppsOffline", "BIsSubscribed"): "return true;",
    ("CSteamAppsOffline", "BIsSubscribedApp"): "return true;",
    ("CSteamAppsOffline", "BIsDlcInstalled"): "return true;",
    ("CSteamAppsOffline", "GetCurrentGameLanguage"): 'return "english";',
    ("CSteamAppsOffline", "GetAvailableGameLanguages"): 'return "english";',
    ("CSteamAppsOffline", "GetAppOwner"): "return GetLocalSteamID();",
    ("CSteamAppsOffline", "GetLaunchQueryParam"): 'return "";',
    ("CSteamUserStatsOffline", "RequestCurrentStats"): "QueueUserStatsReceived(); return true;",
    ("CSteamUserStatsOffline", "StoreStats"): "return true;",
    ("CSteamUserStatsOffline", "GetAchievementName"): 'return "";',
    ("CSteamUserStatsOffline", "GetAchievementDisplayAttribute"): 'return "";',
    ("CSteamUserStatsOffline", "GetLeaderboardName"): 'return "";',
    ("CSteamMatchmakingOffline", "GetLobbyData"): 'return "";',
    ("CSteamMatchmakingOffline", "GetLobbyMemberData"): 'return "";',
    ("CSteamMatchmakingOffline", "GetLobbyOwner"): "return GetLocalSteamID();",
    ("CSteamNetworkingOffline", "AcceptP2PSessionWithUser"): "return true;",
    ("CSteamNetworkingOffline", "CloseP2PSessionWithUser"): "return true;",
    ("CSteamNetworkingOffline", "CloseP2PChannelWithUser"): "return true;",
    ("CSteamNetworkingOffline", "CreateListenSocket"): "return NetCreateListenSocket( nVirtualP2PPort, nIP, nPort, bAllowUseOfPacketRelay );",
    ("CSteamNetworkingOffline", "CreateP2PConnectionSocket"): "return NetCreateP2PConnectionSocket( steamIDTarget, nVirtualPort, nTimeoutSec, bAllowUseOfPacketRelay );",
    ("CSteamNetworkingOffline", "CreateConnectionSocket"): "return NetCreateConnectionSocket( nIP, nPort, nTimeoutSec );",
    ("CSteamNetworkingOffline", "DestroySocket"): "return NetDestroySocket( hSocket );",
    ("CSteamNetworkingOffline", "DestroyListenSocket"): "return NetDestroyListenSocket( hSocket );",
    ("CSteamNetworkingOffline", "IsDataAvailableOnSocket"): "if ( pcubMsgSize ) *pcubMsgSize = 0; return false;",
    ("CSteamNetworkingOffline", "RetrieveDataFromSocket"): "if ( pcubMsgSize ) *pcubMsgSize = 0; return false;",
    ("CSteamNetworkingOffline", "IsDataAvailable"): "if ( pcubMsgSize ) *pcubMsgSize = 0; if ( phSocket ) *phSocket = 0; return false;",
    ("CSteamNetworkingOffline", "RetrieveData"): "if ( pcubMsgSize ) *pcubMsgSize = 0; if ( phSocket ) *phSocket = 0; return false;",
    ("CSteamNetworkingOffline", "GetSocketInfo"): "return NetGetSocketInfo( hSocket, pSteamIDRemote, peSocketStatus, punIPRemote, punPortRemote );",
    ("CSteamNetworkingOffline", "GetListenSocketInfo"): "return NetGetListenSocketInfo( hListenSocket, pnIP, pnPort );",
    ("CSteamNetworkingOffline", "GetSocketConnectionType"): "return NetGetSocketConnectionType( hSocket );",
    ("CSteamNetworkingOffline", "GetMaxPacketSize"): "return 1200;",
    ("CSteamRemoteStorageOffline", "GetFileNameAndSize"): 'if ( pnFileSizeInBytes ) *pnFileSizeInBytes = 0; return "";',
    ("CSteamRemoteStorageOffline", "GetQuota"): "if ( pnTotalBytes ) *pnTotalBytes = 100 * 1024 * 1024; if ( puAvailableBytes ) *puAvailableBytes = 100 * 1024 * 1024; return true;",
    ("CSteamGameServerOffline", "InitGameServer"): "return true;",
    ("CSteamGameServerOffline", "LogOn"): "HandleGameServerLogOn(); return;",
    ("CSteamGameServerOffline", "LogOnAnonymous"): "HandleGameServerLogOn(); return;",
    ("CSteamGameServerOffline", "LogOff"): "g_GameServerLoggedOn = false; return;",
    ("CSteamGameServerOffline", "BLoggedOn"): "return g_GameServerLoggedOn;",
    ("CSteamGameServerOffline", "BSecure"): "return false;",
    ("CSteamGameServerOffline", "GetSteamID"): "return CSteamID( (uint64)0x0140000100000001ULL );",
    ("CSteamGameServerOffline", "GetPublicIP"): "return 0x7F000001u;",
    ("CSteamGameServerOffline", "SendUserConnectAndAuthenticate"): "return HandleGSUserConnectAndAuth( unIPClient, pvAuthBlob, cubAuthBlobSize, pSteamIDUser );",
    ("CSteamGameServerOffline", "CreateUnauthenticatedUserConnection"): "return CSteamID( (uint64)(0x0110000100010000ULL + (++g_BotSeq)) );",
    ("CSteamGameServerOffline", "BUpdateUserData"): "return true;",
    ("CSteamGameServerOffline", "GetAuthSessionTicket"): "return IssueOfflineAuthTicket( pTicket, cbMaxTicket, pcbTicket, true );",
    ("CSteamGameServerOffline", "BeginAuthSession"): "return HandleBeginAuthSession( pAuthTicket, cbAuthTicket, steamID, true );",
    ("CSteamGameServerOffline", "UserHasLicenseForApp"): "return k_EUserHasLicenseResultHasLicense;",
    ("CSteamGameServerOffline", "GetGameplayStats"): "return;",
}

EXPORTS = [
    "GetHSteamPipe", "GetHSteamUser", "SteamAPI_GetHSteamPipe", "SteamAPI_GetHSteamUser",
    "SteamAPI_GetSteamInstallPath", "SteamAPI_Init", "SteamAPI_InitSafe", "SteamAPI_IsSteamRunning",
    "SteamAPI_RegisterCallResult", "SteamAPI_RegisterCallback", "SteamAPI_RestartAppIfNecessary",
    "SteamAPI_RunCallbacks", "SteamAPI_SetBreakpadAppID", "SteamAPI_SetMiniDumpComment",
    "SteamAPI_SetTryCatchCallbacks", "SteamAPI_Shutdown", "SteamAPI_UnregisterCallResult",
    "SteamAPI_UnregisterCallback", "SteamAPI_UseBreakpadCrashHandler", "SteamAPI_WriteMiniDump",
    "SteamApps", "SteamClient", "SteamContentServer", "SteamContentServerUtils",
    "SteamContentServer_Init", "SteamContentServer_RunCallbacks", "SteamContentServer_Shutdown",
    "SteamFriends", "SteamGameServer", "SteamGameServerApps", "SteamGameServerHTTP",
    "SteamGameServerNetworking", "SteamGameServerStats", "SteamGameServerUtils",
    "SteamGameServer_BSecure", "SteamGameServer_GetHSteamPipe", "SteamGameServer_GetHSteamUser",
    "SteamGameServer_GetIPCCallCount", "SteamGameServer_GetSteamID", "SteamGameServer_Init",
    "SteamGameServer_InitSafe", "SteamGameServer_RunCallbacks", "SteamGameServer_Shutdown",
    "SteamInternal_ContextInit", "SteamInternal_CreateInterface", "SteamInternal_FindOrCreateUserInterface",
    "SteamHTTP", "SteamMatchmaking", "SteamMatchmakingServers", "SteamNetworking",
    "SteamRemoteStorage", "SteamScreenshots", "SteamUnifiedMessages", "SteamUser",
    "SteamUserStats", "SteamUtils", "Steam_GetHSteamUserCurrent", "Steam_RegisterInterfaceFuncs",
    "Steam_RunCallbacks", "g_pSteamClientGameServer DATA",
]


def default_return(ret_type):
    r = ret_type.strip()
    if r == "void":
        return ""
    if "*" in r:
        return "return NULL;"
    if r == "bool":
        return "return false;"
    if r == "CSteamID":
        return "return CSteamID();"
    if r == "CGameID":
        return "return CGameID();"
    if r == "const char *":
        return 'return "";'
    if r.startswith("E") and " " not in r:
        return f"return ({r})0;"
    return "return 0;"


def strip_comments(s):
    s = re.sub(r"//[^\n]*", "", s)
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return s


def strip_defaults(params):
    out = []
    depth = 0
    skip = False
    for ch in params:
        if ch == "(":
            depth += 1
            if not skip:
                out.append(ch)
        elif ch == ")":
            depth -= 1
            if not skip:
                out.append(ch)
        elif ch == "=" and depth == 0:
            skip = True
        elif ch == "," and depth == 0:
            skip = False
            out.append(ch)
        else:
            if not skip:
                out.append(ch)
    return "".join(out).strip()


def main():
    src_root = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\Administrator\repos\left-4-dead-2"
    inc = os.path.join(src_root, "public", "steam")
    out_dir = os.path.dirname(os.path.abspath(__file__))

    classes_code = []
    for hdr, iface, impl in HEADERS:
        raw = open(os.path.join(inc, hdr), encoding="latin-1").read()
        txt = re.sub(r"#ifdef\s+_PS3.*?#endif", "", raw, flags=re.S)
        txt = re.sub(r"#if\s+0\b.*?#endif", "", txt, flags=re.S)
        m = re.search(rf"class\s+{iface}\b[^{{]*\{{", txt)
        depth = 1
        i = m.end()
        while i < len(txt) and depth > 0:
            if txt[i] == "{":
                depth += 1
            elif txt[i] == "}":
                depth -= 1
            i += 1
        body = strip_comments(txt[m.end() : i - 1])
        body = re.sub(
            r"(?:METHOD_DESC|CALL_RESULT|CALL_BACK|OUT_STRUCT|OUT_STRING_COUNT|OUT_ARRAY_COUNT|OUT_ARRAY_CALL|ARRAY_COUNT_D|ARRAY_COUNT|OUT_BUFFER_COUNT|BUFFER_COUNT|OUT_STRING|DESC)\s*\([^)]*\)",
            "",
            body,
        )
        body = "\n".join(l for l in body.splitlines() if not l.lstrip().startswith("#"))

        lines = [f"class {impl} : public {iface}", "{", "public:"]
        for mth in re.finditer(r"virtual\s+([^;]+?)\s*=\s*0\s*;", body, flags=re.S):
            decl = " ".join(mth.group(1).split())
            pm = re.match(r"^(.*?)([A-Za-z_~][A-Za-z0-9_]*)\s*\((.*)\)\s*(const)?$", decl)
            if not pm:
                raise RuntimeError(f"Could not parse method in {iface}: {decl}")
            ret, name, params, is_const = (
                pm.group(1).strip(),
                pm.group(2),
                strip_defaults(pm.group(3)),
                pm.group(4) or "",
            )
            const_sfx = " const" if is_const else ""
            override = OVERRIDES.get((impl, name))
            ret_stmt = override if override is not None else default_return(ret)
            trace_call = f'SteamTraceMethod( "{iface}", "{name}" ); '
            if name in ("GetISteamUser", "GetISteamGameServer", "GetISteamFriends", "GetISteamUtils",
                        "GetISteamMatchmaking", "GetISteamMatchmakingServers", "GetISteamUserStats",
                        "GetISteamGameServerStats", "GetISteamApps", "GetISteamNetworking",
                        "GetISteamRemoteStorage", "GetISteamScreenshots", "GetISteamHTTP",
                        "GetISteamUnifiedMessages", "GetISteamContentServer", "GetISteamGenericInterface"):
                trace_call = f'SteamTraceInterface( "{iface}::{name}", pchVersion ); '
            lines.append(f"\tvirtual {ret} {name}( {params} ){const_sfx} {{ {trace_call}{ret_stmt} }}")
        lines.append("};")
        classes_code.append("\n".join(lines))

    fwd = "\n".join(f"class {impl};" for _, _, impl in HEADERS)
    ext = "\n".join(f"extern {impl} g_{iface[1:]};" for _, iface, impl in HEADERS)
    defs = "\n".join(f"{impl} g_{iface[1:]};" for _, iface, impl in HEADERS)

    cpp = f"""// Offline Steamworks replacement DLL for Left 4 Dead 2 (Windows, MSVC 2010).
// Directly implements L4D2's exact 2013 public/steam/isteam*.h interfaces so
// vtable layouts are 100% compiler-verified with zero manual slot offsets.

#define _CRT_SECURE_NO_WARNINGS
#define STEAM_API_EXPORTS
#define VERSION_SAFE_STEAM_API_INTERFACES

#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "steam/steam_api.h"
#include "steam/steam_gameserver.h"
#include "steam/isteamgamecoordinator.h"
#include "steam/isteamunifiedmessages.h"
#include "steam/isteamcontentserver.h"

static const AppId_t k_L4D2AppID = 550;
static uint32 g_IPCCallCount = 0;
static DWORD g_StartTick = GetTickCount();
static bool g_GameServerLoggedOn = true;
static uint32 g_AuthTicketSeq = 0;
static uint32 g_BotSeq = 0;

// Lightweight env-gated runtime Steam surface tracer (set L4D2_STEAM_TRACE=<path>).
struct SteamTraceEntry
{{
	char key[160];
	unsigned long count;
}};

static CRITICAL_SECTION g_TraceLock;
static LONG g_TraceInit = 0;
static FILE *g_TraceFile = NULL;
static SteamTraceEntry g_TraceEntries[2048];
static int g_TraceCount = 0;

static void SteamTraceEnsureInit()
{{
	if ( g_TraceInit == 2 )
		return;
	if ( InterlockedCompareExchange( &g_TraceInit, 1, 0 ) == 0 )
	{{
		InitializeCriticalSection( &g_TraceLock );
		const char *path = getenv( "L4D2_STEAM_TRACE" );
		if ( path && path[0] )
			g_TraceFile = fopen( path, "a" );
		InterlockedExchange( &g_TraceInit, 2 );
	}}
	else
	{{
		while ( g_TraceInit != 2 )
			Sleep( 0 );
	}}
}}

static void SteamTraceKey( const char *kind, const char *name, const char *detail )
{{
	SteamTraceEnsureInit();
	if ( !g_TraceFile )
		return;
	char buf[160];
	if ( detail && detail[0] )
		_snprintf( buf, sizeof( buf ) - 1, "%s|%s|%s", kind, name, detail );
	else
		_snprintf( buf, sizeof( buf ) - 1, "%s|%s", kind, name );
	buf[sizeof( buf ) - 1] = 0;

	EnterCriticalSection( &g_TraceLock );
	for ( int i = 0; i < g_TraceCount; ++i )
	{{
		if ( strcmp( g_TraceEntries[i].key, buf ) == 0 )
		{{
			g_TraceEntries[i].count++;
			LeaveCriticalSection( &g_TraceLock );
			return;
		}}
	}}
	if ( g_TraceCount < 2048 )
	{{
		strcpy( g_TraceEntries[g_TraceCount].key, buf );
		g_TraceEntries[g_TraceCount].count = 1;
		g_TraceCount++;
		fprintf( g_TraceFile, "FIRST %s\\n", buf );
		fflush( g_TraceFile );
	}}
	LeaveCriticalSection( &g_TraceLock );
}}

static void SteamTraceMethod( const char *iface, const char *method )
{{
	char full[128];
	_snprintf( full, sizeof( full ) - 1, "%s::%s", iface, method );
	full[sizeof( full ) - 1] = 0;
	SteamTraceKey( "METHOD", full, NULL );
}}

static void SteamTraceInterface( const char *caller, const char *ver )
{{
	SteamTraceKey( "IFACE", caller, ver ? ver : "<null>" );
}}

static void SteamTraceExport( const char *name, const char *detail )
{{
	SteamTraceKey( "EXPORT", name, detail );
}}

static void SteamTraceFlushSummary()
{{
	if ( g_TraceInit != 2 || !g_TraceFile )
		return;
	EnterCriticalSection( &g_TraceLock );
	fprintf( g_TraceFile, "--- SUMMARY (%d unique calls) ---\\n", g_TraceCount );
	for ( int i = 0; i < g_TraceCount; ++i )
		fprintf( g_TraceFile, "COUNT %lu %s\\n", g_TraceEntries[i].count, g_TraceEntries[i].key );
	fflush( g_TraceFile );
	LeaveCriticalSection( &g_TraceLock );
}}

BOOL WINAPI DllMain( HINSTANCE, DWORD reason, LPVOID )
{{
	if ( reason == DLL_PROCESS_DETACH )
		SteamTraceFlushSummary();
	return TRUE;
}}

static CSteamID GetLocalSteamID()
{{
\tconst char *env = getenv( "L4D2_STEAM_ID" );
\tif ( env && env[0] )
\t{{
\t\tunsigned __int64 v = _strtoui64( env, NULL, 10 );
\t\tif ( v != 0 )
\t\t\treturn CSteamID( (uint64)v );
\t}}
\treturn CSteamID( (uint64)0x0110000100000001ULL );
}}

static const char *GetLocalPersonaName()
{{
\tconst char *env = getenv( "L4D2_PLAYER_NAME" );
\treturn ( env && env[0] ) ? env : "Survivor";
}}

// --- Offline callback dispatch queue (Client + GameServer) ---
struct RegisteredCallback
{{
	CCallbackBase *cb;
	int iCallback;
}};

struct QueuedCallback
{{
	int iCallback;
	bool bGameServer;
	unsigned char data[256];
	int size;
}};

static RegisteredCallback g_RegCallbacks[512];
static int g_RegCallbackCount = 0;
static QueuedCallback g_QueuedCallbacks[256];
static int g_QueuedCallbackCount = 0;
static CRITICAL_SECTION g_CbLock;
static LONG g_CbInit = 0;

static void CbEnsureInit()
{{
	if ( g_CbInit == 2 )
		return;
	if ( InterlockedCompareExchange( &g_CbInit, 1, 0 ) == 0 )
	{{
		InitializeCriticalSection( &g_CbLock );
		InterlockedExchange( &g_CbInit, 2 );
	}}
	else
	{{
		while ( g_CbInit != 2 )
			Sleep( 0 );
	}}
}}

static void RegisterCallbackImpl( CCallbackBase *pCallback, int iCallback )
{{
	if ( !pCallback ) return;
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	for ( int i = 0; i < g_RegCallbackCount; ++i )
	{{
		if ( g_RegCallbacks[i].cb == pCallback )
		{{
			g_RegCallbacks[i].iCallback = iCallback;
			LeaveCriticalSection( &g_CbLock );
			return;
		}}
	}}
	if ( g_RegCallbackCount < 512 )
	{{
		g_RegCallbacks[g_RegCallbackCount].cb = pCallback;
		g_RegCallbacks[g_RegCallbackCount].iCallback = iCallback;
		g_RegCallbackCount++;
	}}
	LeaveCriticalSection( &g_CbLock );
}}

static void UnregisterCallbackImpl( CCallbackBase *pCallback )
{{
	if ( !pCallback ) return;
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	for ( int i = 0; i < g_RegCallbackCount; ++i )
	{{
		if ( g_RegCallbacks[i].cb == pCallback )
		{{
			g_RegCallbacks[i] = g_RegCallbacks[g_RegCallbackCount - 1];
			g_RegCallbackCount--;
			break;
		}}
	}}
	LeaveCriticalSection( &g_CbLock );
}}

static void QueueCallbackImpl( int iCallback, bool bGameServer, const void *pData, int cbData )
{{
	if ( cbData < 0 || cbData > 256 ) return;
	CbEnsureInit();
	EnterCriticalSection( &g_CbLock );
	if ( g_QueuedCallbackCount < 256 )
	{{
		QueuedCallback &q = g_QueuedCallbacks[g_QueuedCallbackCount++];
		q.iCallback = iCallback;
		q.bGameServer = bGameServer;
		q.size = cbData;
		if ( cbData > 0 && pData )
			memcpy( q.data, pData, cbData );
	}}
	LeaveCriticalSection( &g_CbLock );
}}

static void DispatchCallbacksImpl( bool bGameServer )
{{
	CbEnsureInit();
	QueuedCallback localQueue[64];
	int localCount = 0;

	EnterCriticalSection( &g_CbLock );
	int writeIdx = 0;
	for ( int i = 0; i < g_QueuedCallbackCount; ++i )
	{{
		if ( g_QueuedCallbacks[i].bGameServer == bGameServer && localCount < 64 )
		{{
			localQueue[localCount++] = g_QueuedCallbacks[i];
		}}
		else
		{{
			g_QueuedCallbacks[writeIdx++] = g_QueuedCallbacks[i];
		}}
	}}
	g_QueuedCallbackCount = writeIdx;
	LeaveCriticalSection( &g_CbLock );

	for ( int q = 0; q < localCount; ++q )
	{{
		CCallbackBase *targets[64];
		int targetCount = 0;
		EnterCriticalSection( &g_CbLock );
		for ( int i = 0; i < g_RegCallbackCount; ++i )
		{{
			if ( g_RegCallbacks[i].iCallback == localQueue[q].iCallback && targetCount < 64 )
			{{
				bool cbIsGS = ( ( *(const uint8 *)((const char *)g_RegCallbacks[i].cb + sizeof(void *)) & 0x02 ) != 0 );
				if ( cbIsGS == bGameServer )
					targets[targetCount++] = g_RegCallbacks[i].cb;
			}}
		}}
		LeaveCriticalSection( &g_CbLock );

		for ( int t = 0; t < targetCount; ++t )
		{{
			targets[t]->Run( localQueue[q].data );
		}}
	}}
}}

// --- Offline Auth Ticket & GameServer Auth Handshake ---
struct OfflineAuthTicket
{{
	char magic[8];
	uint64 steamID;
	uint32 appID;
	uint32 handle;
	uint32 pad[2];
}};

static int FillOfflineAuthTicket( void *pBuf, int cbMax )
{{
	if ( !pBuf || cbMax < (int)sizeof( OfflineAuthTicket ) )
		return 0;
	OfflineAuthTicket t;
	memset( &t, 0, sizeof( t ) );
	memcpy( t.magic, "L4D2OFFL", 8 );
	t.steamID = GetLocalSteamID().ConvertToUint64();
	t.appID = k_L4D2AppID;
	t.handle = ++g_AuthTicketSeq;
	memcpy( pBuf, &t, sizeof( t ) );
	return (int)sizeof( t );
}}

static HAuthTicket IssueOfflineAuthTicket( void *pTicket, int cbMaxTicket, uint32 *pcbTicket, bool bGameServer )
{{
	int written = FillOfflineAuthTicket( pTicket, cbMaxTicket );
	if ( written <= 0 )
	{{
		if ( pcbTicket ) *pcbTicket = 0;
		return k_HAuthTicketInvalid;
	}}
	if ( pcbTicket ) *pcbTicket = (uint32)written;
	HAuthTicket h = (HAuthTicket)g_AuthTicketSeq;
	GetAuthSessionTicketResponse_t resp;
	resp.m_hAuthTicket = h;
	resp.m_eResult = k_EResultOK;
	QueueCallbackImpl( GetAuthSessionTicketResponse_t::k_iCallback, bGameServer, &resp, sizeof( resp ) );
	return h;
}}

static EBeginAuthSessionResult HandleBeginAuthSession( const void *pAuthTicket, int cbAuthTicket, CSteamID steamID, bool bGameServer )
{{
	if ( !pAuthTicket || cbAuthTicket <= 0 )
		return k_EBeginAuthSessionResultInvalidTicket;
	ValidateAuthTicketResponse_t resp;
	resp.m_SteamID = steamID.IsValid() ? steamID : GetLocalSteamID();
	resp.m_eAuthSessionResponse = k_EAuthSessionResponseOK;
	QueueCallbackImpl( ValidateAuthTicketResponse_t::k_iCallback, bGameServer, &resp, sizeof( resp ) );
	return k_EBeginAuthSessionResultOK;
}}

static bool HandleGSUserConnectAndAuth( uint32, const void *pvAuthBlob, uint32 cubAuthBlobSize, CSteamID *pSteamIDUser )
{{
	CSteamID uid = GetLocalSteamID();
	if ( pvAuthBlob && cubAuthBlobSize >= sizeof( OfflineAuthTicket ) )
	{{
		const OfflineAuthTicket *t = (const OfflineAuthTicket *)pvAuthBlob;
		if ( memcmp( t->magic, "L4D2OFFL", 8 ) == 0 && t->steamID != 0 )
			uid = CSteamID( t->steamID );
	}}
	if ( pSteamIDUser ) *pSteamIDUser = uid;
	GSClientApprove_t approve;
	approve.m_SteamID = uid;
	QueueCallbackImpl( GSClientApprove_t::k_iCallback, true, &approve, sizeof( approve ) );
	return true;
}}

static void HandleGameServerLogOn()
{{
	g_GameServerLoggedOn = true;
	SteamServersConnected_t conn;
	memset( &conn, 0, sizeof( conn ) );
	QueueCallbackImpl( SteamServersConnected_t::k_iCallback, true, &conn, sizeof( conn ) );
	GSPolicyResponse_t pol;
	pol.m_bSecure = 0;
	QueueCallbackImpl( GSPolicyResponse_t::k_iCallback, true, &pol, sizeof( pol ) );
}}

static void QueueUserStatsReceived()
{{
	UserStatsReceived_t ev;
	ev.m_nGameID = k_L4D2AppID;
	ev.m_eResult = k_EResultOK;
	ev.m_steamIDUser = GetLocalSteamID();
	QueueCallbackImpl( UserStatsReceived_t::k_iCallback, false, &ev, sizeof( ev ) );
}}

// --- Offline ISteamNetworking005 old socket table (slots 8-21) ---
struct OfflineListenSocket
{{
	bool active;
	SNetListenSocket_t handle;
	uint32 ip;
	uint16 port;
}};

struct OfflineConnSocket
{{
	bool active;
	SNetSocket_t handle;
	CSteamID remoteID;
	uint32 ip;
	uint16 port;
}};

static OfflineListenSocket g_ListenSockets[64];
static OfflineConnSocket g_ConnSockets[64];
static uint32 g_NextSocketHandle = 1;

static SNetListenSocket_t NetCreateListenSocket( int, uint32 nIP, uint16 nPort, bool )
{{
	for ( int i = 0; i < 64; ++i )
	{{
		if ( !g_ListenSockets[i].active )
		{{
			g_ListenSockets[i].active = true;
			g_ListenSockets[i].handle = (SNetListenSocket_t)( g_NextSocketHandle++ );
			g_ListenSockets[i].ip = nIP ? nIP : 0x7F000001u;
			g_ListenSockets[i].port = nPort ? nPort : 27015;
			return g_ListenSockets[i].handle;
		}}
	}}
	return 0;
}}

static SNetSocket_t NetCreateP2PConnectionSocket( CSteamID steamIDTarget, int, int, bool )
{{
	for ( int i = 0; i < 64; ++i )
	{{
		if ( !g_ConnSockets[i].active )
		{{
			g_ConnSockets[i].active = true;
			g_ConnSockets[i].handle = (SNetSocket_t)( g_NextSocketHandle++ );
			g_ConnSockets[i].remoteID = steamIDTarget;
			g_ConnSockets[i].ip = 0x7F000001u;
			g_ConnSockets[i].port = 0;
			return g_ConnSockets[i].handle;
		}}
	}}
	return 0;
}}

static SNetSocket_t NetCreateConnectionSocket( uint32 nIP, uint16 nPort, int )
{{
	for ( int i = 0; i < 64; ++i )
	{{
		if ( !g_ConnSockets[i].active )
		{{
			g_ConnSockets[i].active = true;
			g_ConnSockets[i].handle = (SNetSocket_t)( g_NextSocketHandle++ );
			g_ConnSockets[i].remoteID = CSteamID();
			g_ConnSockets[i].ip = nIP;
			g_ConnSockets[i].port = nPort;
			return g_ConnSockets[i].handle;
		}}
	}}
	return 0;
}}

static bool NetDestroySocket( SNetSocket_t hSocket )
{{
	for ( int i = 0; i < 64; ++i )
	{{
		if ( g_ConnSockets[i].active && g_ConnSockets[i].handle == hSocket )
		{{
			g_ConnSockets[i].active = false;
			return true;
		}}
	}}
	return false;
}}

static bool NetDestroyListenSocket( SNetListenSocket_t hSocket )
{{
	for ( int i = 0; i < 64; ++i )
	{{
		if ( g_ListenSockets[i].active && g_ListenSockets[i].handle == hSocket )
		{{
			g_ListenSockets[i].active = false;
			return true;
		}}
	}}
	return false;
}}

static bool NetGetSocketInfo( SNetSocket_t hSocket, CSteamID *pSteamIDRemote, int *peSocketStatus, uint32 *punIPRemote, uint16 *punPortRemote )
{{
	for ( int i = 0; i < 64; ++i )
	{{
		if ( g_ConnSockets[i].active && g_ConnSockets[i].handle == hSocket )
		{{
			if ( pSteamIDRemote ) *pSteamIDRemote = g_ConnSockets[i].remoteID;
			if ( peSocketStatus ) *peSocketStatus = k_ESNetSocketStateConnected;
			if ( punIPRemote ) *punIPRemote = g_ConnSockets[i].ip;
			if ( punPortRemote ) *punPortRemote = g_ConnSockets[i].port;
			return true;
		}}
	}}
	return false;
}}

static bool NetGetListenSocketInfo( SNetListenSocket_t hListenSocket, uint32 *pnIP, uint16 *pnPort )
{{
	for ( int i = 0; i < 64; ++i )
	{{
		if ( g_ListenSockets[i].active && g_ListenSockets[i].handle == hListenSocket )
		{{
			if ( pnIP ) *pnIP = g_ListenSockets[i].ip;
			if ( pnPort ) *pnPort = g_ListenSockets[i].port;
			return true;
		}}
	}}
	return false;
}}

static ESNetSocketConnectionType NetGetSocketConnectionType( SNetSocket_t hSocket )
{{
	for ( int i = 0; i < 64; ++i )
	{{
		if ( g_ConnSockets[i].active && g_ConnSockets[i].handle == hSocket )
			return k_ESNetSocketConnectionTypeUDP;
	}}
	return k_ESNetSocketConnectionTypeNotConnected;
}}

{fwd}

{ext}

static void *LookupGenericInterface( const char *pchVersion );

{chr(10).join(classes_code[1:])}

{classes_code[0]}

{defs}

static void *LookupGenericInterface( const char *pchVersion )
{{
\tif ( !pchVersion ) return NULL;
\tif ( strstr( pchVersion, "SteamGameCoordinator" ) ) return &g_SteamGameCoordinator;
\tif ( strstr( pchVersion, "SteamUserStats" ) || strstr( pchVersion, "STEAMUSERSTATS" ) ) return &g_SteamUserStats;
\tif ( strstr( pchVersion, "SteamUser" ) ) return &g_SteamUser;
\tif ( strstr( pchVersion, "SteamFriends" ) ) return &g_SteamFriends;
\tif ( strstr( pchVersion, "SteamUtils" ) ) return &g_SteamUtils;
\tif ( strstr( pchVersion, "SteamApps" ) || strstr( pchVersion, "STEAMAPPS" ) ) return &g_SteamApps;
\tif ( strstr( pchVersion, "SteamMatchMakingServers" ) ) return &g_SteamMatchmakingServers;
\tif ( strstr( pchVersion, "SteamMatchMaking" ) ) return &g_SteamMatchmaking;
\tif ( strstr( pchVersion, "SteamNetworking" ) ) return &g_SteamNetworking;
\tif ( strstr( pchVersion, "SteamRemoteStorage" ) || strstr( pchVersion, "STEAMREMOTESTORAGE" ) ) return &g_SteamRemoteStorage;
\tif ( strstr( pchVersion, "SteamHTTP" ) || strstr( pchVersion, "STEAMHTTP" ) ) return &g_SteamHTTP;
\tif ( strstr( pchVersion, "SteamScreenshots" ) || strstr( pchVersion, "STEAMSCREENSHOTS" ) ) return &g_SteamScreenshots;
\tif ( strstr( pchVersion, "SteamUnifiedMessages" ) || strstr( pchVersion, "STEAMUNIFIEDMESSAGES" ) ) return &g_SteamUnifiedMessages;
\tif ( strstr( pchVersion, "SteamGameServerStats" ) ) return &g_SteamGameServerStats;
\tif ( strstr( pchVersion, "SteamGameServer" ) ) return &g_SteamGameServer;
\tif ( strstr( pchVersion, "SteamContentServer" ) ) return &g_SteamContentServer;
\tif ( strstr( pchVersion, "SteamClient" ) ) return &g_SteamClient;
\treturn NULL;
}}

extern "C" {{

ISteamClient *g_pSteamClientGameServer = &g_SteamClient;

bool SteamAPI_Init() {{ SteamTraceExport( "SteamAPI_Init", NULL ); return true; }}
bool SteamAPI_InitSafe() {{ SteamTraceExport( "SteamAPI_InitSafe", NULL ); return true; }}
void SteamAPI_Shutdown() {{ SteamTraceExport( "SteamAPI_Shutdown", NULL ); SteamTraceFlushSummary(); }}
bool SteamAPI_IsSteamRunning() {{ SteamTraceExport( "SteamAPI_IsSteamRunning", NULL ); return true; }}
bool SteamAPI_RestartAppIfNecessary( uint32 ) {{ SteamTraceExport( "SteamAPI_RestartAppIfNecessary", NULL ); return false; }}
const char *SteamAPI_GetSteamInstallPath() {{ SteamTraceExport( "SteamAPI_GetSteamInstallPath", NULL ); return "."; }}
void SteamAPI_RunCallbacks() {{ SteamTraceExport( "SteamAPI_RunCallbacks", NULL ); DispatchCallbacksImpl( false ); }}
void SteamAPI_RegisterCallback( CCallbackBase *pCallback, int iCallback ) {{ char b[32]; _snprintf( b, sizeof(b)-1, "cb=%d", iCallback ); b[31]=0; SteamTraceExport( "SteamAPI_RegisterCallback", b ); RegisterCallbackImpl( pCallback, iCallback ); }}
void SteamAPI_UnregisterCallback( CCallbackBase *pCallback ) {{ SteamTraceExport( "SteamAPI_UnregisterCallback", NULL ); UnregisterCallbackImpl( pCallback ); }}
void SteamAPI_RegisterCallResult( CCallbackBase *, SteamAPICall_t ) {{ SteamTraceExport( "SteamAPI_RegisterCallResult", NULL ); }}
void SteamAPI_UnregisterCallResult( CCallbackBase *, SteamAPICall_t ) {{ SteamTraceExport( "SteamAPI_UnregisterCallResult", NULL ); }}
void SteamAPI_SetBreakpadAppID( uint32 ) {{ SteamTraceExport( "SteamAPI_SetBreakpadAppID", NULL ); }}
void SteamAPI_SetMiniDumpComment( const char * ) {{ SteamTraceExport( "SteamAPI_SetMiniDumpComment", NULL ); }}
void SteamAPI_SetTryCatchCallbacks( bool ) {{ SteamTraceExport( "SteamAPI_SetTryCatchCallbacks", NULL ); }}
void SteamAPI_UseBreakpadCrashHandler( const char *, const char *, const char *, bool, void *, PFNPreMinidumpCallback ) {{ SteamTraceExport( "SteamAPI_UseBreakpadCrashHandler", NULL ); }}
void SteamAPI_WriteMiniDump( uint32, void *, uint32 ) {{ SteamTraceExport( "SteamAPI_WriteMiniDump", NULL ); }}

HSteamPipe GetHSteamPipe() {{ SteamTraceExport( "GetHSteamPipe", NULL ); return 1; }}
HSteamUser GetHSteamUser() {{ SteamTraceExport( "GetHSteamUser", NULL ); return 1; }}
HSteamPipe SteamAPI_GetHSteamPipe() {{ SteamTraceExport( "SteamAPI_GetHSteamPipe", NULL ); return 1; }}
HSteamUser SteamAPI_GetHSteamUser() {{ SteamTraceExport( "SteamAPI_GetHSteamUser", NULL ); return 1; }}
HSteamUser Steam_GetHSteamUserCurrent() {{ SteamTraceExport( "Steam_GetHSteamUserCurrent", NULL ); return 1; }}
void Steam_RegisterInterfaceFuncs( void * ) {{ SteamTraceExport( "Steam_RegisterInterfaceFuncs", NULL ); }}
void Steam_RunCallbacks( HSteamPipe, bool ) {{ SteamTraceExport( "Steam_RunCallbacks", NULL ); }}

ISteamClient *SteamClient() {{ SteamTraceExport( "SteamClient", NULL ); return &g_SteamClient; }}
ISteamUser *SteamUser() {{ SteamTraceExport( "SteamUser", NULL ); return &g_SteamUser; }}
ISteamFriends *SteamFriends() {{ SteamTraceExport( "SteamFriends", NULL ); return &g_SteamFriends; }}
ISteamUtils *SteamUtils() {{ SteamTraceExport( "SteamUtils", NULL ); return &g_SteamUtils; }}
ISteamApps *SteamApps() {{ SteamTraceExport( "SteamApps", NULL ); return &g_SteamApps; }}
ISteamMatchmaking *SteamMatchmaking() {{ SteamTraceExport( "SteamMatchmaking", NULL ); return &g_SteamMatchmaking; }}
ISteamMatchmakingServers *SteamMatchmakingServers() {{ SteamTraceExport( "SteamMatchmakingServers", NULL ); return &g_SteamMatchmakingServers; }}
ISteamUserStats *SteamUserStats() {{ SteamTraceExport( "SteamUserStats", NULL ); return &g_SteamUserStats; }}
ISteamNetworking *SteamNetworking() {{ SteamTraceExport( "SteamNetworking", NULL ); return &g_SteamNetworking; }}
ISteamRemoteStorage *SteamRemoteStorage() {{ SteamTraceExport( "SteamRemoteStorage", NULL ); return &g_SteamRemoteStorage; }}
ISteamScreenshots *SteamScreenshots() {{ SteamTraceExport( "SteamScreenshots", NULL ); return &g_SteamScreenshots; }}
ISteamHTTP *SteamHTTP() {{ SteamTraceExport( "SteamHTTP", NULL ); return &g_SteamHTTP; }}
ISteamUnifiedMessages *SteamUnifiedMessages() {{ SteamTraceExport( "SteamUnifiedMessages", NULL ); return &g_SteamUnifiedMessages; }}

ISteamGameServer *SteamGameServer() {{ SteamTraceExport( "SteamGameServer", NULL ); return &g_SteamGameServer; }}
ISteamUtils *SteamGameServerUtils() {{ SteamTraceExport( "SteamGameServerUtils", NULL ); return &g_SteamUtils; }}
ISteamNetworking *SteamGameServerNetworking() {{ SteamTraceExport( "SteamGameServerNetworking", NULL ); return &g_SteamNetworking; }}
ISteamGameServerStats *SteamGameServerStats() {{ SteamTraceExport( "SteamGameServerStats", NULL ); return &g_SteamGameServerStats; }}
ISteamHTTP *SteamGameServerHTTP() {{ SteamTraceExport( "SteamGameServerHTTP", NULL ); return &g_SteamHTTP; }}
ISteamApps *SteamGameServerApps() {{ SteamTraceExport( "SteamGameServerApps", NULL ); return &g_SteamApps; }}

bool SteamGameServer_Init( uint32, uint16, uint16, uint16, EServerMode, const char * ) {{ SteamTraceExport( "SteamGameServer_Init", NULL ); return true; }}
bool SteamGameServer_InitSafe( uint32, uint16, uint16, uint16, EServerMode, const char * ) {{ SteamTraceExport( "SteamGameServer_InitSafe", NULL ); return true; }}
void SteamGameServer_Shutdown() {{ SteamTraceExport( "SteamGameServer_Shutdown", NULL ); SteamTraceFlushSummary(); }}
void SteamGameServer_RunCallbacks() {{ SteamTraceExport( "SteamGameServer_RunCallbacks", NULL ); DispatchCallbacksImpl( true ); }}
bool SteamGameServer_BSecure() {{ SteamTraceExport( "SteamGameServer_BSecure", NULL ); return false; }}
uint64 SteamGameServer_GetSteamID() {{ SteamTraceExport( "SteamGameServer_GetSteamID", NULL ); return 0x0140000100000001ULL; }}
HSteamPipe SteamGameServer_GetHSteamPipe() {{ SteamTraceExport( "SteamGameServer_GetHSteamPipe", NULL ); return 1; }}
HSteamUser SteamGameServer_GetHSteamUser() {{ SteamTraceExport( "SteamGameServer_GetHSteamUser", NULL ); return 1; }}
uint32 SteamGameServer_GetIPCCallCount() {{ SteamTraceExport( "SteamGameServer_GetIPCCallCount", NULL ); return ++g_IPCCallCount; }}

ISteamContentServer *SteamContentServer() {{ SteamTraceExport( "SteamContentServer", NULL ); return &g_SteamContentServer; }}
ISteamUtils *SteamContentServerUtils() {{ SteamTraceExport( "SteamContentServerUtils", NULL ); return &g_SteamUtils; }}
bool SteamContentServer_Init( uint32, uint16, uint16 ) {{ SteamTraceExport( "SteamContentServer_Init", NULL ); return true; }}
void SteamContentServer_RunCallbacks() {{ SteamTraceExport( "SteamContentServer_RunCallbacks", NULL ); }}
void SteamContentServer_Shutdown() {{ SteamTraceExport( "SteamContentServer_Shutdown", NULL ); }}

void *SteamInternal_CreateInterface( const char *ver )
{{
	SteamTraceExport( "SteamInternal_CreateInterface", ver ? ver : "<null>" );
	return g_SteamClient.GetISteamGenericInterface( 1, 1, ver );
}}
void *SteamInternal_FindOrCreateUserInterface( HSteamUser hSteamUser, const char *pszVersion )
{{
	SteamTraceExport( "SteamInternal_FindOrCreateUserInterface", pszVersion ? pszVersion : "<null>" );
	return g_SteamClient.GetISteamGenericInterface( hSteamUser, 1, pszVersion );
}}
void *SteamInternal_ContextInit( void *pContextInitData )
{{
	SteamTraceExport( "SteamInternal_ContextInit", NULL );
	if ( !pContextInitData )
		return NULL;
	struct ContextInitData_t {{ void (*pFn)( void * ); uintptr_t counter; void *ctx[1]; }};
	ContextInitData_t *p = (ContextInitData_t *)pContextInitData;
	if ( p->counter == 0 )
	{{
		p->counter = 1;
		if ( p->pFn )
			p->pFn( p->ctx );
	}}
	return p->ctx;
}}

}} // extern "C"
"""

    open(os.path.join(out_dir, "steam_api_l4d2.cpp"), "w", newline="\r\n").write(cpp)
    open(os.path.join(out_dir, "steam_api.def"), "w", newline="\r\n").write(
        "LIBRARY steam_api\r\nEXPORTS\r\n    " + "\r\n    ".join(EXPORTS) + "\r\n"
    )
    print(f"Generated steam_api_l4d2.cpp ({len(cpp)} bytes) and steam_api.def ({len(EXPORTS)} exports)")


if __name__ == "__main__":
    main()
