#!/usr/bin/env python3
"""Isolated Linux network-namespace + veth + raw packet-capture validation for
cross-machine LAN ISteamMatchmaking009 (L4D2_LAN_MM_MODE=lan_only).

Creates two isolated Linux network namespaces:
  - l4d2_lan_h (10.200.1.1/24 on veth_l4h) -> Host process
  - l4d2_lan_c (10.200.1.2/24 on veth_l4c) -> Client process

Proves:
  1. Zero shared lobby files (distinct nonexistent L4D2_STEAM_LOBBIES_DIR + lan_only).
  2. Full ISteamMatchmaking009 ABI lifecycle across distinct IPv4 namespaces:
     CreateLobby, SetLobbyData, RequestLobbyList (UDP TTL=1 broadcast), GetLobbyData
     pre-join, JoinLobby (TCP), LobbyChatUpdate_t(Entered), SetLobbyMemberData,
     SetLobbyData live update, bidirectional binary SendLobbyChatMsg with edge bytes
     (0x00, 0x0A, 0x0D, 0x7F, 0x80, 0xFE, 0xFF), SetLobbyGameServer -> LobbyGameCreated_t,
     LeaveLobby -> LobbyChatUpdate_t(Left).
  3. Live AF_PACKET raw Ethernet/IPv4/UDP/TCP packet capture on veth_l4h proving
     on-the-wire L4D2_LAN_QUERY (TTL=1), L4D2_LAN_OFFER (TTL=1), and L4TC TCP frames.
"""
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

