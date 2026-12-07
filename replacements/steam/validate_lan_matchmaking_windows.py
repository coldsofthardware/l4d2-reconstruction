#!/usr/bin/env python3
"""Win32 + Cross-OS (Windows <-> WSL2 Linux) validation harness for Phase 1 LAN
ISteamMatchmaking009 (UDP TTL=1 discovery + host-authoritative TCP state sync).

Tests:
  1. Windows-only `lan_only` ABI (two Win32 processes, zero lobby files):
     CreateLobby, SetLobbyData, filtered RequestLobbyList, pre-join GetLobbyData,
     JoinLobby, LobbyChatUpdate_t(Entered), SetLobbyMemberData, live SetLobbyData,
     bidirectional binary SendLobbyChatMsg with edge bytes (0x00,0x0A,0x0D,0x7F,0x80,0xFE,0xFF),
     SetLobbyGameServer -> LobbyGameCreated_t, LeaveLobby -> LobbyChatUpdate_t(Left).
  2. Windows-only legacy `file_only` ABI regression (shared L4D2_STEAM_LOBBIES_DIR, 0 leftover files).
  3. Cross-OS ABI (Windows Host 172.29.192.1 <-> WSL2 Linux Client 172.29.192.82)
     with `lan_only`, zero shared lobby files, and raw AF_PACKET capture on WSL2 `eth0`.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SRC_ROOT = Path(r"C:\Users\Administrator\repos\left-4-dead-2")
PUB_INC = SRC_ROOT / "public"
VCVARS = Path(r"C:\Program Files (x86)\Microsoft Visual Studio 10.0\VC\bin\vcvars32.bat")
WIN_STEAM_DIR = Path(os.environ.get("WIN_STEAM_DIR", str(Path(tempfile.gettempdir()) / "l4d2-win-steam-lan")))
WORK_DIR = Path(tempfile.gettempdir()) / "l4d2-win-lan-mm-abi"

CPP_SRC = r"""
#define WIN32_LEAN_AND_MEAN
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
static int g_dataUpdateCount = 0;
static int g_chatMsgCount = 0;
static unsigned char g_lastChatData[512];
static int g_lastChatLen = 0;
static uint64 g_lastChatSender = 0;
static bool g_gsCreated = false;
static uint32 g_gsIP = 0;
static uint16 g_gsPort = 0;
static uint64 g_gsID = 0;

static const unsigned char k_ClientBinMsg[] = {
	0x01, 0x00, 0x0A, 0x0D, 'K', 'V', 0x00, 0x7F, 0x80, 0xFE, 0xFF, 'E', 'N', 'D'
};
static const unsigned char k_HostBinMsg[] = {
	0x02, 0xFF, 0x00, 0x0D, 0x0A, 'S', 'T', 'A', 'R', 'T', 0x00, 0x80, 0xFE
};

