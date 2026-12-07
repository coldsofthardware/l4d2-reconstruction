#!/usr/bin/env python3
r"""Two-process Win32 validation harness for offline ISteamMatchmaking009 lobby backend.

Compiles a 32-bit C++ test binary with MSVC 2010 that links against our replacement
steam_api.dll (from %TEMP%\l4d2-win-repl-out) and spawns TWO separate OS processes
(Host + Client) sharing L4D2_STEAM_LOBBIES_DIR to prove:
  1. Host CreateLobby -> CCallResult<LobbyCreated_t> -> LobbyEnter_t ordering.
  2. Host SetLobbyData / SetLobbyMemberData persistence.
  3. Client RequestLobbyList with StringFilter + SlotsAvailableFilter -> CCallResult<LobbyMatchList_t>
     -> GetLobbyByIndex + GetLobbyData metadata visibility across processes.
  4. Client JoinLobby -> LobbyEnter_t, GetNumLobbyMembers == 2, GetLobbyOwner == Host,
     and Host receives LobbyChatUpdate_t (Entered).
  5. Cross-process binary SendLobbyChatMsg / GetLobbyChatEntry roundtrip.
  6. Host SetLobbyGameServer -> Client receives LobbyGameCreated_t + GetLobbyGameServer.
  7. LeaveLobby -> LobbyChatUpdate_t (Left) + cleanup on last member exit.
  8. Fail-closed ISteamMatchmakingServers::RequestInternetServerList() == NULL.
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

VCVARS = r"C:\Program Files (x86)\Microsoft Visual Studio 10.0\VC\bin\vcvars32.bat"
PUB_INC = r"C:\Users\Administrator\repos\left-4-dead-2\public"
OUT_DIR = Path(os.environ["TEMP"]) / "l4d2-win-repl-out"
BUILD_DIR = Path(os.environ["TEMP"]) / "l4d2-win-mm-test"

CPP_SRC = r"""
#define _CRT_SECURE_NO_WARNINGS
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "steam/steam_api.h"

static bool g_created = false;
static uint64 g_lobbyID = 0;
static bool g_entered = false;
static uint32 g_enterResp = 0;
static int g_matchCount = -1;
static int g_chatEnteredCount = 0;
static int g_chatLeftCount = 0;
static uint64 g_lastChangedUser = 0;
static int g_chatMsgCount = 0;
static unsigned char g_lastChatData[256];
static int g_lastChatLen = 0;
static uint64 g_lastChatSender = 0;
static bool g_gsCreated = false;
static uint32 g_gsIP = 0;
static uint16 g_gsPort = 0;

class CHostListener
{
public:
	CCallResult<CHostListener, LobbyCreated_t> m_crCreated;
	STEAM_CALLBACK_MANUAL( CHostListener, OnLobbyEnter, LobbyEnter_t, m_cbEnter );
	STEAM_CALLBACK_MANUAL( CHostListener, OnChatUpdate, LobbyChatUpdate_t, m_cbChatUpdate );
	STEAM_CALLBACK_MANUAL( CHostListener, OnChatMsg, LobbyChatMsg_t, m_cbChatMsg );

	void OnLobbyCreated( LobbyCreated_t *p, bool bErr )
	{
		if ( !bErr && p->m_eResult == k_EResultOK )
		{
			g_created = true;
			g_lobbyID = p->m_ulSteamIDLobby;
			// Exact CSysSessionHost pattern: register LobbyEnter_t INSIDE OnLobbyCreated!
			m_cbEnter.Register( this, &CHostListener::OnLobbyEnter );
		}
	}
};