PUB_INC = "/mnt/c/Users/Administrator/repos/left-4-dead-2/public"
STEAM_DIR = Path("/var/tmp/l4d2-linux-steam")
BUILD_DIR = Path("/var/tmp/l4d2-lan-netns-test")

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

		// Wait for client join + member data + binary chat message
		for ( int i = 0; i < 200 && ( g_chatEnteredCount == 0 || g_chatMsgCount == 0 ); ++i )
		{
			SteamAPI_RunCallbacks();
			usleep( 25000 );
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

		// Live metadata update + binary reply + game-server binding
		SteamMatchmaking()->SetLobbyData( g_lobbyID, "Game:state", "launching" );
		SteamMatchmaking()->SendLobbyChatMsg( g_lobbyID, k_HostBinMsg, sizeof(k_HostBinMsg) );
		SteamMatchmaking()->SetLobbyGameServer( g_lobbyID, 0x0AC80101u, 27015, CSteamID( 0x0140000100000001ULL ) );

		// Wait for client leave
		for ( int i = 0; i < 200 && g_chatLeftCount == 0; ++i )
		{
			SteamAPI_RunCallbacks();
			usleep( 25000 );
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
		// Give host 150ms to bind UDP 27045
		usleep( 150000 );

		SteamMatchmaking()->AddRequestLobbyListStringFilter( "Game:mode", "coop", k_ELobbyComparisonEqual );
		SteamMatchmaking()->AddRequestLobbyListFilterSlotsAvailable( 1 );
		SteamAPICall_t hList = SteamMatchmaking()->RequestLobbyList();
		c.m_crList.Set( hList, &c, &CClientListener::OnLobbyList );
		for ( int i = 0; i < 120 && g_matchCount < 0; ++i )
		{
			SteamAPI_RunCallbacks();
			usleep( 25000 );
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
		for ( int i = 0; i < 120 && !g_entered; ++i )
		{
			SteamAPI_RunCallbacks();
			usleep( 25000 );
		}
		if ( !g_entered || g_enterResp != k_EChatRoomEnterResponseSuccess ||
			 SteamMatchmaking()->GetNumLobbyMembers( lid ) != 2 ) return 22;

		SteamMatchmaking()->SetLobbyMemberData( lid, "ready", "1" );
		SteamMatchmaking()->SendLobbyChatMsg( lid, k_ClientBinMsg, sizeof(k_ClientBinMsg) );

		// Wait for host live metadata update + host binary reply + LobbyGameCreated_t
		for ( int i = 0; i < 200 && ( !g_gsCreated || g_chatMsgCount < 2 ); ++i )
		{
			SteamAPI_RunCallbacks();
			usleep( 25000 );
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
		usleep( 100000 );
		SteamAPI_Shutdown();
		return 0;
	}
	return 4;
}
"""

SNIFFER_PY = r"""
import socket, struct, sys, time, signal

iface = sys.argv[1]
pcap_path = sys.argv[2]
summary_path = sys.argv[3]

stop = False
def on_sig(s, f):
    global stop
    stop = True
signal.signal(signal.SIGTERM, on_sig)
signal.signal(signal.SIGINT, on_sig)

sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
sock.bind((iface, 0))
sock.settimeout(0.1)

pkts = []
udp_queries = []
udp_offers = []
tcp_frames = []

while not stop:
    try:
        raw, addr = sock.recvfrom(65535)
    except socket.timeout:
        continue
    except OSError:
        break
    ts = time.time()
    pkts.append((ts, raw))
    if len(raw) < 34:
        continue
    eth_type = struct.unpack("!H", raw[12:14])[0]
    if eth_type != 0x0800:
        continue
    ihl = (raw[14] & 0x0F) * 4
    ttl = raw[22]
    proto = raw[23]
    src_ip = socket.inet_ntoa(raw[26:30])
    dst_ip = socket.inet_ntoa(raw[30:34])
    l4 = raw[14 + ihl:]
    if proto == 17 and len(l4) >= 12:
        sport, dport, ulen = struct.unpack("!HHH", l4[:6])
        pay = l4[8:]
        if len(pay) >= 4:
            magic = struct.unpack("<I", pay[:4])[0]
            if magic == 0x4C345155:
                udp_queries.append((src_ip, sport, dst_ip, dport, ttl, len(pay)))
            elif magic == 0x4C344F46:
                udp_offers.append((src_ip, sport, dst_ip, dport, ttl, len(pay)))
    elif proto == 6 and len(l4) >= 20:
        sport, dport = struct.unpack("!HH", l4[:4])
        doff = ((l4[12] >> 4) & 0x0F) * 4
        pay = l4[doff:]
        pos = 0
        while pos + 10 <= len(pay):
            magic, mtype, plen = struct.unpack("<IHI", pay[pos:pos+10])
            if magic != 0x4C345443:
                break
            tcp_frames.append((src_ip, sport, dst_ip, dport, mtype, plen))
            pos += 10 + plen

# Write standard libpcap file
with open(pcap_path, "wb") as f:
    f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
    for ts, raw in pkts:
        sec = int(ts)
        usec = int((ts - sec) * 1000000)
        f.write(struct.pack("<IIII", sec, usec, len(raw), len(raw)))
        f.write(raw)

with open(summary_path, "w") as f:
    f.write(f"total_packets={len(pkts)}\n")
    f.write(f"udp_queries={len(udp_queries)}\n")
    for q in udp_queries:
        f.write(f"  QUERY {q[0]}:{q[1]} -> {q[2]}:{q[3]} ttl={q[4]} len={q[5]}\n")
    f.write(f"udp_offers={len(udp_offers)}\n")
    for o in udp_offers:
        f.write(f"  OFFER {o[0]}:{o[1]} -> {o[2]}:{o[3]} ttl={o[4]} len={o[5]}\n")
    f.write(f"tcp_l4tc_frames={len(tcp_frames)}\n")
    for t in tcp_frames:
        f.write(f"  L4TC {t[0]}:{t[1]} -> {t[2]}:{t[3]} type={t[4]} plen={t[5]}\n")
"""


def run(cmd, check=True):
    return subprocess.run(cmd, check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def cleanup_netns():
    for ns in ("l4d2_lan_h", "l4d2_lan_c"):
        run(["ip", "netns", "del", ns], check=False)
    run(["ip", "link", "del", "veth_l4h"], check=False)


def main():
    if os.geteuid() != 0:
        print("ERROR: must run as root for ip netns + AF_PACKET capture", file=sys.stderr)
        return 1

    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    BUILD_DIR.mkdir(parents=True)

    src_path = BUILD_DIR / "lan_mm_test.cpp"
    bin_path = BUILD_DIR / "lan_mm_test"
    sniffer_path = BUILD_DIR / "sniffer.py"
    pcap_path = BUILD_DIR / "capture.pcap"
    summary_path = BUILD_DIR / "capture_summary.txt"
    host_lobbies_dir = BUILD_DIR / "host_lobbies_must_stay_empty"
    client_lobbies_dir = BUILD_DIR / "client_lobbies_must_stay_empty"

    src_path.write_text(CPP_SRC)
    sniffer_path.write_text(SNIFFER_PY)

    subprocess.run([
        "g++", "-m32", "-O2", "-std=gnu++98", "-fpermissive",
        "-DLINUX=1", "-DPOSIX=1", "-DGNUC=1",
        f"-I{PUB_INC}", f"-I{PUB_INC}/steam",
        str(src_path),
        f"-L{STEAM_DIR}", "-lsteam_api", f"-Wl,-rpath,{STEAM_DIR}",
        "-o", str(bin_path),
    ], check=True)

    cleanup_netns()
    sniffer = None
    try:
        # Build isolated network namespaces connected by veth pair
        run(["ip", "netns", "add", "l4d2_lan_h"])
        run(["ip", "netns", "add", "l4d2_lan_c"])
        run(["ip", "link", "add", "veth_l4h", "type", "veth", "peer", "name", "veth_l4c"])
        run(["ip", "link", "set", "veth_l4h", "netns", "l4d2_lan_h"])
        run(["ip", "link", "set", "veth_l4c", "netns", "l4d2_lan_c"])
        run(["ip", "netns", "exec", "l4d2_lan_h", "ip", "link", "set", "lo", "up"])
        run(["ip", "netns", "exec", "l4d2_lan_c", "ip", "link", "set", "lo", "up"])
        run(["ip", "netns", "exec", "l4d2_lan_h", "ip", "addr", "add", "10.200.1.1/24", "brd", "10.200.1.255", "dev", "veth_l4h"])
        run(["ip", "netns", "exec", "l4d2_lan_c", "ip", "addr", "add", "10.200.1.2/24", "brd", "10.200.1.255", "dev", "veth_l4c"])
        run(["ip", "netns", "exec", "l4d2_lan_h", "ip", "link", "set", "veth_l4h", "up"])
        run(["ip", "netns", "exec", "l4d2_lan_c", "ip", "link", "set", "veth_l4c", "up"])

        # Start raw packet capture on veth_l4h
        sniffer = subprocess.Popen(
            ["ip", "netns", "exec", "l4d2_lan_h", "python3", str(sniffer_path), "veth_l4h", str(pcap_path), str(summary_path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        time.sleep(0.25)

        host_env = dict(os.environ)
        host_env.update({
            "L4D2_LAN_MM_MODE": "lan_only",
            "L4D2_LAN_BIND_IP": "10.200.1.1",
            "L4D2_STEAM_LOBBIES_DIR": str(host_lobbies_dir),
            "L4D2_STEAM_ID": "76561198000000101",
            "L4D2_STEAM_NAME": "NetnsHost",
            "LD_LIBRARY_PATH": str(STEAM_DIR),
        })
        client_env = dict(os.environ)
        client_env.update({
            "L4D2_LAN_MM_MODE": "lan_only",
            "L4D2_LAN_BIND_IP": "10.200.1.2",
            "L4D2_STEAM_LOBBIES_DIR": str(client_lobbies_dir),
            "L4D2_STEAM_ID": "76561198000000102",
            "L4D2_STEAM_NAME": "NetnsClient",
            "LD_LIBRARY_PATH": str(STEAM_DIR),
        })

        host = subprocess.Popen(
            ["ip", "netns", "exec", "l4d2_lan_h", str(bin_path), "host"],
            env=host_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        client = subprocess.Popen(
            ["ip", "netns", "exec", "l4d2_lan_c", str(bin_path), "client"],
            env=client_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

        h_out, h_err = host.communicate(timeout=20)
        c_out, c_err = client.communicate(timeout=20)

        sniffer.terminate()
        sniffer.wait(timeout=5)
        sniffer = None

        print(h_out.strip())
        if h_err.strip():
            print("HOST STDERR:", h_err.strip())
        print(c_out.strip())
        if c_err.strip():
            print("CLIENT STDERR:", c_err.strip())

        host_files = list(host_lobbies_dir.glob("*")) if host_lobbies_dir.exists() else []
        client_files = list(client_lobbies_dir.glob("*")) if client_lobbies_dir.exists() else []
        print(f"[files] host_lobby_files={len(host_files)} client_lobby_files={len(client_files)}")

        summary = summary_path.read_text() if summary_path.exists() else ""
        print("[pcap summary]")
        print(summary.strip())

        if host.returncode != 0 or client.returncode != 0:
            print(f"FAILED: host_rc={host.returncode} client_rc={client.returncode}")
            return 1
        if len(host_files) != 0 or len(client_files) != 0:
            print("FAILED: lobby files were created in lan_only mode!")
            return 1
        if "udp_queries=0" in summary or "udp_offers=0" in summary or "tcp_l4tc_frames=0" in summary:
            print("FAILED: missing expected LAN discovery/TCP frames in packet capture!")
            return 1

        print("ALL ISOLATED-NETNS LAN-ONLY MATCHMAKING + PACKET-CAPTURE TESTS PASSED")
        return 0
    finally:
        if sniffer is not None:
            sniffer.terminate()
            sniffer.wait(timeout=3)
        cleanup_netns()


if __name__ == "__main__":
    sys.exit(main())