class CHostListener
{
public:
	CCallResult<CHostListener, LobbyCreated_t> m_crCreated;
	STEAM_CALLBACK_MANUAL( CHostListener, OnLobbyEnter, LobbyEnter_t, m_cbEnter );
	STEAM_CALLBACK_MANUAL( CHostListener, OnChatUpdate, LobbyChatUpdate_t, m_cbChatUpdate );
	STEAM_CALLBACK_MANUAL( CHostListener, OnDataUpdate, LobbyDataUpdate_t, m_cbDataUpdate );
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
		m_cbDataUpdate.Register( this, &CHostListener::OnDataUpdate );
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
void CHostListener::OnDataUpdate( LobbyDataUpdate_t *p )
{
	if ( p->m_bSuccess ) g_dataUpdateCount++;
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
	STEAM_CALLBACK_MANUAL( CClientListener, OnDataUpdate, LobbyDataUpdate_t, m_cbDataUpdate );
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
	g_enterResp = p->m_EChatRoomEnterResponse;
	m_cbDataUpdate.Register( this, &CClientListener::OnDataUpdate );
	m_cbChatMsg.Register( this, &CClientListener::OnChatMsg );
	m_cbGameCreated.Register( this, &CClientListener::OnGameCreated );
}
void CClientListener::OnDataUpdate( LobbyDataUpdate_t *p )
{
	if ( p->m_bSuccess ) g_dataUpdateCount++;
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
	g_gsID = p->m_ulSteamIDGameServer;
}

int main( int argc, char **argv )
{
	if ( argc < 2 ) return 2;
	if ( !SteamAPI_Init() ) { fprintf( stderr, "SteamAPI_Init failed\n" ); return 3; }

	if ( strcmp( argv[1], "host" ) == 0 )
	{
		CHostListener h;
		SteamAPICall_t call = SteamMatchmaking()->CreateLobby( k_ELobbyTypePublic, 4 );
		h.m_crCreated.Set( call, &h, &CHostListener::OnLobbyCreated );
		SteamAPI_RunCallbacks();
		if ( !g_created || !g_entered || g_enterResp != k_EChatRoomEnterResponseSuccess ) return 10;

		SteamMatchmaking()->SetLobbyData( g_lobbyID, "Game:mode", "coop" );
		SteamMatchmaking()->SetLobbyData( g_lobbyID, "Game:campaign", "L4D2C1" );
		SteamMatchmaking()->SetLobbyData( g_lobbyID, "System:network", "LAN" );
		printf( "[host] created lobby=%llu owner=%llu members=%d\n",
			(unsigned long long)g_lobbyID,
			(unsigned long long)SteamMatchmaking()->GetLobbyOwner(g_lobbyID).ConvertToUint64(),
			SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID) );
		fflush( stdout );

		for ( int i = 0; i < 300 && ( g_chatEnteredCount == 0 || g_chatMsgCount == 0 ); ++i )
		{
			SteamAPI_RunCallbacks();
			Sleep( 25 );
		}
		if ( g_chatEnteredCount < 1 || g_chatMsgCount < 1 ) return 11;
		if ( g_lastChatLen != (int)sizeof(k_ClientBinMsg) ||
			 memcmp( g_lastChatData, k_ClientBinMsg, sizeof(k_ClientBinMsg) ) != 0 )
			return 12;

		const char *mready = SteamMatchmaking()->GetLobbyMemberData( g_lobbyID, CSteamID( g_lastChangedUser ), "ready" );
		printf( "[host] client joined=%llu members=%d memberReady=%s recvBinLen=%d exact=1\n",
			(unsigned long long)g_lastChangedUser,
			SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID),
			mready ? mready : "",
			g_lastChatLen );
		fflush( stdout );

		SteamMatchmaking()->SetLobbyData( g_lobbyID, "Game:state", "launching" );
		SteamMatchmaking()->SendLobbyChatMsg( g_lobbyID, k_HostBinMsg, sizeof(k_HostBinMsg) );
		SteamMatchmaking()->SetLobbyGameServer( g_lobbyID, 0x0AC80101u, 27015, CSteamID( 0x0140000100000001ULL ) );