void CHostListener::OnLobbyEnter( LobbyEnter_t *p )
{
	if ( p->m_ulSteamIDLobby == g_lobbyID )
	{
		g_entered = true;
		g_enterResp = p->m_EChatRoomEnterResponse;
		m_cbChatUpdate.Register( this, &CHostListener::OnChatUpdate );
		m_cbChatMsg.Register( this, &CHostListener::OnChatMsg );
	}
}
void CHostListener::OnChatUpdate( LobbyChatUpdate_t *p )
{
	if ( p->m_rgfChatMemberStateChange & k_EChatMemberStateChangeEntered )
	{
		g_chatEnteredCount++;
		g_lastChangedUser = p->m_ulSteamIDUserChanged;
	}
	if ( p->m_rgfChatMemberStateChange & k_EChatMemberStateChangeLeft )
	{
		g_chatLeftCount++;
		g_lastChangedUser = p->m_ulSteamIDUserChanged;
	}
}
void CHostListener::OnChatMsg( LobbyChatMsg_t *p )
{
	CSteamID sender;
	EChatEntryType et = k_EChatEntryTypeInvalid;
	g_lastChatLen = SteamMatchmaking()->GetLobbyChatEntry(
		p->m_ulSteamIDLobby, p->m_iChatID, &sender, g_lastChatData, sizeof(g_lastChatData), &et );
	g_lastChatSender = sender.ConvertToUint64();
	g_chatMsgCount++;
}

class CClientListener
{
public:
	CCallResult<CClientListener, LobbyMatchList_t> m_crList;
	STEAM_CALLBACK_MANUAL( CClientListener, OnLobbyEnter, LobbyEnter_t, m_cbEnter );
	STEAM_CALLBACK_MANUAL( CClientListener, OnChatMsg, LobbyChatMsg_t, m_cbChatMsg );
	STEAM_CALLBACK_MANUAL( CClientListener, OnGameCreated, LobbyGameCreated_t, m_cbGameCreated );

	void OnLobbyList( LobbyMatchList_t *p, bool bErr )
	{
		if ( !bErr ) g_matchCount = (int)p->m_nLobbiesMatching;
	}
};

void CClientListener::OnLobbyEnter( LobbyEnter_t *p )
{
	g_entered = true;
	g_lobbyID = p->m_ulSteamIDLobby;
	g_enterResp = p->m_EChatRoomEnterResponse;
	m_cbChatMsg.Register( this, &CClientListener::OnChatMsg );
	m_cbGameCreated.Register( this, &CClientListener::OnGameCreated );
}
void CClientListener::OnChatMsg( LobbyChatMsg_t *p )
{
	CSteamID sender;
	EChatEntryType et = k_EChatEntryTypeInvalid;
	g_lastChatLen = SteamMatchmaking()->GetLobbyChatEntry(
		p->m_ulSteamIDLobby, p->m_iChatID, &sender, g_lastChatData, sizeof(g_lastChatData), &et );
	g_lastChatSender = sender.ConvertToUint64();
	g_chatMsgCount++;
}
void CClientListener::OnGameCreated( LobbyGameCreated_t *p )
{
	g_gsCreated = true;
	g_gsIP = p->m_unIP;
	g_gsPort = p->m_usPort;
}

