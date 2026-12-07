// Post-2013 global VScript helpers for L4D2 server parity.
#ifndef VSCRIPT_GLOBAL_PARITY_L4D2_H
#define VSCRIPT_GLOBAL_PARITY_L4D2_H

#include <time.h>
#include "shake.h"
#include "engine/ienginesound.h"
#include "director_versus.h"
#include "director_survival.h"
#include "director_scavenge.h"
#include "director_challenge.h"
#include "triggers.h"
#include "netpropmanager_l4d2.h"
#include "entityoutputs_l4d2.h"

static void Script_ClientPrint( HSCRIPT hPlayer, int iDest, const char *pszMessage )
{
	if ( !pszMessage )
		return;
	if ( !hPlayer )
	{
		UTIL_ClientPrintAll( iDest, pszMessage );
		return;
	}
	CBasePlayer *pPlayer = ToBasePlayer( ToEnt( hPlayer ) );
	if ( pPlayer )
	{
		ClientPrint( pPlayer, iDest, pszMessage );
	}
}

static void ScriptEmitAmbientSoundOn( const char *pszSoundName, float flVolume, int iSoundLevel, int iPitch, HSCRIPT hEnt )
{
	CBaseEntity *pEnt = ToEnt( hEnt );
	if ( !pEnt || !pszSoundName )
		return;
	enginesound->EmitAmbientSound( pszSoundName, flVolume, iPitch, 0, 0.0f );
}

static void ScriptStopAmbientSoundOn( const char *pszSoundName, HSCRIPT hEnt )
{
	CBaseEntity *pEnt = ToEnt( hEnt );
	if ( !pEnt || !pszSoundName )
		return;
	pEnt->StopSound( pszSoundName );
}

static void Script_SetFakeClientConVarValue( HSCRIPT hPlayer, const char *pszCvar, const char *pszValue )
{
	CBaseEntity *pEnt = ToEnt( hPlayer );
	if ( pEnt && pEnt->edict() && pszCvar && pszValue )
	{
		engine->SetFakeClientConVarValue( pEnt->edict(), pszCvar, pszValue );
	}
}

static void Script_ScreenShake( const Vector &vecCenter, float flAmplitude, float flFrequency, float flDuration, float flRadius, int eCommand, bool bAirShake )
{
	UTIL_ScreenShake( vecCenter, flAmplitude, flFrequency, flDuration, flRadius, (ShakeCommand_t)eCommand, bAirShake );
}

static void Script_ScreenFade( HSCRIPT hPlayer, int r, int g, int b, int a, float flFadeTime, float flFadeHold, int flags )
{
	color32 clr;
	clr.r = (byte)clamp( r, 0, 255 );
	clr.g = (byte)clamp( g, 0, 255 );
	clr.b = (byte)clamp( b, 0, 255 );
	clr.a = (byte)clamp( a, 0, 255 );
	if ( !hPlayer )
	{
		UTIL_ScreenFadeAll( clr, flFadeTime, flFadeHold, flags );
		return;
	}
	CBaseEntity *pEnt = ToEnt( hPlayer );
	if ( pEnt )
	{
		UTIL_ScreenFade( pEnt, clr, flFadeTime, flFadeHold, flags );
	}
}

static int Script_PrecacheModel( const char *pszModelName )
{
	return pszModelName ? CBaseEntity::PrecacheModel( pszModelName ) : 0;
}

static bool Script_PrecacheSound( const char *pszSoundName )
{
	return pszSoundName ? CBaseEntity::PrecacheScriptSound( pszSoundName ) : false;
}

static bool Script_IsModelPrecached( const char *pszModelName )
{
	return pszModelName ? engine->IsModelPrecached( pszModelName ) : false;
}

static int Script_GetModelIndex( const char *pszModelName )
{
	return pszModelName ? modelinfo->GetModelIndex( pszModelName ) : -1;
}

static bool Script_IsDedicatedServer()
{
	return engine->IsDedicatedServer();
}

static HSCRIPT Script_GetListenServerHost()
{
	return ToHScript( UTIL_GetListenServerHost() );
}

static float Script_GetSoundDuration( const char *pszSoundName, const char *pszActorModelName )
{
	return pszSoundName ? CBaseEntity::GetSoundDuration( pszSoundName, pszActorModelName ) : 0.0f;
}

static bool Script_IsSoundPrecached( const char *pszSoundName )
{
	return pszSoundName ? enginesound->IsSoundPrecached( pszSoundName ) : false;
}

static bool Script_HasPlayerControlledZombies()
{
	return CTerrorGameRules::HasPlayerControlledZombies();
}

static void Script_GetLocalTime( HSCRIPT hTable )
{
	if ( !hTable || !g_pScriptVM )
		return;
	time_t now = time( NULL );
	struct tm lt;
#ifdef _WIN32
	localtime_s( &lt, &now );
#else
	localtime_r( &now, &lt );
#endif
	g_pScriptVM->SetValue( hTable, "second", lt.tm_sec );
	g_pScriptVM->SetValue( hTable, "minute", lt.tm_min );
	g_pScriptVM->SetValue( hTable, "hour", lt.tm_hour );
	g_pScriptVM->SetValue( hTable, "day", lt.tm_mday );
	g_pScriptVM->SetValue( hTable, "month", lt.tm_mon + 1 );
	g_pScriptVM->SetValue( hTable, "year", lt.tm_year + 1900 );
	g_pScriptVM->SetValue( hTable, "dayofweek", lt.tm_wday );
	g_pScriptVM->SetValue( hTable, "dayofyear", lt.tm_yday );
	g_pScriptVM->SetValue( hTable, "daylightsavings", lt.tm_isdst );
}

