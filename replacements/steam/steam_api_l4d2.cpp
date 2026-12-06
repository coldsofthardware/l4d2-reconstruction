// Offline Steamworks replacement DLL for Left 4 Dead 2 (Windows, MSVC 2010).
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
{
	const char *env = getenv( "L4D2_STEAM_ID" );
	if ( env && env[0] )
	{
		unsigned __int64 v = _strtoui64( env, NULL, 10 );
		if ( v != 0 )
			return CSteamID( (uint64)v );
	}
	return CSteamID( (uint64)0x0110000100000001ULL );
}

static const char *GetLocalPersonaName()
{
	const char *env = getenv( "L4D2_PLAYER_NAME" );
	return ( env && env[0] ) ? env : "Survivor";
}

class CSteamClientOffline;
class CSteamUserOffline;
class CSteamFriendsOffline;
class CSteamUtilsOffline;
class CSteamAppsOffline;
class CSteamMatchmakingOffline;
class CSteamMatchmakingServersOffline;
class CSteamUserStatsOffline;
class CSteamNetworkingOffline;
class CSteamRemoteStorageOffline;
class CSteamGameCoordinatorOffline;
class CSteamHTTPOffline;
class CSteamScreenshotsOffline;
class CSteamGameServerOffline;
class CSteamGameServerStatsOffline;
class CSteamUnifiedMessagesOffline;
class CSteamContentServerOffline;

extern CSteamClientOffline g_SteamClient;
extern CSteamUserOffline g_SteamUser;
extern CSteamFriendsOffline g_SteamFriends;
extern CSteamUtilsOffline g_SteamUtils;
extern CSteamAppsOffline g_SteamApps;
extern CSteamMatchmakingOffline g_SteamMatchmaking;
extern CSteamMatchmakingServersOffline g_SteamMatchmakingServers;
extern CSteamUserStatsOffline g_SteamUserStats;
extern CSteamNetworkingOffline g_SteamNetworking;
extern CSteamRemoteStorageOffline g_SteamRemoteStorage;
extern CSteamGameCoordinatorOffline g_SteamGameCoordinator;
extern CSteamHTTPOffline g_SteamHTTP;
extern CSteamScreenshotsOffline g_SteamScreenshots;
extern CSteamGameServerOffline g_SteamGameServer;
extern CSteamGameServerStatsOffline g_SteamGameServerStats;
extern CSteamUnifiedMessagesOffline g_SteamUnifiedMessages;
extern CSteamContentServerOffline g_SteamContentServer;

static void *LookupGenericInterface( const char *pchVersion );