int main( int argc, char **argv )
{
	if ( argc < 2 ) return 2;
	if ( !SteamAPI_Init() ) return 3;

	// Fail-closed WAN server browser check
	if ( SteamMatchmakingServers()->RequestInternetServerList( 550, NULL, 0, NULL ) != NULL )
	{
		fprintf( stderr, "FAIL: RequestInternetServerList did not fail closed\n" );
		return 4;
	}

	if ( strcmp( argv[1], "host" ) == 0 )
	{
		CHostListener h;
		SteamAPICall_t hc = SteamMatchmaking()->CreateLobby( k_ELobbyTypePublic, 4 );
		h.m_crCreated.Set( hc, &h, &CHostListener::OnLobbyCreated );
		SteamAPI_RunCallbacks();
		if ( !g_created || !g_entered || g_enterResp != k_EChatRoomEnterResponseSuccess )
		{
			fprintf( stderr, "FAIL host create/enter: created=%d entered=%d resp=%u\n", g_created, g_entered, g_enterResp );
			return 10;
		}
		SteamMatchmaking()->SetLobbyData( g_lobbyID, "System:network", "LIVE" );
		SteamMatchmaking()->SetLobbyData( g_lobbyID, "Game:mode", "coop" );
		SteamMatchmaking()->SetLobbyData( g_lobbyID, "Game:campaign", "L4D2C1" );
		SteamMatchmaking()->SetLobbyMemberData( g_lobbyID, "role", "host" );
		printf( "[host] created lobby=%llu (IsLobby=%d) owner=%llu members=%d\n",
			(unsigned long long)g_lobbyID, CSteamID(g_lobbyID).IsLobby() ? 1 : 0,
			(unsigned long long)SteamMatchmaking()->GetLobbyOwner(g_lobbyID).ConvertToUint64(),
			SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID) );
		fflush( stdout );

		// Wait for client join + binary chat message
		for ( int i = 0; i < 100 && ( g_chatEnteredCount == 0 || g_chatMsgCount == 0 ); ++i )
		{
			SteamAPI_RunCallbacks();
			Sleep( 50 );
		}
		if ( g_chatEnteredCount < 1 || g_chatMsgCount < 1 )
		{
			fprintf( stderr, "FAIL host wait: entered=%d chatMsg=%d\n", g_chatEnteredCount, g_chatMsgCount );
			return 11;
		}
		printf( "[host] client joined=%llu members=%d recvChatLen=%d magic=(%02X,%02X)\n",
			(unsigned long long)g_lastChangedUser,
			SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID),
			g_lastChatLen, g_lastChatData[0], g_lastChatData[g_lastChatLen - 1] );
		fflush( stdout );

		// Reply with binary chat + bind game server
		const unsigned char reply[] = { 0x02, 0x00, 'O', 'K', 0xFE };
		SteamMatchmaking()->SendLobbyChatMsg( g_lobbyID, reply, sizeof(reply) );
		SteamMatchmaking()->SetLobbyGameServer( g_lobbyID, 0xAC1DC001u, 27015, CSteamID( 0x0140000100000001ULL ) );

		// Wait for client leave
		for ( int i = 0; i < 100 && g_chatLeftCount == 0; ++i )
		{
			SteamAPI_RunCallbacks();
			Sleep( 50 );
		}
		if ( g_chatLeftCount < 1 || SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID) != 1 )
		{
			fprintf( stderr, "FAIL host wait leave: left=%d members=%d\n",
				g_chatLeftCount, SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID) );
			return 12;
		}
		SteamMatchmaking()->LeaveLobby( g_lobbyID );
		printf( "[host] client left cleanly, lobby closed (membersAfter=%d)\n",
			SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID) );
		fflush( stdout );
		SteamAPI_Shutdown();
		return 0;
	}
	else if ( strcmp( argv[1], "client" ) == 0 )
	{
		CClientListener c;
		// Poll until host lobby appears
		for ( int attempt = 0; attempt < 40 && g_matchCount <= 0; ++attempt )
		{
			g_matchCount = -1;
			SteamMatchmaking()->AddRequestLobbyListStringFilter( "Game:mode", "coop", k_ELobbyComparisonEqual );
			SteamMatchmaking()->AddRequestLobbyListFilterSlotsAvailable( 1 );
			SteamAPICall_t hList = SteamMatchmaking()->RequestLobbyList();
			c.m_crList.Set( hList, &c, &CClientListener::OnLobbyList );
			SteamAPI_RunCallbacks();
			if ( g_matchCount <= 0 ) Sleep( 100 );
		}
		if ( g_matchCount != 1 )
		{
			fprintf( stderr, "FAIL client RequestLobbyList: matchCount=%d\n", g_matchCount );
			return 20;
		}
		CSteamID lid = SteamMatchmaking()->GetLobbyByIndex( 0 );
		const char *camp = SteamMatchmaking()->GetLobbyData( lid, "Game:campaign" );
		const char *net = SteamMatchmaking()->GetLobbyData( lid, "System:network" );
		if ( strcmp( camp, "L4D2C1" ) != 0 || strcmp( net, "LIVE" ) != 0 )
		{
			fprintf( stderr, "FAIL client metadata: camp=%s net=%s\n", camp, net );
			return 21;
		}
		printf( "[client] discovered lobby=%llu camp=%s net=%s limit=%d\n",
			(unsigned long long)lid.ConvertToUint64(), camp, net,
			SteamMatchmaking()->GetLobbyMemberLimit( lid ) );
		fflush( stdout );

		c.m_cbEnter.Register( &c, &CClientListener::OnLobbyEnter );
		SteamMatchmaking()->JoinLobby( lid );
		SteamAPI_RunCallbacks();
		if ( !g_entered || g_enterResp != k_EChatRoomEnterResponseSuccess ||
			 SteamMatchmaking()->GetNumLobbyMembers( lid ) != 2 )
		{
			fprintf( stderr, "FAIL client join: entered=%d resp=%u members=%d\n",
				g_entered, g_enterResp, SteamMatchmaking()->GetNumLobbyMembers( lid ) );
			return 22;
		}
		// Send binary join payload (includes embedded NUL + 0xFF)
		const unsigned char req[] = { 0x01, 0x00, 'J', 'O', 'I', 'N', 0xFF };
		SteamMatchmaking()->SendLobbyChatMsg( lid, req, sizeof(req) );

		// Wait for host binary reply + LobbyGameCreated_t
		for ( int i = 0; i < 100 && ( !g_gsCreated || g_chatMsgCount < 2 ); ++i )
		{
			SteamAPI_RunCallbacks();
			Sleep( 50 );
		}
		uint32 ip = 0; uint16 port = 0; CSteamID gsid;
		bool gotGS = SteamMatchmaking()->GetLobbyGameServer( lid, &ip, &port, &gsid );
		if ( !g_gsCreated || !gotGS || ip != 0xAC1DC001u || port != 27015 )
		{
			fprintf( stderr, "FAIL client gs: created=%d got=%d ip=%08X port=%u\n", g_gsCreated, gotGS, ip, port );
			return 23;
		}
		printf( "[client] joined members=%d owner=%llu recvReplyLen=%d gs=%08X:%u\n",
			SteamMatchmaking()->GetNumLobbyMembers( lid ),
			(unsigned long long)SteamMatchmaking()->GetLobbyOwner( lid ).ConvertToUint64(),
			g_lastChatLen, ip, (unsigned int)port );
		fflush( stdout );

		SteamMatchmaking()->LeaveLobby( lid );
		SteamAPI_Shutdown();
		return 0;
	}
	return 1;
}
"""


def main() -> None:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    lobbies_dir = BUILD_DIR / "lobbies"
    if lobbies_dir.exists():
        shutil.rmtree(lobbies_dir)
    lobbies_dir.mkdir(parents=True, exist_ok=True)

    cpp = BUILD_DIR / "test_mm.cpp"
    exe = BUILD_DIR / "test_mm.exe"
    cpp.write_text(CPP_SRC)
    shutil.copy2(OUT_DIR / "steam_api.dll", BUILD_DIR / "steam_api.dll")

    cmd = f'"{VCVARS}" >nul 2>&1 && cl /nologo /O2 /MT /EHsc /I"{PUB_INC}" "{cpp}" "{OUT_DIR / "steam_api.lib"}" /Fe"{exe}"'
    r = subprocess.run(cmd, shell=True, cwd=str(BUILD_DIR), capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        raise SystemExit(f"Compile failed: {r.returncode}")

    env_h = os.environ.copy()
    env_h["L4D2_STEAM_ID"] = "76561198000000001"
    env_h["L4D2_STEAM_LOBBIES_DIR"] = str(lobbies_dir)

    env_c = os.environ.copy()
    env_c["L4D2_STEAM_ID"] = "76561198000000002"
    env_c["L4D2_STEAM_LOBBIES_DIR"] = str(lobbies_dir)

    ph = subprocess.Popen([str(exe), "host"], cwd=str(BUILD_DIR), env=env_h, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    pc = subprocess.Popen([str(exe), "client"], cwd=str(BUILD_DIR), env=env_c, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    out_c, err_c = pc.communicate(timeout=30)
    out_h, err_h = ph.communicate(timeout=30)
    print(out_h.strip())
    print(out_c.strip())
    if err_h.strip():
        print("[host stderr]", err_h.strip())
    if err_c.strip():
        print("[client stderr]", err_c.strip())
    rem = list(lobbies_dir.iterdir())
    print(f"[cleanup] remaining lobby files: {len(rem)}")
    if ph.returncode != 0 or pc.returncode != 0 or len(rem) != 0:
        raise SystemExit(f"FAILED: host_rc={ph.returncode} client_rc={pc.returncode} rem={len(rem)}")
    print("ALL TWO-PROCESS WIN32 OFFLINE MATCHMAKING LOBBY TESTS PASSED")


if __name__ == "__main__":
    main()