		for ( int i = 0; i < 300 && g_chatLeftCount == 0; ++i )
		{
			SteamAPI_RunCallbacks();
			Sleep( 25 );
		}
		if ( g_chatLeftCount < 1 || SteamMatchmaking()->GetNumLobbyMembers(g_lobbyID) != 1 ) return 13;
		SteamMatchmaking()->LeaveLobby( g_lobbyID );
		printf( "[host] client left cleanly, membersAfterLeave=1, lobby closed\n" );
		fflush( stdout );
		SteamAPI_Shutdown();
		return 0;
	}
	else if ( strcmp( argv[1], "client" ) == 0 )
	{
		CClientListener c;
		Sleep( 250 );

		SteamMatchmaking()->AddRequestLobbyListStringFilter( "Game:mode", "coop", k_ELobbyComparisonEqual );
		SteamMatchmaking()->AddRequestLobbyListFilterSlotsAvailable( 1 );
		SteamAPICall_t hList = SteamMatchmaking()->RequestLobbyList();
		c.m_crList.Set( hList, &c, &CClientListener::OnLobbyList );
		for ( int i = 0; i < 160 && g_matchCount < 0; ++i )
		{
			SteamAPI_RunCallbacks();
			Sleep( 25 );
		}
		if ( g_matchCount != 1 ) { fprintf( stderr, "[client] matchCount=%d\n", g_matchCount ); return 20; }

		CSteamID lid = SteamMatchmaking()->GetLobbyByIndex( 0 );
		const char *camp = SteamMatchmaking()->GetLobbyData( lid, "Game:campaign" );
		const char *net = SteamMatchmaking()->GetLobbyData( lid, "System:network" );
		if ( strcmp( camp, "L4D2C1" ) != 0 || strcmp( net, "LAN" ) != 0 ) return 21;
		printf( "[client] discovered lobby=%llu camp=%s net=%s limit=%d\n",
			(unsigned long long)lid.ConvertToUint64(), camp, net,
			SteamMatchmaking()->GetLobbyMemberLimit( lid ) );
		fflush( stdout );

		c.m_cbEnter.Register( &c, &CClientListener::OnLobbyEnter );
		SteamMatchmaking()->JoinLobby( lid );
		for ( int i = 0; i < 160 && !g_entered; ++i )
		{
			SteamAPI_RunCallbacks();
			Sleep( 25 );
		}
		if ( !g_entered || g_enterResp != k_EChatRoomEnterResponseSuccess ||
			 SteamMatchmaking()->GetNumLobbyMembers( lid ) != 2 ) return 22;

		SteamMatchmaking()->SetLobbyMemberData( lid, "ready", "1" );
		SteamMatchmaking()->SendLobbyChatMsg( lid, k_ClientBinMsg, sizeof(k_ClientBinMsg) );

		for ( int i = 0; i < 200 && ( !g_gsCreated || g_chatMsgCount < 2 ); ++i )
		{
			SteamAPI_RunCallbacks();
			Sleep( 25 );
		}
		if ( !g_gsCreated ) return 23;
		if ( g_lastChatLen != (int)sizeof(k_HostBinMsg) ||
			 memcmp( g_lastChatData, k_HostBinMsg, sizeof(k_HostBinMsg) ) != 0 )
			return 24;
		const char *st = SteamMatchmaking()->GetLobbyData( lid, "Game:state" );
		if ( strcmp( st, "launching" ) != 0 ) return 25;

		uint32 ip = 0; uint16 port = 0; CSteamID gsid;
		bool gotGS = SteamMatchmaking()->GetLobbyGameServer( lid, &ip, &port, &gsid );
		if ( !gotGS || ip != 0x0AC80101u || port != 27015 ) return 26;

		printf( "[client] joined members=%d state=%s recvHostBinLen=%d exact=1 gs=%08X:%u\n",
			SteamMatchmaking()->GetNumLobbyMembers( lid ), st, g_lastChatLen, ip, (unsigned int)port );
		fflush( stdout );

		SteamMatchmaking()->LeaveLobby( lid );
		Sleep( 150 );
		SteamAPI_Shutdown();
		return 0;
	}
	return 4;
}
"""


def compile_win32_exe() -> Path:
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True)
    src = WORK_DIR / "win_lan_mm_test.cpp"
    exe = WORK_DIR / "win_lan_mm_test.exe"
    src.write_text(CPP_SRC)
    shutil.copy2(WIN_STEAM_DIR / "steam_api.dll", WORK_DIR / "steam_api.dll")
    lib = WIN_STEAM_DIR / "steam_api.lib"
    bat = WORK_DIR / "build.bat"
    bat.write_text(
        f'@echo off\r\n'
        f'call "{VCVARS}" >nul 2>&1\r\n'
        f'cl /nologo /O2 /MT /EHsc /I"{PUB_INC}" /I"{PUB_INC}\\steam" "{src}" "{lib}" /Fe"{exe}"\r\n'
    )
    r = subprocess.run(["cmd", "/c", str(bat)], cwd=str(WORK_DIR), capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        raise RuntimeError(f"Win32 compile failed rc={r.returncode}")
    return exe


def run_win_pair(exe: Path, mode: str, label: str) -> None:
    print(f"\n=== {label} (mode={mode}) ===")
    if mode == "lan_only":
        h_dir = WORK_DIR / f"{label}_host_empty"
        c_dir = WORK_DIR / f"{label}_client_empty"
    else:
        h_dir = c_dir = WORK_DIR / f"{label}_shared_lobbies"
        h_dir.mkdir(parents=True, exist_ok=True)

    h_env = dict(os.environ)
    h_env.update({
        "L4D2_LAN_MM_MODE": mode,
        "L4D2_STEAM_LOBBIES_DIR": str(h_dir),
        "L4D2_STEAM_ID": "76561198000000201",
        "L4D2_STEAM_NAME": "WinLanHost",
    })
    c_env = dict(os.environ)
    c_env.update({
        "L4D2_LAN_MM_MODE": mode,
        "L4D2_STEAM_LOBBIES_DIR": str(c_dir),
        "L4D2_STEAM_ID": "76561198000000202",
        "L4D2_STEAM_NAME": "WinLanClient",
    })
    if mode == "lan_only":
        h_env["L4D2_LAN_BIND_IP"] = "172.29.192.1"
        c_env["L4D2_LAN_BIND_IP"] = "172.29.192.1"
        c_env["L4D2_LAN_BROADCAST_IP"] = "172.29.207.255"

    host = subprocess.Popen([str(exe), "host"], cwd=str(WORK_DIR), env=h_env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    client = subprocess.Popen([str(exe), "client"], cwd=str(WORK_DIR), env=c_env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    h_out, h_err = host.communicate(timeout=25)
    c_out, c_err = client.communicate(timeout=25)
    print(h_out.strip())
    if h_err.strip():
        print("HOST ERR:", h_err.strip())
    print(c_out.strip())
    if c_err.strip():
        print("CLIENT ERR:", c_err.strip())

    h_files = list(h_dir.glob("lobby_*")) if h_dir.exists() else []
    c_files = list(c_dir.glob("lobby_*")) if c_dir.exists() else []
    print(f"[{label}] remaining_lobby_files: host={len(h_files)} client={len(c_files)}")
    assert host.returncode == 0 and client.returncode == 0, f"{label} failed: host={host.returncode} client={client.returncode}"
    assert len(h_files) == 0 and len(c_files) == 0, f"{label} left lobby files behind!"


def run_cross_os_win_host_wsl_client(exe: Path) -> None:
    print("\n=== CROSS-OS ABI: Windows Host (172.29.192.1) <-> WSL2 Linux Client (172.29.192.82) ===")
    linux_bin = "/var/tmp/l4d2-lan-netns-test/lan_mm_test"
    sniffer_py = "/var/tmp/l4d2-lan-netns-test/sniffer.py"
    pcap_out = "/var/tmp/l4d2-crossos-abi.pcap"
    sum_out = "/var/tmp/l4d2-crossos-abi-summary.txt"

    # Ensure WSL2 client binary exists (built from Phase 1 Linux validation)
    chk = subprocess.run(["wsl", "test", "-x", linux_bin])
    if chk.returncode != 0:
        raise RuntimeError(f"Missing Linux client test binary at {linux_bin}")

    h_dir = WORK_DIR / "crossos_host_empty"
    h_env = dict(os.environ)
    h_env.update({
        "L4D2_LAN_MM_MODE": "lan_only",
        "L4D2_LAN_BIND_IP": "172.29.192.1",
        "L4D2_STEAM_LOBBIES_DIR": str(h_dir),
        "L4D2_STEAM_ID": "76561198000000301",
        "L4D2_STEAM_NAME": "WinCrossHost",
    })

    # Start AF_PACKET sniffer on WSL2 eth0
    sniffer = subprocess.Popen(
        ["wsl", "python3", sniffer_py, "eth0", pcap_out, sum_out],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    time.sleep(0.5)
    try:
        host = subprocess.Popen([str(exe), "host"], cwd=str(WORK_DIR), env=h_env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(0.3)
        wsl_cmd = (
            "L4D2_LAN_MM_MODE=lan_only "
            "L4D2_LAN_BIND_IP=172.29.192.82 "
            "L4D2_LAN_BROADCAST_IP=172.29.207.255 "
            "L4D2_STEAM_LOBBIES_DIR=/var/tmp/l4d2-crossos-client-empty "
            "L4D2_STEAM_ID=76561198000000302 "
            "L4D2_STEAM_NAME=LinuxCrossClient "
            "LD_LIBRARY_PATH=/var/tmp/l4d2-linux-steam "
            f"{linux_bin} client"
        )
        client = subprocess.Popen(["wsl", "bash", "-c", wsl_cmd],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

        h_out, h_err = host.communicate(timeout=25)
        c_out, c_err = client.communicate(timeout=25)
    finally:
        subprocess.run(["wsl", "pkill", "-TERM", "-f", sniffer_py], check=False)
        try:
            sniffer.wait(timeout=5)
        except Exception:
            sniffer.kill()

    print(h_out.strip())
    if h_err.strip():
        print("WIN HOST ERR:", h_err.strip())
    print(c_out.strip())
    if c_err.strip():
        print("WSL CLIENT ERR:", c_err.strip())

    h_files = list(h_dir.glob("lobby_*")) if h_dir.exists() else []
    print(f"[cross-os] win_host_lobby_files={len(h_files)}")
    pcap_sum = subprocess.run(["wsl", "cat", sum_out], capture_output=True, text=True).stdout
    print("[cross-os eth0 pcap summary]")
    print(pcap_sum.strip())

    assert host.returncode == 0 and client.returncode == 0, f"Cross-OS ABI failed: win_host={host.returncode} wsl_client={client.returncode}"
    assert len(h_files) == 0
    assert "udp_queries=0" not in pcap_sum and "udp_offers=0" not in pcap_sum and "tcp_l4tc_frames=0" not in pcap_sum


def main():
    exe = compile_win32_exe()
    run_win_pair(exe, "lan_only", "win_lan_only_abi")
    run_win_pair(exe, "file_only", "win_file_only_regression")
    run_cross_os_win_host_wsl_client(exe)
    print("\nALL WINDOWS LAN-ONLY, FILE-ONLY REGRESSION, AND CROSS-OS (WIN <-> WSL2) ABI TESTS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