static void Script_ForceVersusStart()
{
	if ( TheDirector && TheDirector->GetVersusMode() )
	{
		TheDirector->GetVersusMode()->ForceVersusStart();
	}
}

static void Script_ForceSurvivalStart()
{
	if ( TheDirector && TheDirector->GetSurvivalMode() )
	{
		TheDirector->GetSurvivalMode()->OnSurvivalRoundStarted( CDirectorSurvivalMode::SURVIVAL_TRIGGER_FINALE, true );
	}
}

static void Script_ForceScavengeStart()
{
	if ( TheDirector && TheDirector->GetScavengeMode() )
	{
		TheDirector->GetScavengeMode()->OnEndRoundSetupTime();
	}
}

static bool Script_IsMissionFinalMap()
{
	return CTerrorGameRules::IsMissionFinalMap();
}

static HSCRIPT Script_FindRescueAreaTrigger()
{
	if ( !TheDirector || !TheDirector->GetChallengeMode() )
		return NULL;
	return ToHScript( TheDirector->GetChallengeMode()->FindRescueAreaTrigger() );
}

static int Script_GetDifficulty()
{
	return (int)GetDifficulty();
}

static const char *Script_GetDifficultyString()
{
	return GetDifficultyString( GetDifficulty() );
}

static int Script_GetScavengeItemsGoal()
{
	return TerrorGameRules() ? TerrorGameRules()->GetScavengeItemsGoal() : 0;
}

static int Script_GetScavengeItemsRemaining()
{
	return TerrorGameRules() ? TerrorGameRules()->GetScavengeItemsRemaining() : 0;
}

static void Script_SetScavengeItemsGoal( int nGoal )
{
	if ( TerrorGameRules() )
	{
		TerrorGameRules()->SetScavengeItemsGoal( nGoal );
	}
}

static void Script_SetScavengeItemsRemaining( int nRem )
{
	if ( TerrorGameRules() )
	{
		TerrorGameRules()->SetScavengeItemsRemaining( nRem );
	}
}

static bool Script_HasConfigurableDifficultySetting()
{
	return CTerrorGameRules::HasConfigurableDifficultySetting();
}

static void RegisterL4D2GlobalVScriptParity()
{
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_ClientPrint, "ClientPrint", "Print a client message" );
	ScriptRegisterFunctionNamed( g_pScriptVM, ScriptEmitAmbientSoundOn, "EmitAmbientSoundOn", "Play named ambient sound on an entity." );
	ScriptRegisterFunctionNamed( g_pScriptVM, ScriptStopAmbientSoundOn, "StopAmbientSoundOn", "Stop named ambient sound on an entity." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_SetFakeClientConVarValue, "SetFakeClientConVarValue", "Sets a USERINFO client ConVar for a fakeclient" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_ScreenShake, "ScreenShake", "Start a screenshake with the following parameters. vecCenter, flAmplitude, flFrequency, flDuration, flRadius, eCommand( SHAKE_START = 0, SHAKE_STOP = 1 ), bAirShake" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_ScreenFade, "ScreenFade", "Start a screenfade with the following parameters. player, red, green, blue, alpha, flFadeTime, flFadeHold, flags" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_PrecacheModel, "PrecacheModel", "Precache a model." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_PrecacheSound, "PrecacheSound", "Precache a sound." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_IsModelPrecached, "IsModelPrecached", "Checks if the modelname is precached." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_GetModelIndex, "GetModelIndex", "Returns the index of the named model." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_IsDedicatedServer, "IsDedicatedServer", "Returns true if this server is a dedicated server." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_GetListenServerHost, "GetListenServerHost", "Get the local player on a listen server." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_GetSoundDuration, "GetSoundDuration", "Returns float duration of the sound. Takes soundname and optional actormodelname." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_IsSoundPrecached, "IsSoundPrecached", "Takes a sound name" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_HasPlayerControlledZombies, "HasPlayerControlledZombies", "Does the current game mode have humans playing as zombies?" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_GetLocalTime, "LocalTime", "Fills out a table with the local time (second, minute, hour, day, month, year, dayofweek, dayofyear, daylightsavings)" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_ForceVersusStart, "ForceVersusStart", "Starts the versus round, even if the survivors haven't left the safe room" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_ForceSurvivalStart, "ForceSurvivalStart", "Starts the survival round, even if the survivors haven't activated the radio" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_ForceScavengeStart, "ForceScavengeStart", "Starts the scavenge round, even if the setup timer hasn't elapsed" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_IsMissionFinalMap, "IsMissionFinalMap", "True if the current map is the final map of the campaign" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_FindRescueAreaTrigger, "FindRescueAreaTrigger", "Returns the trigger for the rescue area" );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_GetDifficulty, "GetDifficulty", "Returns the current difficulty as a numeric value." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_GetDifficultyString, "GetDifficultyString", "Returns the current difficulty as a string." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_GetScavengeItemsGoal, "GetScavengeItemsGoal", "Returns number of Scavenge items needed." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_GetScavengeItemsRemaining, "GetScavengeItemsRemaining", "Returns number of Scavenge items remaining." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_SetScavengeItemsGoal, "SetScavengeItemsGoal", "Set the number of Scavenge items needed." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_SetScavengeItemsRemaining, "SetScavengeItemsRemaining", "Set the number of Scavenge items remaining." );
	ScriptRegisterFunctionNamed( g_pScriptVM, Script_HasConfigurableDifficultySetting, "HasConfigurableDifficultySetting", "Returns true if the mode has more than a single difficulty." );
	g_pScriptVM->RegisterInstance( &g_NetPropManager, "NetProps" );
	g_pScriptVM->RegisterInstance( &g_ScriptEntityOutputs, "EntityOutputs" );
}

#endif // VSCRIPT_GLOBAL_PARITY_L4D2_H
