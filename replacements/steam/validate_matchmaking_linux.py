#!/usr/bin/env python3
"""Two-process 32-bit Linux validation harness for offline ISteamMatchmaking009 lobby backend.

Compiles a 32-bit C++ test binary with g++ -m32 linked against /var/tmp/l4d2-linux-steam/libsteam_api.so
and spawns TWO separate Linux processes (Host + Client) sharing L4D2_STEAM_LOBBIES_DIR to prove
the exact same cross-platform lobby lifecycle validated on Windows.
"""
import os
import shutil
import subprocess
from pathlib import Path

PUB_INC = "/mnt/c/Users/Administrator/repos/left-4-dead-2/public"
STEAM_DIR = Path("/var/tmp/l4d2-linux-steam")
BUILD_DIR = Path("/var/tmp/l4d2-linux-mm-test")

CPP_SRC = r"""
#include <stdio.h>
#include <string.h>
#include <unistd.h>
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
			return 10;
		SteamMatchmaking()->SetLobbyData( g_lobbyID, "System:network", "LIVE" );
		SteamMatchmaking()->SetLobbyData( g_lobbyID, "Game:mode", "coop" );
		SteamMatchmaking()->SetLobbyData( g_lobbyID, "Game:campaign", "L4D2C1" );
		SteamMatchmaking()->SetLobbyMemberData( g_lobbyID, "role", "host" );
		printf( "[host] created lobby=%llu (IsLobby=%d) owner=%llu members=%d\n",
			(unsigned long long)g_lobbyID, CSteamID(g_lobbyID).IsLobby() ? 1 : 0,
			(unsigned long long)SteamMatchmaking()->GetLobbyOwner(g_lobbyID).ConvertToUint64(),
			SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID) );
		fflush( stdout );

		for ( int i = 0; i < 100 && ( g_chatEnteredCount == 0 || g_chatMsgCount == 0 ); ++i )
		{
			SteamAPI_RunCallbacks();
			usleep( 50000 );
		}
		if ( g_chatEnteredCount < 1 || g_chatMsgCount < 1 ) return 11;
		printf( "[host] client joined=%llu members=%d recvChatLen=%d magic=(%02X,%02X)\n",
			(unsigned long long)g_lastChangedUser,
			SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID),
			g_lastChatLen, g_lastChatData[0], g_lastChatData[g_lastChatLen - 1] );
		fflush( stdout );

		const unsigned char reply[] = { 0x02, 0x00, 'O', 'K', 0xFE };
		SteamMatchmaking()->SendLobbyChatMsg( g_lobbyID, reply, sizeof(reply) );
		SteamMatchmaking()->SetLobbyGameServer( g_lobbyID, 0xAC1DC001u, 27015, CSteamID( 0x0140000100000001ULL ) );

		for ( int i = 0; i < 100 && g_chatLeftCount == 0; ++i )
		{
			SteamAPI_RunCallbacks();
			usleep( 50000 );
		}
		if ( g_chatLeftCount < 1 || SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID) != 1 ) return 12;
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
		for ( int attempt = 0; attempt < 40 && g_matchCount <= 0; ++attempt )
		{
			g_matchCount = -1;
			SteamMatchmaking()->AddRequestLobbyListStringFilter( "Game:mode", "coop", k_ELobbyComparisonEqual );
			SteamMatchmaking()->AddRequestLobbyListFilterSlotsAvailable( 1 );
			SteamAPICall_t hList = SteamMatchmaking()->RequestLobbyList();
			c.m_crList.Set( hList, &c, &CClientListener::OnLobbyList );
			SteamAPI_RunCallbacks();
			if ( g_matchCount <= 0 ) usleep( 100000 );
		}
		if ( g_matchCount != 1 ) return 20;
		CSteamID lid = SteamMatchmaking()->GetLobbyByIndex( 0 );
		const char *camp = SteamMatchmaking()->GetLobbyData( lid, "Game:campaign" );
		const char *net = SteamMatchmaking()->GetLobbyData( lid, "System:network" );
		if ( strcmp( camp, "L4D2C1" ) != 0 || strcmp( net, "LIVE" ) != 0 ) return 21;
		printf( "[client] discovered lobby=%llu camp=%s net=%s limit=%d\n",
			(unsigned long long)lid.ConvertToUint64(), camp, net,
			SteamMatchmaking()->GetLobbyMemberLimit( lid ) );
		fflush( stdout );

		c.m_cbEnter.Register( &c, &CClientListener::OnLobbyEnter );
		SteamMatchmaking()->JoinLobby( lid );
		SteamAPI_RunCallbacks();
		if ( !g_entered || g_enterResp != k_EChatRoomEnterResponseSuccess ||
			 SteamMatchmaking()->GetNumLobbyMembers( lid ) != 2 ) return 22;
		const unsigned char req[] = { 0x01, 0x00, 'J', 'O', 'I', 'N', 0xFF };
		SteamMatchmaking()->SendLobbyChatMsg( lid, req, sizeof(req) );

		for ( int i = 0; i < 100 && ( !g_gsCreated || g_chatMsgCount < 2 ); ++i )
		{
			SteamAPI_RunCallbacks();
			usleep( 50000 );
		}
		uint32 ip = 0; uint16 port = 0; CSteamID gsid;
		bool gotGS = SteamMatchmaking()->GetLobbyGameServer( lid, &ip, &port, &gsid );
		if ( !g_gsCreated || !gotGS || ip != 0xAC1DC001u || port != 27015 ) return 23;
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
    exe = BUILD_DIR / "test_mm"
    cpp.write_text(CPP_SRC)

    r = subprocess.run(
        [
            "g++", "-m32", "-O2", "-std=gnu++98", "-fpermissive", "-fno-exceptions",
            "-DLINUX=1", "-DPOSIX=1", "-DGNUC=1",
            f"-I{PUB_INC}", str(cpp),
            f"-L{STEAM_DIR}", "-lsteam_api", f"-Wl,-rpath,{STEAM_DIR}",
            "-lpthread", "-ldl", "-o", str(exe),
        ],
        capture_output=True, text=True,
    )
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

    ph = subprocess.Popen([str(exe), "host"], env=env_h, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    pc = subprocess.Popen([str(exe), "client"], env=env_c, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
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
    print("ALL TWO-PROCESS LINUX OFFLINE MATCHMAKING LOBBY TESTS PASSED")


if __name__ == "__main__":
    main()
