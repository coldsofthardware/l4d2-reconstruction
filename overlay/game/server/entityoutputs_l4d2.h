//========= L4D2 2020 VScript Parity: EntityOutputs singleton =================//
//
// Shared Windows/Linux implementation of the CScriptEntityOutputs ("EntityOutputs")
// VScript singleton introduced in L4D2 2020 (Anniversary Update) and used by
// official campaign scripts such as anv_mapfixes.nuc (c14m1_junkyard).
//
//=============================================================================//

#ifndef ENTITYOUTPUTS_L4D2_H
#define ENTITYOUTPUTS_L4D2_H

#ifdef _WIN32
#pragma once
#endif

#include "entityoutput.h"

class CScriptEntityOutputs
{
private:
	static CBaseEntityOutput *FindOutput( CBaseEntity *pEntity, const char *szOutputName )
	{
		if ( !pEntity || !szOutputName || !szOutputName[0] )
			return NULL;

		for ( datamap_t *dmap = pEntity->GetDataDescMap(); dmap != NULL; dmap = dmap->baseMap )
		{
			for ( int i = 0; i < dmap->dataNumFields; ++i )
			{
				const typedescription_t &td = dmap->dataDesc[i];
				if ( ( td.flags & FTYPEDESC_OUTPUT ) && td.externalName && Q_stricmp( td.externalName, szOutputName ) == 0 )
				{
					return reinterpret_cast< CBaseEntityOutput * >(
						reinterpret_cast< char * >( pEntity ) + td.fieldOffset );
				}
			}
		}
		return NULL;
	}

public:
	int GetNumElements( HSCRIPT hEntity, const char *szOutputName )
	{
		CBaseEntityOutput *pOut = FindOutput( ToEnt( hEntity ), szOutputName );
		return pOut ? pOut->NumberOfElements() : 0;
	}

	void GetOutputTable( HSCRIPT hEntity, const char *szOutputName, HSCRIPT hTable, int element )
	{
		if ( !hTable || !g_pScriptVM )
			return;
		CBaseEntityOutput *pOut = FindOutput( ToEnt( hEntity ), szOutputName );
		if ( !pOut || element < 0 )
			return;

		int idx = 0;
		for ( CEventAction *ev = pOut->GetFirstAction(); ev != NULL; ev = ev->m_pNext, ++idx )
		{
			if ( idx == element )
			{
				g_pScriptVM->SetValue( hTable, "target", STRING( ev->m_iTarget ) );
				g_pScriptVM->SetValue( hTable, "input", STRING( ev->m_iTargetInput ) );
				g_pScriptVM->SetValue( hTable, "parameter", STRING( ev->m_iParameter ) );
				g_pScriptVM->SetValue( hTable, "delay", ev->m_flDelay );
				g_pScriptVM->SetValue( hTable, "times_to_fire", ev->m_nTimesToFire );
				return;
			}
		}
	}

	bool HasOutput( HSCRIPT hEntity, const char *szOutputName )
	{
		return FindOutput( ToEnt( hEntity ), szOutputName ) != NULL;
	}

	bool HasAction( HSCRIPT hEntity, const char *szOutputName, const char *szTarget )
	{
		CBaseEntityOutput *pOut = FindOutput( ToEnt( hEntity ), szOutputName );
		if ( !pOut )
			return false;
		if ( !szTarget || !szTarget[0] )
			return pOut->GetFirstAction() != NULL;
		for ( CEventAction *ev = pOut->GetFirstAction(); ev != NULL; ev = ev->m_pNext )
		{
			if ( Q_stricmp( STRING( ev->m_iTarget ), szTarget ) == 0 )
				return true;
		}
		return false;
	}

	void AddOutput( HSCRIPT hEntity, const char *szOutputName, const char *szTarget, const char *szInput, const char *szParameter, float flDelay, int nTimesToFire )
	{
		CBaseEntityOutput *pOut = FindOutput( ToEnt( hEntity ), szOutputName );
		if ( !pOut || !szTarget || !szInput )
			return;

		CEventAction *ev = new CEventAction( NULL );
		ev->m_iTarget = AllocPooledString( szTarget );
		ev->m_iTargetInput = AllocPooledString( szInput );
		ev->m_iParameter = AllocPooledString( szParameter ? szParameter : "" );
		ev->m_flDelay = flDelay;
		ev->m_nTimesToFire = nTimesToFire;
		pOut->AddEventAction( ev );
	}

	void RemoveOutput( HSCRIPT hEntity, const char *szOutputName, const char *szTarget, const char *szInput, const char *szParameter )
	{
		CBaseEntityOutput *pOut = FindOutput( ToEnt( hEntity ), szOutputName );
		if ( !pOut )
			return;

		CEventAction *ev = pOut->GetFirstAction();
		while ( ev != NULL )
		{
			CEventAction *pNext = ev->m_pNext;
			bool matchTarget = ( !szTarget || !szTarget[0] || Q_stricmp( STRING( ev->m_iTarget ), szTarget ) == 0 );
			bool matchInput = ( !szInput || !szInput[0] || Q_stricmp( STRING( ev->m_iTargetInput ), szInput ) == 0 );
			bool matchParam = ( !szParameter || !szParameter[0] || Q_stricmp( STRING( ev->m_iParameter ), szParameter ) == 0 );
			if ( matchTarget && matchInput && matchParam )
			{
				pOut->RemoveEventAction( ev );
			}
			ev = pNext;
		}
	}
};

static CScriptEntityOutputs g_ScriptEntityOutputs;

BEGIN_SCRIPTDESC_ROOT( CScriptEntityOutputs, SCRIPT_SINGLETON "Used to access entity I/O outputs" )
	DEFINE_SCRIPTFUNC( GetNumElements, "Returns the number of array elements in an entity output" )
	DEFINE_SCRIPTFUNC( GetOutputTable, "Returns a table containing the output's target, input, parameter, delay, and times_to_fire" )
	DEFINE_SCRIPTFUNC( HasOutput, "Returns true if the entity has the named output" )
	DEFINE_SCRIPTFUNC( HasAction, "Returns true if the entity output has an action targeting the given entity" )
	DEFINE_SCRIPTFUNC( AddOutput, "Adds a new output connection to an entity" )
	DEFINE_SCRIPTFUNC( RemoveOutput, "Removes matching output connections from an entity" )
END_SCRIPTDESC()

#endif // ENTITYOUTPUTS_L4D2_H