class CSteamUserOffline : public ISteamUser
{
public:
	virtual HSteamUser GetHSteamUser(  ) { return 1; }
	virtual bool BLoggedOn(  ) { return true; }
	virtual CSteamID GetSteamID(  ) { return GetLocalSteamID(); }
	virtual int InitiateGameConnection( void *pAuthBlob, int cbMaxAuthBlob, CSteamID steamIDGameServer, uint32 unIPServer, uint16 usPortServer, bool bSecure ) { return 0; }
	virtual void TerminateGameConnection( uint32 unIPServer, uint16 usPortServer ) {  }
	virtual void TrackAppUsageEvent( CGameID gameID, int eAppUsageEvent, const char *pchExtraInfo ) {  }
	virtual bool GetUserDataFolder( char *pchBuffer, int cubBuffer ) { if ( pchBuffer && cubBuffer > 0 ) { strncpy( pchBuffer, ".", cubBuffer ); pchBuffer[cubBuffer - 1] = 0; return true; } return false; }
	virtual void StartVoiceRecording(  ) {  }
	virtual void StopVoiceRecording(  ) {  }
	virtual EVoiceResult GetAvailableVoice( uint32 *pcbCompressed, uint32 *pcbUncompressed, uint32 nUncompressedVoiceDesiredSampleRate ) { return (EVoiceResult)0; }
	virtual EVoiceResult GetVoice( bool bWantCompressed, void *pDestBuffer, uint32 cbDestBufferSize, uint32 *nBytesWritten, bool bWantUncompressed, void *pUncompressedDestBuffer, uint32 cbUncompressedDestBufferSize, uint32 *nUncompressBytesWritten, uint32 nUncompressedVoiceDesiredSampleRate ) { return (EVoiceResult)0; }
	virtual EVoiceResult DecompressVoice( const void *pCompressed, uint32 cbCompressed, void *pDestBuffer, uint32 cbDestBufferSize, uint32 *nBytesWritten, uint32 nDesiredSampleRate ) { return (EVoiceResult)0; }
	virtual uint32 GetVoiceOptimalSampleRate(  ) { return 0; }
	virtual HAuthTicket GetAuthSessionTicket( void *pTicket, int cbMaxTicket, uint32 *pcbTicket ) { return 0; }
	virtual EBeginAuthSessionResult BeginAuthSession( const void *pAuthTicket, int cbAuthTicket, CSteamID steamID ) { return (EBeginAuthSessionResult)0; }
	virtual void EndAuthSession( CSteamID steamID ) {  }
	virtual void CancelAuthTicket( HAuthTicket hAuthTicket ) {  }
	virtual EUserHasLicenseForAppResult UserHasLicenseForApp( CSteamID steamID, AppId_t appID ) { return k_EUserHasLicenseResultHasLicense; }
	virtual bool BIsBehindNAT(  ) { return false; }
	virtual void AdvertiseGame( CSteamID steamIDGameServer, uint32 unIPServer, uint16 usPortServer ) {  }
	virtual SteamAPICall_t RequestEncryptedAppTicket( void *pDataToInclude, int cbDataToInclude ) { return 0; }
	virtual bool GetEncryptedAppTicket( void *pTicket, int cbMaxTicket, uint32 *pcbTicket ) { return false; }
};
class CSteamFriendsOffline : public ISteamFriends
{
public:
	virtual const char * GetPersonaName(  ) { return GetLocalPersonaName(); }
	virtual SteamAPICall_t SetPersonaName( const char *pchPersonaName ) { return 0; }
	virtual EPersonaState GetPersonaState(  ) { return k_EPersonaStateOnline; }
	virtual int GetFriendCount( int iFriendFlags ) { return 0; }
	virtual CSteamID GetFriendByIndex( int iFriend, int iFriendFlags ) { return CSteamID(); }
	virtual EFriendRelationship GetFriendRelationship( CSteamID steamIDFriend ) { return (EFriendRelationship)0; }
	virtual EPersonaState GetFriendPersonaState( CSteamID steamIDFriend ) { return k_EPersonaStateOffline; }
	virtual const char * GetFriendPersonaName( CSteamID steamIDFriend ) { return GetLocalPersonaName(); }
	virtual bool GetFriendGamePlayed( CSteamID steamIDFriend, FriendGameInfo_t *pFriendGameInfo ) { return false; }
	virtual const char * GetFriendPersonaNameHistory( CSteamID steamIDFriend, int iPersonaName ) { return NULL; }
	virtual bool HasFriend( CSteamID steamIDFriend, int iFriendFlags ) { return false; }
	virtual int GetClanCount(  ) { return 0; }
	virtual CSteamID GetClanByIndex( int iClan ) { return CSteamID(); }
	virtual const char * GetClanName( CSteamID steamIDClan ) { return ""; }
	virtual const char * GetClanTag( CSteamID steamIDClan ) { return ""; }
	virtual bool GetClanActivityCounts( CSteamID steamIDClan, int *pnOnline, int *pnInGame, int *pnChatting ) { return false; }
	virtual SteamAPICall_t DownloadClanActivityCounts( CSteamID *psteamIDClans, int cClansToRequest ) { return 0; }
	virtual int GetFriendCountFromSource( CSteamID steamIDSource ) { return 0; }
	virtual CSteamID GetFriendFromSourceByIndex( CSteamID steamIDSource, int iFriend ) { return CSteamID(); }
	virtual bool IsUserInSource( CSteamID steamIDUser, CSteamID steamIDSource ) { return false; }
	virtual void SetInGameVoiceSpeaking( CSteamID steamIDUser, bool bSpeaking ) {  }
	virtual void ActivateGameOverlay( const char *pchDialog ) {  }
	virtual void ActivateGameOverlayToUser( const char *pchDialog, CSteamID steamID ) {  }
	virtual void ActivateGameOverlayToWebPage( const char *pchURL ) {  }
	virtual void ActivateGameOverlayToStore( AppId_t nAppID, EOverlayToStoreFlag eFlag ) {  }
	virtual void SetPlayedWith( CSteamID steamIDUserPlayedWith ) {  }
	virtual void ActivateGameOverlayInviteDialog( CSteamID steamIDLobby ) {  }
	virtual int GetSmallFriendAvatar( CSteamID steamIDFriend ) { return 0; }
	virtual int GetMediumFriendAvatar( CSteamID steamIDFriend ) { return 0; }
	virtual int GetLargeFriendAvatar( CSteamID steamIDFriend ) { return 0; }
	virtual bool RequestUserInformation( CSteamID steamIDUser, bool bRequireNameOnly ) { return false; }
	virtual SteamAPICall_t RequestClanOfficerList( CSteamID steamIDClan ) { return 0; }
	virtual CSteamID GetClanOwner( CSteamID steamIDClan ) { return CSteamID(); }
	virtual int GetClanOfficerCount( CSteamID steamIDClan ) { return 0; }
	virtual CSteamID GetClanOfficerByIndex( CSteamID steamIDClan, int iOfficer ) { return CSteamID(); }
	virtual uint32 GetUserRestrictions(  ) { return 0; }
	virtual bool SetRichPresence( const char *pchKey, const char *pchValue ) { return false; }
	virtual void ClearRichPresence(  ) {  }
	virtual const char * GetFriendRichPresence( CSteamID steamIDFriend, const char *pchKey ) { return ""; }
	virtual int GetFriendRichPresenceKeyCount( CSteamID steamIDFriend ) { return 0; }
	virtual const char * GetFriendRichPresenceKeyByIndex( CSteamID steamIDFriend, int iKey ) { return ""; }
	virtual void RequestFriendRichPresence( CSteamID steamIDFriend ) {  }
	virtual bool InviteUserToGame( CSteamID steamIDFriend, const char *pchConnectString ) { return false; }
	virtual int GetCoplayFriendCount(  ) { return 0; }
	virtual CSteamID GetCoplayFriend( int iCoplayFriend ) { return CSteamID(); }
	virtual int GetFriendCoplayTime( CSteamID steamIDFriend ) { return 0; }
	virtual AppId_t GetFriendCoplayGame( CSteamID steamIDFriend ) { return 0; }
	virtual SteamAPICall_t JoinClanChatRoom( CSteamID steamIDClan ) { return 0; }
	virtual bool LeaveClanChatRoom( CSteamID steamIDClan ) { return false; }
	virtual int GetClanChatMemberCount( CSteamID steamIDClan ) { return 0; }
	virtual CSteamID GetChatMemberByIndex( CSteamID steamIDClan, int iUser ) { return CSteamID(); }
	virtual bool SendClanChatMessage( CSteamID steamIDClanChat, const char *pchText ) { return false; }
	virtual int GetClanChatMessage( CSteamID steamIDClanChat, int iMessage, void *prgchText, int cchTextMax, EChatEntryType *, CSteamID * ) { return 0; }
	virtual bool IsClanChatAdmin( CSteamID steamIDClanChat, CSteamID steamIDUser ) { return false; }
	virtual bool IsClanChatWindowOpenInSteam( CSteamID steamIDClanChat ) { return false; }
	virtual bool OpenClanChatWindowInSteam( CSteamID steamIDClanChat ) { return false; }
	virtual bool CloseClanChatWindowInSteam( CSteamID steamIDClanChat ) { return false; }
	virtual bool SetListenForFriendsMessages( bool bInterceptEnabled ) { return false; }
	virtual bool ReplyToFriendMessage( CSteamID steamIDFriend, const char *pchMsgToSend ) { return false; }
	virtual int GetFriendMessage( CSteamID steamIDFriend, int iMessageID, void *pvData, int cubData, EChatEntryType *peChatEntryType ) { return 0; }
	virtual SteamAPICall_t GetFollowerCount( CSteamID steamID ) { return 0; }
	virtual SteamAPICall_t IsFollowing( CSteamID steamID ) { return 0; }
	virtual SteamAPICall_t EnumerateFollowingList( uint32 unStartIndex ) { return 0; }
};
class CSteamUtilsOffline : public ISteamUtils
{
public:
	virtual uint32 GetSecondsSinceAppActive(  ) { return 0; }
	virtual uint32 GetSecondsSinceComputerActive(  ) { return 0; }
	virtual EUniverse GetConnectedUniverse(  ) { return (EUniverse)0; }
	virtual uint32 GetServerRealTime(  ) { return 0; }
	virtual const char * GetIPCountry(  ) { return "US"; }
	virtual bool GetImageSize( int iImage, uint32 *pnWidth, uint32 *pnHeight ) { return false; }
	virtual bool GetImageRGBA( int iImage, uint8 *pubDest, int nDestBufferSize ) { return false; }
	virtual bool GetCSERIPPort( uint32 *unIP, uint16 *usPort ) { return false; }
	virtual uint8 GetCurrentBatteryPower(  ) { return 255; }
	virtual uint32 GetAppID(  ) { return k_L4D2AppID; }
	virtual void SetOverlayNotificationPosition( ENotificationPosition eNotificationPosition ) {  }
	virtual bool IsAPICallCompleted( SteamAPICall_t hSteamAPICall, bool *pbFailed ) { return false; }
	virtual ESteamAPICallFailure GetAPICallFailureReason( SteamAPICall_t hSteamAPICall ) { return (ESteamAPICallFailure)0; }
	virtual bool GetAPICallResult( SteamAPICall_t hSteamAPICall, void *pCallback, int cubCallback, int iCallbackExpected, bool *pbFailed ) { return false; }
	virtual void RunFrame(  ) {  }
	virtual uint32 GetIPCCallCount(  ) { return ++g_IPCCallCount; }
	virtual void SetWarningMessageHook( SteamAPIWarningMessageHook_t pFunction ) {  }
	virtual bool IsOverlayEnabled(  ) { return false; }
	virtual bool BOverlayNeedsPresent(  ) { return false; }
	virtual SteamAPICall_t CheckFileSignature( const char *szFileName ) { return 0; }
	virtual bool ShowGamepadTextInput( EGamepadTextInputMode eInputMode, EGamepadTextInputLineMode eLineInputMode, const char *pchDescription, uint32 unCharMax ) { return false; }
	virtual uint32 GetEnteredGamepadTextLength(  ) { return 0; }
	virtual bool GetEnteredGamepadTextInput( char *pchText, uint32 cchText ) { return false; }
};
class CSteamAppsOffline : public ISteamApps
{
public:
	virtual bool BIsSubscribed(  ) { return true; }
	virtual bool BIsLowViolence(  ) { return false; }
	virtual bool BIsCybercafe(  ) { return false; }
	virtual bool BIsVACBanned(  ) { return false; }
	virtual const char * GetCurrentGameLanguage(  ) { return "english"; }
	virtual const char * GetAvailableGameLanguages(  ) { return "english"; }
	virtual bool BIsSubscribedApp( AppId_t appID ) { return true; }
	virtual bool BIsDlcInstalled( AppId_t appID ) { return true; }
	virtual uint32 GetEarliestPurchaseUnixTime( AppId_t nAppID ) { return 0; }
	virtual bool BIsSubscribedFromFreeWeekend(  ) { return false; }
	virtual int GetDLCCount(  ) { return 0; }
	virtual bool BGetDLCDataByIndex( int iDLC, AppId_t *pAppID, bool *pbAvailable, char *pchName, int cchNameBufferSize ) { return false; }
	virtual void InstallDLC( AppId_t nAppID ) {  }
	virtual void UninstallDLC( AppId_t nAppID ) {  }
	virtual void RequestAppProofOfPurchaseKey( AppId_t nAppID ) {  }
	virtual bool GetCurrentBetaName( char *pchName, int cchNameBufferSize ) { return false; }
	virtual bool MarkContentCorrupt( bool bMissingFilesOnly ) { return false; }
	virtual uint32 GetInstalledDepots( DepotId_t *pvecDepots, uint32 cMaxDepots ) { return 0; }
	virtual uint32 GetAppInstallDir( AppId_t appID, char *pchFolder, uint32 cchFolderBufferSize ) { return 0; }
};
class CSteamMatchmakingOffline : public ISteamMatchmaking
{
public:
	virtual int GetFavoriteGameCount(  ) { return 0; }
	virtual bool GetFavoriteGame( int iGame, AppId_t *pnAppID, uint32 *pnIP, uint16 *pnConnPort, uint16 *pnQueryPort, uint32 *punFlags, uint32 *pRTime32LastPlayedOnServer ) { return false; }
	virtual int AddFavoriteGame( AppId_t nAppID, uint32 nIP, uint16 nConnPort, uint16 nQueryPort, uint32 unFlags, uint32 rTime32LastPlayedOnServer ) { return 0; }
	virtual bool RemoveFavoriteGame( AppId_t nAppID, uint32 nIP, uint16 nConnPort, uint16 nQueryPort, uint32 unFlags ) { return false; }
	virtual SteamAPICall_t RequestLobbyList(  ) { return 0; }
	virtual void AddRequestLobbyListStringFilter( const char *pchKeyToMatch, const char *pchValueToMatch, ELobbyComparison eComparisonType ) {  }
	virtual void AddRequestLobbyListNumericalFilter( const char *pchKeyToMatch, int nValueToMatch, ELobbyComparison eComparisonType ) {  }
	virtual void AddRequestLobbyListNearValueFilter( const char *pchKeyToMatch, int nValueToBeCloseTo ) {  }
	virtual void AddRequestLobbyListFilterSlotsAvailable( int nSlotsAvailable ) {  }
	virtual void AddRequestLobbyListDistanceFilter( ELobbyDistanceFilter eLobbyDistanceFilter ) {  }
	virtual void AddRequestLobbyListResultCountFilter( int cMaxResults ) {  }
	virtual void AddRequestLobbyListCompatibleMembersFilter( CSteamID steamIDLobby ) {  }
	virtual CSteamID GetLobbyByIndex( int iLobby ) { return CSteamID(); }
	virtual SteamAPICall_t CreateLobby( ELobbyType eLobbyType, int cMaxMembers ) { return 0; }
	virtual SteamAPICall_t JoinLobby( CSteamID steamIDLobby ) { return 0; }
	virtual void LeaveLobby( CSteamID steamIDLobby ) {  }
	virtual bool InviteUserToLobby( CSteamID steamIDLobby, CSteamID steamIDInvitee ) { return false; }
	virtual int GetNumLobbyMembers( CSteamID steamIDLobby ) { return 0; }
	virtual CSteamID GetLobbyMemberByIndex( CSteamID steamIDLobby, int iMember ) { return CSteamID(); }
	virtual const char * GetLobbyData( CSteamID steamIDLobby, const char *pchKey ) { return ""; }
	virtual bool SetLobbyData( CSteamID steamIDLobby, const char *pchKey, const char *pchValue ) { return false; }
	virtual int GetLobbyDataCount( CSteamID steamIDLobby ) { return 0; }
	virtual bool GetLobbyDataByIndex( CSteamID steamIDLobby, int iLobbyData, char *pchKey, int cchKeyBufferSize, char *pchValue, int cchValueBufferSize ) { return false; }
	virtual bool DeleteLobbyData( CSteamID steamIDLobby, const char *pchKey ) { return false; }
	virtual const char * GetLobbyMemberData( CSteamID steamIDLobby, CSteamID steamIDUser, const char *pchKey ) { return ""; }
	virtual void SetLobbyMemberData( CSteamID steamIDLobby, const char *pchKey, const char *pchValue ) {  }
	virtual bool SendLobbyChatMsg( CSteamID steamIDLobby, const void *pvMsgBody, int cubMsgBody ) { return false; }
	virtual int GetLobbyChatEntry( CSteamID steamIDLobby, int iChatID, CSteamID *pSteamIDUser, void *pvData, int cubData, EChatEntryType *peChatEntryType ) { return 0; }
	virtual bool RequestLobbyData( CSteamID steamIDLobby ) { return false; }
	virtual void SetLobbyGameServer( CSteamID steamIDLobby, uint32 unGameServerIP, uint16 unGameServerPort, CSteamID steamIDGameServer ) {  }
	virtual bool GetLobbyGameServer( CSteamID steamIDLobby, uint32 *punGameServerIP, uint16 *punGameServerPort, CSteamID *psteamIDGameServer ) { return false; }
	virtual bool SetLobbyMemberLimit( CSteamID steamIDLobby, int cMaxMembers ) { return false; }
	virtual int GetLobbyMemberLimit( CSteamID steamIDLobby ) { return 0; }
	virtual bool SetLobbyType( CSteamID steamIDLobby, ELobbyType eLobbyType ) { return false; }
	virtual bool SetLobbyJoinable( CSteamID steamIDLobby, bool bLobbyJoinable ) { return false; }
	virtual CSteamID GetLobbyOwner( CSteamID steamIDLobby ) { return GetLocalSteamID(); }
	virtual bool SetLobbyOwner( CSteamID steamIDLobby, CSteamID steamIDNewOwner ) { return false; }
	virtual bool SetLinkedLobby( CSteamID steamIDLobby, CSteamID steamIDLobbyDependent ) { return false; }
};
class CSteamMatchmakingServersOffline : public ISteamMatchmakingServers
{
public:
	virtual HServerListRequest RequestInternetServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { return 0; }
	virtual HServerListRequest RequestLANServerList( AppId_t iApp, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { return 0; }
	virtual HServerListRequest RequestFriendsServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { return 0; }
	virtual HServerListRequest RequestFavoritesServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { return 0; }
	virtual HServerListRequest RequestHistoryServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { return 0; }
	virtual HServerListRequest RequestSpectatorServerList( AppId_t iApp, MatchMakingKeyValuePair_t **ppchFilters, uint32 nFilters, ISteamMatchmakingServerListResponse *pRequestServersResponse ) { return 0; }
	virtual void ReleaseRequest( HServerListRequest hServerListRequest ) {  }
	virtual gameserveritem_t * GetServerDetails( HServerListRequest hRequest, int iServer ) { return NULL; }
	virtual void CancelQuery( HServerListRequest hRequest ) {  }
	virtual void RefreshQuery( HServerListRequest hRequest ) {  }
	virtual bool IsRefreshing( HServerListRequest hRequest ) { return false; }
	virtual int GetServerCount( HServerListRequest hRequest ) { return 0; }
	virtual void RefreshServer( HServerListRequest hRequest, int iServer ) {  }
	virtual HServerQuery PingServer( uint32 unIP, uint16 usPort, ISteamMatchmakingPingResponse *pRequestServersResponse ) { return 0; }
	virtual HServerQuery PlayerDetails( uint32 unIP, uint16 usPort, ISteamMatchmakingPlayersResponse *pRequestServersResponse ) { return 0; }
	virtual HServerQuery ServerRules( uint32 unIP, uint16 usPort, ISteamMatchmakingRulesResponse *pRequestServersResponse ) { return 0; }
	virtual void CancelServerQuery( HServerQuery hServerQuery ) {  }
};
class CSteamUserStatsOffline : public ISteamUserStats
{
public:
	virtual bool RequestCurrentStats(  ) { return true; }
	virtual bool GetStat( const char *pchName, int32 *pData ) { return false; }
	virtual bool GetStat( const char *pchName, float *pData ) { return false; }
	virtual bool SetStat( const char *pchName, int32 nData ) { return false; }
	virtual bool SetStat( const char *pchName, float fData ) { return false; }
	virtual bool UpdateAvgRateStat( const char *pchName, float flCountThisSession, double dSessionLength ) { return false; }
	virtual bool GetAchievement( const char *pchName, bool *pbAchieved ) { return false; }
	virtual bool SetAchievement( const char *pchName ) { return false; }
	virtual bool ClearAchievement( const char *pchName ) { return false; }
	virtual bool GetAchievementAndUnlockTime( const char *pchName, bool *pbAchieved, uint32 *punUnlockTime ) { return false; }
	virtual bool StoreStats(  ) { return true; }
	virtual int GetAchievementIcon( const char *pchName ) { return 0; }
	virtual const char * GetAchievementDisplayAttribute( const char *pchName, const char *pchKey ) { return ""; }
	virtual bool IndicateAchievementProgress( const char *pchName, uint32 nCurProgress, uint32 nMaxProgress ) { return false; }
	virtual uint32 GetNumAchievements(  ) { return 0; }
	virtual const char * GetAchievementName( uint32 iAchievement ) { return ""; }
	virtual SteamAPICall_t RequestUserStats( CSteamID steamIDUser ) { return 0; }
	virtual bool GetUserStat( CSteamID steamIDUser, const char *pchName, int32 *pData ) { return false; }
	virtual bool GetUserStat( CSteamID steamIDUser, const char *pchName, float *pData ) { return false; }
	virtual bool GetUserAchievement( CSteamID steamIDUser, const char *pchName, bool *pbAchieved ) { return false; }
	virtual bool GetUserAchievementAndUnlockTime( CSteamID steamIDUser, const char *pchName, bool *pbAchieved, uint32 *punUnlockTime ) { return false; }
	virtual bool ResetAllStats( bool bAchievementsToo ) { return false; }
	virtual SteamAPICall_t FindOrCreateLeaderboard( const char *pchLeaderboardName, ELeaderboardSortMethod eLeaderboardSortMethod, ELeaderboardDisplayType eLeaderboardDisplayType ) { return 0; }
	virtual SteamAPICall_t FindLeaderboard( const char *pchLeaderboardName ) { return 0; }
	virtual const char * GetLeaderboardName( SteamLeaderboard_t hSteamLeaderboard ) { return ""; }
	virtual int GetLeaderboardEntryCount( SteamLeaderboard_t hSteamLeaderboard ) { return 0; }
	virtual ELeaderboardSortMethod GetLeaderboardSortMethod( SteamLeaderboard_t hSteamLeaderboard ) { return (ELeaderboardSortMethod)0; }
	virtual ELeaderboardDisplayType GetLeaderboardDisplayType( SteamLeaderboard_t hSteamLeaderboard ) { return (ELeaderboardDisplayType)0; }
	virtual SteamAPICall_t DownloadLeaderboardEntries( SteamLeaderboard_t hSteamLeaderboard, ELeaderboardDataRequest eLeaderboardDataRequest, int nRangeStart, int nRangeEnd ) { return 0; }
	virtual SteamAPICall_t DownloadLeaderboardEntriesForUsers( SteamLeaderboard_t hSteamLeaderboard, CSteamID *prgUsers, int cUsers ) { return 0; }
	virtual bool GetDownloadedLeaderboardEntry( SteamLeaderboardEntries_t hSteamLeaderboardEntries, int index, LeaderboardEntry_t *pLeaderboardEntry, int32 *pDetails, int cDetailsMax ) { return false; }
	virtual SteamAPICall_t UploadLeaderboardScore( SteamLeaderboard_t hSteamLeaderboard, ELeaderboardUploadScoreMethod eLeaderboardUploadScoreMethod, int32 nScore, const int32 *pScoreDetails, int cScoreDetailsCount ) { return 0; }
	virtual SteamAPICall_t AttachLeaderboardUGC( SteamLeaderboard_t hSteamLeaderboard, UGCHandle_t hUGC ) { return 0; }
	virtual SteamAPICall_t GetNumberOfCurrentPlayers(  ) { return 0; }
	virtual SteamAPICall_t RequestGlobalAchievementPercentages(  ) { return 0; }
	virtual int GetMostAchievedAchievementInfo( char *pchName, uint32 unNameBufLen, float *pflPercent, bool *pbAchieved ) { return 0; }
	virtual int GetNextMostAchievedAchievementInfo( int iIteratorPrevious, char *pchName, uint32 unNameBufLen, float *pflPercent, bool *pbAchieved ) { return 0; }
	virtual bool GetAchievementAchievedPercent( const char *pchName, float *pflPercent ) { return false; }
	virtual SteamAPICall_t RequestGlobalStats( int nHistoryDays ) { return 0; }
	virtual bool GetGlobalStat( const char *pchStatName, int64 *pData ) { return false; }
	virtual bool GetGlobalStat( const char *pchStatName, double *pData ) { return false; }
	virtual int32 GetGlobalStatHistory( const char *pchStatName, int64 *pData, uint32 cubData ) { return 0; }
	virtual int32 GetGlobalStatHistory( const char *pchStatName, double *pData, uint32 cubData ) { return 0; }
};
class CSteamNetworkingOffline : public ISteamNetworking
{
public:
	virtual bool SendP2PPacket( CSteamID steamIDRemote, const void *pubData, uint32 cubData, EP2PSend eP2PSendType, int nChannel ) { return false; }
	virtual bool IsP2PPacketAvailable( uint32 *pcubMsgSize, int nChannel ) { return false; }
	virtual bool ReadP2PPacket( void *pubDest, uint32 cubDest, uint32 *pcubMsgSize, CSteamID *psteamIDRemote, int nChannel ) { return false; }
	virtual bool AcceptP2PSessionWithUser( CSteamID steamIDRemote ) { return false; }
	virtual bool CloseP2PSessionWithUser( CSteamID steamIDRemote ) { return false; }
	virtual bool CloseP2PChannelWithUser( CSteamID steamIDRemote, int nChannel ) { return false; }
	virtual bool GetP2PSessionState( CSteamID steamIDRemote, P2PSessionState_t *pConnectionState ) { return false; }
	virtual bool AllowP2PPacketRelay( bool bAllow ) { return false; }
	virtual SNetListenSocket_t CreateListenSocket( int nVirtualP2PPort, uint32 nIP, uint16 nPort, bool bAllowUseOfPacketRelay ) { return 0; }
	virtual SNetSocket_t CreateP2PConnectionSocket( CSteamID steamIDTarget, int nVirtualPort, int nTimeoutSec, bool bAllowUseOfPacketRelay ) { return 0; }
	virtual SNetSocket_t CreateConnectionSocket( uint32 nIP, uint16 nPort, int nTimeoutSec ) { return 0; }
	virtual bool DestroySocket( SNetSocket_t hSocket, bool bNotifyRemoteEnd ) { return false; }
	virtual bool DestroyListenSocket( SNetListenSocket_t hSocket, bool bNotifyRemoteEnd ) { return false; }
	virtual bool SendDataOnSocket( SNetSocket_t hSocket, void *pubData, uint32 cubData, bool bReliable ) { return false; }
	virtual bool IsDataAvailableOnSocket( SNetSocket_t hSocket, uint32 *pcubMsgSize ) { return false; }
	virtual bool RetrieveDataFromSocket( SNetSocket_t hSocket, void *pubDest, uint32 cubDest, uint32 *pcubMsgSize ) { return false; }
	virtual bool IsDataAvailable( SNetListenSocket_t hListenSocket, uint32 *pcubMsgSize, SNetSocket_t *phSocket ) { return false; }
	virtual bool RetrieveData( SNetListenSocket_t hListenSocket, void *pubDest, uint32 cubDest, uint32 *pcubMsgSize, SNetSocket_t *phSocket ) { return false; }
	virtual bool GetSocketInfo( SNetSocket_t hSocket, CSteamID *pSteamIDRemote, int *peSocketStatus, uint32 *punIPRemote, uint16 *punPortRemote ) { return false; }
	virtual bool GetListenSocketInfo( SNetListenSocket_t hListenSocket, uint32 *pnIP, uint16 *pnPort ) { return false; }
	virtual ESNetSocketConnectionType GetSocketConnectionType( SNetSocket_t hSocket ) { return (ESNetSocketConnectionType)0; }
	virtual int GetMaxPacketSize( SNetSocket_t hSocket ) { return 0; }
};
class CSteamRemoteStorageOffline : public ISteamRemoteStorage
{
public:
	virtual bool FileWrite( const char *pchFile, const void *pvData, int32 cubData ) { return false; }
	virtual int32 FileRead( const char *pchFile, void *pvData, int32 cubDataToRead ) { return 0; }
	virtual bool FileForget( const char *pchFile ) { return false; }
	virtual bool FileDelete( const char *pchFile ) { return false; }
	virtual SteamAPICall_t FileShare( const char *pchFile ) { return 0; }
	virtual bool SetSyncPlatforms( const char *pchFile, ERemoteStoragePlatform eRemoteStoragePlatform ) { return false; }
	virtual UGCFileWriteStreamHandle_t FileWriteStreamOpen( const char *pchFile ) { return 0; }
	virtual bool FileWriteStreamWriteChunk( UGCFileWriteStreamHandle_t writeHandle, const void *pvData, int32 cubData ) { return false; }
	virtual bool FileWriteStreamClose( UGCFileWriteStreamHandle_t writeHandle ) { return false; }
	virtual bool FileWriteStreamCancel( UGCFileWriteStreamHandle_t writeHandle ) { return false; }
	virtual bool FileExists( const char *pchFile ) { return false; }
	virtual bool FilePersisted( const char *pchFile ) { return false; }
	virtual int32 GetFileSize( const char *pchFile ) { return 0; }
	virtual int64 GetFileTimestamp( const char *pchFile ) { return 0; }
	virtual ERemoteStoragePlatform GetSyncPlatforms( const char *pchFile ) { return (ERemoteStoragePlatform)0; }
	virtual int32 GetFileCount(  ) { return 0; }
	virtual const char * GetFileNameAndSize( int iFile, int32 *pnFileSizeInBytes ) { if ( pnFileSizeInBytes ) *pnFileSizeInBytes = 0; return ""; }
	virtual bool GetQuota( int32 *pnTotalBytes, int32 *puAvailableBytes ) { if ( pnTotalBytes ) *pnTotalBytes = 100 * 1024 * 1024; if ( puAvailableBytes ) *puAvailableBytes = 100 * 1024 * 1024; return true; }
	virtual bool IsCloudEnabledForAccount(  ) { return false; }
	virtual bool IsCloudEnabledForApp(  ) { return false; }
	virtual void SetCloudEnabledForApp( bool bEnabled ) {  }
	virtual SteamAPICall_t UGCDownload( UGCHandle_t hContent, uint32 unPriority ) { return 0; }
	virtual bool GetUGCDownloadProgress( UGCHandle_t hContent, int32 *pnBytesDownloaded, int32 *pnBytesExpected ) { return false; }
	virtual bool GetUGCDetails( UGCHandle_t hContent, AppId_t *pnAppID, char **ppchName, int32 *pnFileSizeInBytes, CSteamID *pSteamIDOwner ) { return false; }
	virtual int32 UGCRead( UGCHandle_t hContent, void *pvData, int32 cubDataToRead, uint32 cOffset ) { return 0; }
	virtual int32 GetCachedUGCCount(  ) { return 0; }
	virtual UGCHandle_t GetCachedUGCHandle( int32 iCachedContent ) { return 0; }
	virtual void GetFileListFromServer(  ) {  }
	virtual bool FileFetch( const char *pchFile ) { return false; }
	virtual bool FilePersist( const char *pchFile ) { return false; }
	virtual bool SynchronizeToClient(  ) { return false; }
	virtual bool SynchronizeToServer(  ) { return false; }
	virtual bool ResetFileRequestState(  ) { return false; }
	virtual SteamAPICall_t PublishWorkshopFile( const char *pchFile, const char *pchPreviewFile, AppId_t nConsumerAppId, const char *pchTitle, const char *pchDescription, ERemoteStoragePublishedFileVisibility eVisibility, SteamParamStringArray_t *pTags, EWorkshopFileType eWorkshopFileType ) { return 0; }
	virtual PublishedFileUpdateHandle_t CreatePublishedFileUpdateRequest( PublishedFileId_t unPublishedFileId ) { return 0; }
	virtual bool UpdatePublishedFileFile( PublishedFileUpdateHandle_t updateHandle, const char *pchFile ) { return false; }
	virtual bool UpdatePublishedFilePreviewFile( PublishedFileUpdateHandle_t updateHandle, const char *pchPreviewFile ) { return false; }
	virtual bool UpdatePublishedFileTitle( PublishedFileUpdateHandle_t updateHandle, const char *pchTitle ) { return false; }
	virtual bool UpdatePublishedFileDescription( PublishedFileUpdateHandle_t updateHandle, const char *pchDescription ) { return false; }
	virtual bool UpdatePublishedFileVisibility( PublishedFileUpdateHandle_t updateHandle, ERemoteStoragePublishedFileVisibility eVisibility ) { return false; }
	virtual bool UpdatePublishedFileTags( PublishedFileUpdateHandle_t updateHandle, SteamParamStringArray_t *pTags ) { return false; }
	virtual SteamAPICall_t CommitPublishedFileUpdate( PublishedFileUpdateHandle_t updateHandle ) { return 0; }
	virtual SteamAPICall_t GetPublishedFileDetails( PublishedFileId_t unPublishedFileId ) { return 0; }
	virtual SteamAPICall_t DeletePublishedFile( PublishedFileId_t unPublishedFileId ) { return 0; }
	virtual SteamAPICall_t EnumerateUserPublishedFiles( uint32 unStartIndex ) { return 0; }
	virtual SteamAPICall_t SubscribePublishedFile( PublishedFileId_t unPublishedFileId ) { return 0; }
	virtual SteamAPICall_t EnumerateUserSubscribedFiles( uint32 unStartIndex ) { return 0; }
	virtual SteamAPICall_t UnsubscribePublishedFile( PublishedFileId_t unPublishedFileId ) { return 0; }
	virtual bool UpdatePublishedFileSetChangeDescription( PublishedFileUpdateHandle_t updateHandle, const char *pchChangeDescription ) { return false; }
	virtual SteamAPICall_t GetPublishedItemVoteDetails( PublishedFileId_t unPublishedFileId ) { return 0; }
	virtual SteamAPICall_t UpdateUserPublishedItemVote( PublishedFileId_t unPublishedFileId, bool bVoteUp ) { return 0; }
	virtual SteamAPICall_t GetUserPublishedItemVoteDetails( PublishedFileId_t unPublishedFileId ) { return 0; }
	virtual SteamAPICall_t EnumerateUserSharedWorkshopFiles( CSteamID steamId, uint32 unStartIndex, SteamParamStringArray_t *pRequiredTags, SteamParamStringArray_t *pExcludedTags ) { return 0; }
	virtual SteamAPICall_t PublishVideo( EWorkshopVideoProvider eVideoProvider, const char *pchVideoAccount, const char *pchVideoIdentifier, const char *pchPreviewFile, AppId_t nConsumerAppId, const char *pchTitle, const char *pchDescription, ERemoteStoragePublishedFileVisibility eVisibility, SteamParamStringArray_t *pTags ) { return 0; }
	virtual SteamAPICall_t SetUserPublishedFileAction( PublishedFileId_t unPublishedFileId, EWorkshopFileAction eAction ) { return 0; }
	virtual SteamAPICall_t EnumeratePublishedFilesByUserAction( EWorkshopFileAction eAction, uint32 unStartIndex ) { return 0; }
	virtual SteamAPICall_t EnumeratePublishedWorkshopFiles( EWorkshopEnumerationType eEnumerationType, uint32 unStartIndex, uint32 unCount, uint32 unDays, SteamParamStringArray_t *pTags, SteamParamStringArray_t *pUserTags ) { return 0; }
	virtual SteamAPICall_t UGCDownloadToLocation( UGCHandle_t hContent, const char *pchLocation, uint32 unPriority ) { return 0; }
};
class CSteamGameCoordinatorOffline : public ISteamGameCoordinator
{
public:
	virtual EGCResults SendMessage( uint32 unMsgType, const void *pubData, uint32 cubData ) { return (EGCResults)0; }
	virtual bool IsMessageAvailable( uint32 *pcubMsgSize ) { return false; }
	virtual EGCResults RetrieveMessage( uint32 *punMsgType, void *pubDest, uint32 cubDest, uint32 *pcubMsgSize ) { return (EGCResults)0; }
};
class CSteamHTTPOffline : public ISteamHTTP
{
public:
	virtual HTTPRequestHandle CreateHTTPRequest( EHTTPMethod eHTTPRequestMethod, const char *pchAbsoluteURL ) { return 0; }
	virtual bool SetHTTPRequestContextValue( HTTPRequestHandle hRequest, uint64 ulContextValue ) { return false; }
	virtual bool SetHTTPRequestNetworkActivityTimeout( HTTPRequestHandle hRequest, uint32 unTimeoutSeconds ) { return false; }
	virtual bool SetHTTPRequestHeaderValue( HTTPRequestHandle hRequest, const char *pchHeaderName, const char *pchHeaderValue ) { return false; }
	virtual bool SetHTTPRequestGetOrPostParameter( HTTPRequestHandle hRequest, const char *pchParamName, const char *pchParamValue ) { return false; }
	virtual bool SendHTTPRequest( HTTPRequestHandle hRequest, SteamAPICall_t *pCallHandle ) { return false; }
	virtual bool SendHTTPRequestAndStreamResponse( HTTPRequestHandle hRequest, SteamAPICall_t *pCallHandle ) { return false; }
	virtual bool DeferHTTPRequest( HTTPRequestHandle hRequest ) { return false; }
	virtual bool PrioritizeHTTPRequest( HTTPRequestHandle hRequest ) { return false; }
	virtual bool GetHTTPResponseHeaderSize( HTTPRequestHandle hRequest, const char *pchHeaderName, uint32 *unResponseHeaderSize ) { return false; }
	virtual bool GetHTTPResponseHeaderValue( HTTPRequestHandle hRequest, const char *pchHeaderName, uint8 *pHeaderValueBuffer, uint32 unBufferSize ) { return false; }
	virtual bool GetHTTPResponseBodySize( HTTPRequestHandle hRequest, uint32 *unBodySize ) { return false; }
	virtual bool GetHTTPResponseBodyData( HTTPRequestHandle hRequest, uint8 *pBodyDataBuffer, uint32 unBufferSize ) { return false; }
	virtual bool GetHTTPStreamingResponseBodyData( HTTPRequestHandle hRequest, uint32 cOffset, uint8 *pBodyDataBuffer, uint32 unBufferSize ) { return false; }
	virtual bool ReleaseHTTPRequest( HTTPRequestHandle hRequest ) { return false; }
	virtual bool GetHTTPDownloadProgressPct( HTTPRequestHandle hRequest, float *pflPercentOut ) { return false; }
	virtual bool SetHTTPRequestRawPostBody( HTTPRequestHandle hRequest, const char *pchContentType, uint8 *pubBody, uint32 unBodyLen ) { return false; }
};
class CSteamScreenshotsOffline : public ISteamScreenshots
{
public:
	virtual ScreenshotHandle WriteScreenshot( void *pubRGB, uint32 cubRGB, int nWidth, int nHeight ) { return 0; }
	virtual ScreenshotHandle AddScreenshotToLibrary( const char *pchFilename, const char *pchThumbnailFilename, int nWidth, int nHeight ) { return 0; }
	virtual void TriggerScreenshot(  ) {  }
	virtual void HookScreenshots( bool bHook ) {  }
	virtual bool SetLocation( ScreenshotHandle hScreenshot, const char *pchLocation ) { return false; }
	virtual bool TagUser( ScreenshotHandle hScreenshot, CSteamID steamID ) { return false; }
	virtual bool TagPublishedFile( ScreenshotHandle hScreenshot, PublishedFileId_t unPublishedFileID ) { return false; }
};
class CSteamGameServerOffline : public ISteamGameServer
{
public:
	virtual bool InitGameServer( uint32 unIP, uint16 usGamePort, uint16 usQueryPort, uint32 unFlags, AppId_t nGameAppId, const char *pchVersionString ) { return true; }
	virtual void SetProduct( const char *pszProduct ) {  }
	virtual void SetGameDescription( const char *pszGameDescription ) {  }
	virtual void SetModDir( const char *pszModDir ) {  }
	virtual void SetDedicatedServer( bool bDedicated ) {  }
	virtual void LogOn( const char *pszAccountName, const char *pszPassword ) {  }
	virtual void LogOnAnonymous(  ) {  }
	virtual void LogOff(  ) {  }
	virtual bool BLoggedOn(  ) { return true; }
	virtual bool BSecure(  ) { return false; }
	virtual CSteamID GetSteamID(  ) { return CSteamID( (uint64)0x0140000100000001ULL ); }
	virtual bool WasRestartRequested(  ) { return false; }
	virtual void SetMaxPlayerCount( int cPlayersMax ) {  }
	virtual void SetBotPlayerCount( int cBotplayers ) {  }
	virtual void SetServerName( const char *pszServerName ) {  }
	virtual void SetMapName( const char *pszMapName ) {  }
	virtual void SetPasswordProtected( bool bPasswordProtected ) {  }
	virtual void SetSpectatorPort( uint16 unSpectatorPort ) {  }
	virtual void SetSpectatorServerName( const char *pszSpectatorServerName ) {  }
	virtual void ClearAllKeyValues(  ) {  }
	virtual void SetKeyValue( const char *pKey, const char *pValue ) {  }
	virtual void SetGameTags( const char *pchGameTags ) {  }
	virtual void SetGameData( const char *pchGameData ) {  }
	virtual void SetRegion( const char *pszRegion ) {  }
	virtual bool SendUserConnectAndAuthenticate( uint32 unIPClient, const void *pvAuthBlob, uint32 cubAuthBlobSize, CSteamID *pSteamIDUser ) { return false; }
	virtual CSteamID CreateUnauthenticatedUserConnection(  ) { return CSteamID(); }
	virtual void SendUserDisconnect( CSteamID steamIDUser ) {  }
	virtual bool BUpdateUserData( CSteamID steamIDUser, const char *pchPlayerName, uint32 uScore ) { return false; }
	virtual HAuthTicket GetAuthSessionTicket( void *pTicket, int cbMaxTicket, uint32 *pcbTicket ) { return 0; }
	virtual EBeginAuthSessionResult BeginAuthSession( const void *pAuthTicket, int cbAuthTicket, CSteamID steamID ) { return (EBeginAuthSessionResult)0; }
	virtual void EndAuthSession( CSteamID steamID ) {  }
	virtual void CancelAuthTicket( HAuthTicket hAuthTicket ) {  }
	virtual EUserHasLicenseForAppResult UserHasLicenseForApp( CSteamID steamID, AppId_t appID ) { return (EUserHasLicenseForAppResult)0; }
	virtual bool RequestUserGroupStatus( CSteamID steamIDUser, CSteamID steamIDGroup ) { return false; }
	virtual void GetGameplayStats(  ) { return; }
	virtual SteamAPICall_t GetServerReputation(  ) { return 0; }
	virtual uint32 GetPublicIP(  ) { return 0x7F000001u; }
	virtual bool HandleIncomingPacket( const void *pData, int cbData, uint32 srcIP, uint16 srcPort ) { return false; }
	virtual int GetNextOutgoingPacket( void *pOut, int cbMaxOut, uint32 *pNetAdr, uint16 *pPort ) { return 0; }
	virtual void EnableHeartbeats( bool bActive ) {  }
	virtual void SetHeartbeatInterval( int iHeartbeatInterval ) {  }
	virtual void ForceHeartbeat(  ) {  }
	virtual SteamAPICall_t AssociateWithClan( CSteamID steamIDClan ) { return 0; }
	virtual SteamAPICall_t ComputeNewPlayerCompatibility( CSteamID steamIDNewPlayer ) { return 0; }
};
class CSteamGameServerStatsOffline : public ISteamGameServerStats
{
public:
	virtual SteamAPICall_t RequestUserStats( CSteamID steamIDUser ) { return 0; }
	virtual bool GetUserStat( CSteamID steamIDUser, const char *pchName, int32 *pData ) { return false; }
	virtual bool GetUserStat( CSteamID steamIDUser, const char *pchName, float *pData ) { return false; }
	virtual bool GetUserAchievement( CSteamID steamIDUser, const char *pchName, bool *pbAchieved ) { return false; }
	virtual bool SetUserStat( CSteamID steamIDUser, const char *pchName, int32 nData ) { return false; }
	virtual bool SetUserStat( CSteamID steamIDUser, const char *pchName, float fData ) { return false; }
	virtual bool UpdateUserAvgRateStat( CSteamID steamIDUser, const char *pchName, float flCountThisSession, double dSessionLength ) { return false; }
	virtual bool SetUserAchievement( CSteamID steamIDUser, const char *pchName ) { return false; }
	virtual bool ClearUserAchievement( CSteamID steamIDUser, const char *pchName ) { return false; }
	virtual SteamAPICall_t StoreUserStats( CSteamID steamIDUser ) { return 0; }
};
class CSteamUnifiedMessagesOffline : public ISteamUnifiedMessages
{
public:
	virtual ClientUnifiedMessageHandle SendMethod( const char *pchServiceMethod, const void *pRequestBuffer, uint32 unRequestBufferSize, uint64 unContext ) { return 0; }
	virtual bool GetMethodResponseInfo( ClientUnifiedMessageHandle hHandle, uint32 *punResponseSize, EResult *peResult ) { return false; }
	virtual bool GetMethodResponseData( ClientUnifiedMessageHandle hHandle, void *pResponseBuffer, uint32 unResponseBufferSize, bool bAutoRelease ) { return false; }
	virtual bool ReleaseMethod( ClientUnifiedMessageHandle hHandle ) { return false; }
	virtual bool SendNotification( const char *pchServiceNotification, const void *pNotificationBuffer, uint32 unNotificationBufferSize ) { return false; }
};
class CSteamContentServerOffline : public ISteamContentServer
{
public:
	virtual void LogOn( uint32 uContentServerID ) {  }
	virtual void LogOff(  ) {  }
	virtual bool BLoggedOn(  ) { return false; }
	virtual bool SendClientContentAuthRequest( CSteamID steamID, uint32 uContentID, uint64 ulSessionToken, bool bTokenPresent ) { return false; }
	virtual bool BCheckTicket( CSteamID steamID, uint32 uContentID, const void *pvTicketData, uint32 cubTicketLength ) { return false; }
};

class CSteamClientOffline : public ISteamClient
{
public:
	virtual HSteamPipe CreateSteamPipe(  ) { return 1; }
	virtual bool BReleaseSteamPipe( HSteamPipe hSteamPipe ) { return true; }
	virtual HSteamUser ConnectToGlobalUser( HSteamPipe hSteamPipe ) { return 1; }
	virtual HSteamUser CreateLocalUser( HSteamPipe *phSteamPipe, EAccountType eAccountType ) { if ( phSteamPipe ) *phSteamPipe = 1; return 1; }
	virtual void ReleaseUser( HSteamPipe hSteamPipe, HSteamUser hUser ) {  }
	virtual ISteamUser * GetISteamUser( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamUser; }
	virtual ISteamGameServer * GetISteamGameServer( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamGameServer; }
	virtual void SetLocalIPBinding( uint32 unIP, uint16 usPort ) {  }
	virtual ISteamFriends * GetISteamFriends( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamFriends; }
	virtual ISteamUtils * GetISteamUtils( HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamUtils; }
	virtual ISteamMatchmaking * GetISteamMatchmaking( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamMatchmaking; }
	virtual ISteamMatchmakingServers * GetISteamMatchmakingServers( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamMatchmakingServers; }
	virtual void * GetISteamGenericInterface( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { return LookupGenericInterface( pchVersion ); }
	virtual ISteamUserStats * GetISteamUserStats( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamUserStats; }
	virtual ISteamGameServerStats * GetISteamGameServerStats( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamGameServerStats; }
	virtual ISteamApps * GetISteamApps( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamApps; }
	virtual ISteamNetworking * GetISteamNetworking( HSteamUser hSteamUser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamNetworking; }
	virtual ISteamRemoteStorage * GetISteamRemoteStorage( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamRemoteStorage; }
	virtual ISteamScreenshots * GetISteamScreenshots( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamScreenshots; }
	virtual void RunFrame(  ) {  }
	virtual uint32 GetIPCCallCount(  ) { return ++g_IPCCallCount; }
	virtual void SetWarningMessageHook( SteamAPIWarningMessageHook_t pFunction ) {  }
	virtual bool BShutdownIfAllPipesClosed(  ) { return false; }
	virtual ISteamHTTP * GetISteamHTTP( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamHTTP; }
	virtual ISteamUnifiedMessages * GetISteamUnifiedMessages( HSteamUser hSteamuser, HSteamPipe hSteamPipe, const char *pchVersion ) { return &g_SteamUnifiedMessages; }
};

CSteamClientOffline g_SteamClient;
CSteamUserOffline g_SteamUser;
CSteamFriendsOffline g_SteamFriends;
CSteamUtilsOffline g_SteamUtils;
CSteamAppsOffline g_SteamApps;
CSteamMatchmakingOffline g_SteamMatchmaking;
CSteamMatchmakingServersOffline g_SteamMatchmakingServers;
CSteamUserStatsOffline g_SteamUserStats;
CSteamNetworkingOffline g_SteamNetworking;
CSteamRemoteStorageOffline g_SteamRemoteStorage;
CSteamGameCoordinatorOffline g_SteamGameCoordinator;
CSteamHTTPOffline g_SteamHTTP;
CSteamScreenshotsOffline g_SteamScreenshots;
CSteamGameServerOffline g_SteamGameServer;
CSteamGameServerStatsOffline g_SteamGameServerStats;
CSteamUnifiedMessagesOffline g_SteamUnifiedMessages;
CSteamContentServerOffline g_SteamContentServer;

static void *LookupGenericInterface( const char *pchVersion )
{
	if ( !pchVersion ) return NULL;
	if ( strstr( pchVersion, "SteamGameCoordinator" ) ) return &g_SteamGameCoordinator;
	if ( strstr( pchVersion, "SteamUserStats" ) || strstr( pchVersion, "STEAMUSERSTATS" ) ) return &g_SteamUserStats;
	if ( strstr( pchVersion, "SteamUser" ) ) return &g_SteamUser;
	if ( strstr( pchVersion, "SteamFriends" ) ) return &g_SteamFriends;
	if ( strstr( pchVersion, "SteamUtils" ) ) return &g_SteamUtils;
	if ( strstr( pchVersion, "SteamApps" ) || strstr( pchVersion, "STEAMAPPS" ) ) return &g_SteamApps;
	if ( strstr( pchVersion, "SteamMatchMakingServers" ) ) return &g_SteamMatchmakingServers;
	if ( strstr( pchVersion, "SteamMatchMaking" ) ) return &g_SteamMatchmaking;
	if ( strstr( pchVersion, "SteamNetworking" ) ) return &g_SteamNetworking;
	if ( strstr( pchVersion, "SteamRemoteStorage" ) || strstr( pchVersion, "STEAMREMOTESTORAGE" ) ) return &g_SteamRemoteStorage;
	if ( strstr( pchVersion, "SteamHTTP" ) || strstr( pchVersion, "STEAMHTTP" ) ) return &g_SteamHTTP;
	if ( strstr( pchVersion, "SteamScreenshots" ) || strstr( pchVersion, "STEAMSCREENSHOTS" ) ) return &g_SteamScreenshots;
	if ( strstr( pchVersion, "SteamUnifiedMessages" ) || strstr( pchVersion, "STEAMUNIFIEDMESSAGES" ) ) return &g_SteamUnifiedMessages;
	if ( strstr( pchVersion, "SteamGameServerStats" ) ) return &g_SteamGameServerStats;
	if ( strstr( pchVersion, "SteamGameServer" ) ) return &g_SteamGameServer;
	if ( strstr( pchVersion, "SteamContentServer" ) ) return &g_SteamContentServer;
	if ( strstr( pchVersion, "SteamClient" ) ) return &g_SteamClient;
	return NULL;
}

extern "C" {

ISteamClient *g_pSteamClientGameServer = &g_SteamClient;

bool SteamAPI_Init() { return true; }
bool SteamAPI_InitSafe() { return true; }
void SteamAPI_Shutdown() {}
bool SteamAPI_IsSteamRunning() { return true; }
bool SteamAPI_RestartAppIfNecessary( uint32 ) { return false; }
const char *SteamAPI_GetSteamInstallPath() { return "."; }
void SteamAPI_RunCallbacks() {}
void SteamAPI_RegisterCallback( CCallbackBase *, int ) {}
void SteamAPI_UnregisterCallback( CCallbackBase * ) {}
void SteamAPI_RegisterCallResult( CCallbackBase *, SteamAPICall_t ) {}
void SteamAPI_UnregisterCallResult( CCallbackBase *, SteamAPICall_t ) {}
void SteamAPI_SetBreakpadAppID( uint32 ) {}
void SteamAPI_SetMiniDumpComment( const char * ) {}
void SteamAPI_SetTryCatchCallbacks( bool ) {}
void SteamAPI_UseBreakpadCrashHandler( const char *, const char *, const char *, bool, void *, PFNPreMinidumpCallback ) {}
void SteamAPI_WriteMiniDump( uint32, void *, uint32 ) {}

HSteamPipe GetHSteamPipe() { return 1; }
HSteamUser GetHSteamUser() { return 1; }
HSteamPipe SteamAPI_GetHSteamPipe() { return 1; }
HSteamUser SteamAPI_GetHSteamUser() { return 1; }
HSteamUser Steam_GetHSteamUserCurrent() { return 1; }
void Steam_RegisterInterfaceFuncs( void * ) {}
void Steam_RunCallbacks( HSteamPipe, bool ) {}

ISteamClient *SteamClient() { return &g_SteamClient; }
ISteamUser *SteamUser() { return &g_SteamUser; }
ISteamFriends *SteamFriends() { return &g_SteamFriends; }
ISteamUtils *SteamUtils() { return &g_SteamUtils; }
ISteamApps *SteamApps() { return &g_SteamApps; }
ISteamMatchmaking *SteamMatchmaking() { return &g_SteamMatchmaking; }
ISteamMatchmakingServers *SteamMatchmakingServers() { return &g_SteamMatchmakingServers; }
ISteamUserStats *SteamUserStats() { return &g_SteamUserStats; }
ISteamNetworking *SteamNetworking() { return &g_SteamNetworking; }
ISteamRemoteStorage *SteamRemoteStorage() { return &g_SteamRemoteStorage; }
ISteamScreenshots *SteamScreenshots() { return &g_SteamScreenshots; }
ISteamHTTP *SteamHTTP() { return &g_SteamHTTP; }
ISteamUnifiedMessages *SteamUnifiedMessages() { return &g_SteamUnifiedMessages; }

ISteamGameServer *SteamGameServer() { return &g_SteamGameServer; }
ISteamUtils *SteamGameServerUtils() { return &g_SteamUtils; }
ISteamNetworking *SteamGameServerNetworking() { return &g_SteamNetworking; }
ISteamGameServerStats *SteamGameServerStats() { return &g_SteamGameServerStats; }
ISteamHTTP *SteamGameServerHTTP() { return &g_SteamHTTP; }
ISteamApps *SteamGameServerApps() { return &g_SteamApps; }

bool SteamGameServer_Init( uint32, uint16, uint16, uint16, EServerMode, const char * ) { return true; }
bool SteamGameServer_InitSafe( uint32, uint16, uint16, uint16, EServerMode, const char * ) { return true; }
void SteamGameServer_Shutdown() {}
void SteamGameServer_RunCallbacks() {}
bool SteamGameServer_BSecure() { return false; }
uint64 SteamGameServer_GetSteamID() { return 0x0140000100000001ULL; }
HSteamPipe SteamGameServer_GetHSteamPipe() { return 1; }
HSteamUser SteamGameServer_GetHSteamUser() { return 1; }
uint32 SteamGameServer_GetIPCCallCount() { return ++g_IPCCallCount; }

ISteamContentServer *SteamContentServer() { return &g_SteamContentServer; }
ISteamUtils *SteamContentServerUtils() { return &g_SteamUtils; }
bool SteamContentServer_Init( uint32, uint16, uint16 ) { return true; }
void SteamContentServer_RunCallbacks() {}
void SteamContentServer_Shutdown() {}

void *SteamInternal_CreateInterface( const char *ver )
{
	return g_SteamClient.GetISteamGenericInterface( 1, 1, ver );
}
void *SteamInternal_FindOrCreateUserInterface( HSteamUser hSteamUser, const char *pszVersion )
{
	return g_SteamClient.GetISteamGenericInterface( hSteamUser, 1, pszVersion );
}
void *SteamInternal_ContextInit( void *pContextInitData )
{
	if ( !pContextInitData )
		return NULL;
	struct ContextInitData_t { void (*pFn)( void * ); uintptr_t counter; void *ctx[1]; };
	ContextInitData_t *p = (ContextInitData_t *)pContextInitData;
	if ( p->counter == 0 )
	{
		p->counter = 1;
		if ( p->pFn )
			p->pFn( p->ctx );
	}
	return p->ctx;
}

} // extern "C"
