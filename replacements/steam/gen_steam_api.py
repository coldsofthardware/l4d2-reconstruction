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
    ("CSteamUtilsOffline", "GetAppID"): "return k_L4D2AppID;",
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
    ("CSteamUserStatsOffline", "RequestCurrentStats"): "return true;",
    ("CSteamUserStatsOffline", "StoreStats"): "return true;",
    ("CSteamUserStatsOffline", "GetAchievementName"): 'return "";',
    ("CSteamUserStatsOffline", "GetAchievementDisplayAttribute"): 'return "";',
    ("CSteamUserStatsOffline", "GetLeaderboardName"): 'return "";',
    ("CSteamMatchmakingOffline", "GetLobbyData"): 'return "";',
    ("CSteamMatchmakingOffline", "GetLobbyMemberData"): 'return "";',
    ("CSteamMatchmakingOffline", "GetLobbyOwner"): "return GetLocalSteamID();",
    ("CSteamRemoteStorageOffline", "GetFileNameAndSize"): 'if ( pnFileSizeInBytes ) *pnFileSizeInBytes = 0; return "";',
    ("CSteamRemoteStorageOffline", "GetQuota"): "if ( pnTotalBytes ) *pnTotalBytes = 100 * 1024 * 1024; if ( puAvailableBytes ) *puAvailableBytes = 100 * 1024 * 1024; return true;",
    ("CSteamGameServerOffline", "InitGameServer"): "return true;",
    ("CSteamGameServerOffline", "BLoggedOn"): "return true;",
    ("CSteamGameServerOffline", "BSecure"): "return false;",
    ("CSteamGameServerOffline", "GetSteamID"): "return CSteamID( (uint64)0x0140000100000001ULL );",
    ("CSteamGameServerOffline", "GetPublicIP"): "return 0x7F000001u;",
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
            lines.append(f"\tvirtual {ret} {name}( {params} ){const_sfx} {{ {ret_stmt} }}")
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
#include <stdlib.h>
#include <string.h>

#include "steam/steam_api.h"
#include "steam/steam_gameserver.h"
#include "steam/isteamgamecoordinator.h"
#include "steam/isteamunifiedmessages.h"
#include "steam/isteamcontentserver.h"

static const AppId_t k_L4D2AppID = 550;
static uint32 g_IPCCallCount = 0;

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

bool SteamAPI_Init() {{ return true; }}
bool SteamAPI_InitSafe() {{ return true; }}
void SteamAPI_Shutdown() {{}}
bool SteamAPI_IsSteamRunning() {{ return true; }}
bool SteamAPI_RestartAppIfNecessary( uint32 ) {{ return false; }}
const char *SteamAPI_GetSteamInstallPath() {{ return "."; }}
void SteamAPI_RunCallbacks() {{}}
void SteamAPI_RegisterCallback( CCallbackBase *, int ) {{}}
void SteamAPI_UnregisterCallback( CCallbackBase * ) {{}}
void SteamAPI_RegisterCallResult( CCallbackBase *, SteamAPICall_t ) {{}}
void SteamAPI_UnregisterCallResult( CCallbackBase *, SteamAPICall_t ) {{}}
void SteamAPI_SetBreakpadAppID( uint32 ) {{}}
void SteamAPI_SetMiniDumpComment( const char * ) {{}}
void SteamAPI_SetTryCatchCallbacks( bool ) {{}}
void SteamAPI_UseBreakpadCrashHandler( const char *, const char *, const char *, bool, void *, PFNPreMinidumpCallback ) {{}}
void SteamAPI_WriteMiniDump( uint32, void *, uint32 ) {{}}

HSteamPipe GetHSteamPipe() {{ return 1; }}
HSteamUser GetHSteamUser() {{ return 1; }}
HSteamPipe SteamAPI_GetHSteamPipe() {{ return 1; }}
HSteamUser SteamAPI_GetHSteamUser() {{ return 1; }}
HSteamUser Steam_GetHSteamUserCurrent() {{ return 1; }}
void Steam_RegisterInterfaceFuncs( void * ) {{}}
void Steam_RunCallbacks( HSteamPipe, bool ) {{}}

ISteamClient *SteamClient() {{ return &g_SteamClient; }}
ISteamUser *SteamUser() {{ return &g_SteamUser; }}
ISteamFriends *SteamFriends() {{ return &g_SteamFriends; }}
ISteamUtils *SteamUtils() {{ return &g_SteamUtils; }}
ISteamApps *SteamApps() {{ return &g_SteamApps; }}
ISteamMatchmaking *SteamMatchmaking() {{ return &g_SteamMatchmaking; }}
ISteamMatchmakingServers *SteamMatchmakingServers() {{ return &g_SteamMatchmakingServers; }}
ISteamUserStats *SteamUserStats() {{ return &g_SteamUserStats; }}
ISteamNetworking *SteamNetworking() {{ return &g_SteamNetworking; }}
ISteamRemoteStorage *SteamRemoteStorage() {{ return &g_SteamRemoteStorage; }}
ISteamScreenshots *SteamScreenshots() {{ return &g_SteamScreenshots; }}
ISteamHTTP *SteamHTTP() {{ return &g_SteamHTTP; }}
ISteamUnifiedMessages *SteamUnifiedMessages() {{ return &g_SteamUnifiedMessages; }}

ISteamGameServer *SteamGameServer() {{ return &g_SteamGameServer; }}
ISteamUtils *SteamGameServerUtils() {{ return &g_SteamUtils; }}
ISteamNetworking *SteamGameServerNetworking() {{ return &g_SteamNetworking; }}
ISteamGameServerStats *SteamGameServerStats() {{ return &g_SteamGameServerStats; }}
ISteamHTTP *SteamGameServerHTTP() {{ return &g_SteamHTTP; }}
ISteamApps *SteamGameServerApps() {{ return &g_SteamApps; }}

bool SteamGameServer_Init( uint32, uint16, uint16, uint16, EServerMode, const char * ) {{ return true; }}
bool SteamGameServer_InitSafe( uint32, uint16, uint16, uint16, EServerMode, const char * ) {{ return true; }}
void SteamGameServer_Shutdown() {{}}
void SteamGameServer_RunCallbacks() {{}}
bool SteamGameServer_BSecure() {{ return false; }}
uint64 SteamGameServer_GetSteamID() {{ return 0x0140000100000001ULL; }}
HSteamPipe SteamGameServer_GetHSteamPipe() {{ return 1; }}
HSteamUser SteamGameServer_GetHSteamUser() {{ return 1; }}
uint32 SteamGameServer_GetIPCCallCount() {{ return ++g_IPCCallCount; }}

ISteamContentServer *SteamContentServer() {{ return &g_SteamContentServer; }}
ISteamUtils *SteamContentServerUtils() {{ return &g_SteamUtils; }}
bool SteamContentServer_Init( uint32, uint16, uint16 ) {{ return true; }}
void SteamContentServer_RunCallbacks() {{}}
void SteamContentServer_Shutdown() {{}}

void *SteamInternal_CreateInterface( const char *ver )
{{
	return g_SteamClient.GetISteamGenericInterface( 1, 1, ver );
}}
void *SteamInternal_FindOrCreateUserInterface( HSteamUser hSteamUser, const char *pszVersion )
{{
	return g_SteamClient.GetISteamGenericInterface( hSteamUser, 1, pszVersion );
}}
void *SteamInternal_ContextInit( void *pContextInitData )
{{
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
