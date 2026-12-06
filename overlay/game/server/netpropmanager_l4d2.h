// Clean CNetPropManager ("NetProps") implementation for L4D2 VScript parity.
// Walks CBaseEntity SendTable (networked props) and datamap_t (data fields).
#ifndef NETPROPMANAGER_L4D2_H
#define NETPROPMANAGER_L4D2_H

#include "baseentity.h"
#include "dt_send.h"
#include "datamap.h"
#include "server_class.h"
#include "vscript_server.h"

class CNetPropManager
{
public:
	int GetPropInt( HSCRIPT hEnt, const char *pszProp ) { return GetPropIntArray( hEnt, pszProp, 0 ); }
	float GetPropFloat( HSCRIPT hEnt, const char *pszProp ) { return GetPropFloatArray( hEnt, pszProp, 0 ); }
	const Vector &GetPropVector( HSCRIPT hEnt, const char *pszProp ) { return GetPropVectorArray( hEnt, pszProp, 0 ); }
	HSCRIPT GetPropEntity( HSCRIPT hEnt, const char *pszProp ) { return GetPropEntityArray( hEnt, pszProp, 0 ); }
	const char *GetPropString( HSCRIPT hEnt, const char *pszProp ) { return GetPropStringArray( hEnt, pszProp, 0 ); }

	void SetPropInt( HSCRIPT hEnt, const char *pszProp, int val ) { SetPropIntArray( hEnt, pszProp, val, 0 ); }
	void SetPropFloat( HSCRIPT hEnt, const char *pszProp, float val ) { SetPropFloatArray( hEnt, pszProp, val, 0 ); }
	void SetPropVector( HSCRIPT hEnt, const char *pszProp, const Vector &val ) { SetPropVectorArray( hEnt, pszProp, val, 0 ); }
	void SetPropEntity( HSCRIPT hEnt, const char *pszProp, HSCRIPT hVal ) { SetPropEntityArray( hEnt, pszProp, hVal, 0 ); }
	void SetPropString( HSCRIPT hEnt, const char *pszProp, const char *val ) { SetPropStringArray( hEnt, pszProp, val, 0 ); }

	int GetPropIntArray( HSCRIPT hEnt, const char *pszProp, int element )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, element, info ) )
			return 0;
		const char *pAddr = (const char *)pEnt + info.offset;
		if ( info.size == 1 ) return *(const uint8 *)pAddr;
		if ( info.size == 2 ) return *(const int16 *)pAddr;
		return *(const int *)pAddr;
	}

	float GetPropFloatArray( HSCRIPT hEnt, const char *pszProp, int element )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, element, info ) )
			return 0.0f;
		return *(const float *)((const char *)pEnt + info.offset);
	}

	const Vector &GetPropVectorArray( HSCRIPT hEnt, const char *pszProp, int element )
	{
		static Vector s_vec;
		s_vec = vec3_origin;
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( pEnt && FindProp( pEnt, pszProp, element, info ) )
		{
			s_vec = *(const Vector *)((const char *)pEnt + info.offset);
		}
		return s_vec;
	}

	HSCRIPT GetPropEntityArray( HSCRIPT hEnt, const char *pszProp, int element )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, element, info ) )
			return NULL;
		const EHANDLE *pHandle = (const EHANDLE *)((const char *)pEnt + info.offset);
		return ToHScript( pHandle->Get() );
	}

	const char *GetPropStringArray( HSCRIPT hEnt, const char *pszProp, int element )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, element, info ) )
			return "";
		const char *pAddr = (const char *)pEnt + info.offset;
		if ( info.isStringT )
		{
			return STRING( *(const string_t *)pAddr );
		}
		return pAddr;
	}

	void SetPropIntArray( HSCRIPT hEnt, const char *pszProp, int val, int element )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, element, info ) )
			return;
		char *pAddr = (char *)pEnt + info.offset;
		if ( info.size == 1 ) *(uint8 *)pAddr = (uint8)val;
		else if ( info.size == 2 ) *(int16 *)pAddr = (int16)val;
		else *(int *)pAddr = val;
		pEnt->NetworkStateChanged();
	}

	void SetPropFloatArray( HSCRIPT hEnt, const char *pszProp, float val, int element )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, element, info ) )
			return;
		*(float *)((char *)pEnt + info.offset) = val;
		pEnt->NetworkStateChanged();
	}

	void SetPropVectorArray( HSCRIPT hEnt, const char *pszProp, const Vector &val, int element )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, element, info ) )
			return;
		*(Vector *)((char *)pEnt + info.offset) = val;
		pEnt->NetworkStateChanged();
	}

	void SetPropEntityArray( HSCRIPT hEnt, const char *pszProp, HSCRIPT hVal, int element )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, element, info ) )
			return;
		EHANDLE *pHandle = (EHANDLE *)((char *)pEnt + info.offset);
		pHandle->Set( ToEnt( hVal ) );
		pEnt->NetworkStateChanged();
	}

	void SetPropStringArray( HSCRIPT hEnt, const char *pszProp, const char *val, int element )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, element, info ) || !val )
			return;
		char *pAddr = (char *)pEnt + info.offset;
		if ( info.isStringT )
		{
			*(string_t *)pAddr = AllocPooledString( val );
		}
		else if ( info.size > 0 )
		{
			V_strncpy( pAddr, val, info.size );
		}
		pEnt->NetworkStateChanged();
	}

	int GetPropArraySize( HSCRIPT hEnt, const char *pszProp )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, 0, info ) )
			return -1;
		return info.arraySize;
	}

	bool HasProp( HSCRIPT hEnt, const char *pszProp )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		return pEnt && FindProp( pEnt, pszProp, 0, info );
	}

	const char *GetPropType( HSCRIPT hEnt, const char *pszProp )
	{
		PropInfo_t info;
		CBaseEntity *pEnt = ToEnt( hEnt );
		if ( !pEnt || !FindProp( pEnt, pszProp, 0, info ) )
			return NULL;
		return info.typeName;
	}

private:
	struct PropInfo_t
	{
		int offset;
		int size;
		int arraySize;
		bool isStringT;
		const char *typeName;
	};

	static const char *SendPropTypeName( SendPropType t )
	{
		switch ( t )
		{
		case DPT_Int: return "integer";
		case DPT_Float: return "float";
		case DPT_Vector: return "Vector";
		case DPT_VectorXY: return "Vector";
		case DPT_String: return "string";
		case DPT_Array: return "array";
		case DPT_DataTable: return "table";
		default: return "unknown";
		}
	}

	static bool SearchSendTable( SendTable *pTable, const char *pszProp, int element, int baseOffset, PropInfo_t &out )
	{
		if ( !pTable )
			return false;
		for ( int i = 0; i < pTable->GetNumProps(); ++i )
		{
			SendProp *pProp = pTable->GetProp( i );
			const char *pName = pProp->GetName();
			if ( !pName )
				continue;

			if ( pProp->GetType() == DPT_DataTable )
			{
				SendTable *pSub = pProp->GetDataTable();
				if ( V_stricmp( pName, pszProp ) == 0 && pSub && element >= 0 && element < pSub->GetNumProps() )
				{
					SendProp *pElem = pSub->GetProp( element );
					out.offset = baseOffset + pProp->GetOffset() + pElem->GetOffset();
					out.size = ( pElem->GetType() == DPT_String ) ? DT_MAX_STRING_BUFFERSIZE : 4;
					out.arraySize = pSub->GetNumProps();
					out.isStringT = false;
					out.typeName = SendPropTypeName( pElem->GetType() );
					return true;
				}
				if ( SearchSendTable( pSub, pszProp, element, baseOffset + pProp->GetOffset(), out ) )
					return true;
			}
			else if ( V_stricmp( pName, pszProp ) == 0 )
			{
				if ( pProp->GetType() == DPT_Array )
				{
					if ( element < 0 || element >= pProp->GetNumElements() )
						return false;
					int stride = pProp->GetElementStride();
					out.offset = baseOffset + pProp->GetOffset() + element * stride;
					out.size = stride;
					out.arraySize = pProp->GetNumElements();
					out.isStringT = false;
					out.typeName = pProp->GetArrayProp() ? SendPropTypeName( pProp->GetArrayProp()->GetType() ) : "array";
					return true;
				}
				if ( element != 0 )
					return false;
				out.offset = baseOffset + pProp->GetOffset();
				out.size = ( pProp->GetType() == DPT_String ) ? DT_MAX_STRING_BUFFERSIZE : 4;
				out.arraySize = 1;
				out.isStringT = false;
				out.typeName = SendPropTypeName( pProp->GetType() );
				return true;
			}
		}
		return false;
	}

	static bool SearchDataMap( datamap_t *pMap, const char *pszProp, int element, PropInfo_t &out )
	{
		while ( pMap )
		{
			for ( int i = 0; i < pMap->dataNumFields; ++i )
			{
				typedescription_t &td = pMap->dataDesc[i];
				if ( !td.fieldName )
					continue;
				if ( V_stricmp( td.fieldName, pszProp ) == 0 )
				{
					int count = ( td.fieldSize > 0 ) ? td.fieldSize : 1;
					if ( element < 0 || element >= count )
						return false;
					int elemSize = ( count > 0 && td.fieldSizeInBytes > 0 ) ? ( td.fieldSizeInBytes / count ) : 4;
					out.offset = td.fieldOffset + element * elemSize;
					out.size = ( td.fieldType == FIELD_CHARACTER ) ? td.fieldSizeInBytes : elemSize;
					out.arraySize = count;
					out.isStringT = ( td.fieldType == FIELD_STRING || td.fieldType == FIELD_MODELNAME || td.fieldType == FIELD_SOUNDNAME );
					switch ( td.fieldType )
					{
					case FIELD_FLOAT: case FIELD_TIME: out.typeName = "float"; break;
					case FIELD_VECTOR: case FIELD_POSITION_VECTOR: out.typeName = "Vector"; break;
					case FIELD_STRING: case FIELD_CHARACTER: case FIELD_MODELNAME: case FIELD_SOUNDNAME: out.typeName = "string"; break;
					case FIELD_EHANDLE: case FIELD_CLASSPTR: out.typeName = "instance"; break;
					default: out.typeName = "integer"; break;
					}
					return true;
				}
			}
			pMap = pMap->baseMap;
		}
		return false;
	}

	static bool FindProp( CBaseEntity *pEnt, const char *pszProp, int element, PropInfo_t &out )
	{
		if ( !pEnt || !pszProp || !*pszProp )
			return false;
		if ( ServerClass *pSC = pEnt->GetServerClass() )
		{
			if ( SearchSendTable( pSC->m_pTable, pszProp, element, 0, out ) )
				return true;
		}
		return SearchDataMap( pEnt->GetDataDescMap(), pszProp, element, out );
	}
};

BEGIN_SCRIPTDESC_ROOT( CNetPropManager, "Allows reading and updating the network properties of an entity" )
	DEFINE_SCRIPTFUNC( GetPropInt, "Returns the value of an integer network property" )
	DEFINE_SCRIPTFUNC( GetPropFloat, "Returns the value of a float network property" )
	DEFINE_SCRIPTFUNC( GetPropVector, "Returns the value of a vector network property" )
	DEFINE_SCRIPTFUNC( GetPropEntity, "Returns the value of an entity network property" )
	DEFINE_SCRIPTFUNC( GetPropString, "Returns the value of a string network property" )
	DEFINE_SCRIPTFUNC( SetPropInt, "Sets the value of an integer network property" )
	DEFINE_SCRIPTFUNC( SetPropFloat, "Sets the value of a float network property" )
	DEFINE_SCRIPTFUNC( SetPropVector, "Sets the value of a vector network property" )
	DEFINE_SCRIPTFUNC( SetPropEntity, "Sets the value of an entity network property" )
	DEFINE_SCRIPTFUNC( SetPropString, "Sets the value of a string network property" )
	DEFINE_SCRIPTFUNC( GetPropIntArray, "Returns the value of an element in an integer network property array" )
	DEFINE_SCRIPTFUNC( GetPropFloatArray, "Returns the value of an element in a float network property array" )
	DEFINE_SCRIPTFUNC( GetPropVectorArray, "Returns the value of an element in a vector network property array" )
	DEFINE_SCRIPTFUNC( GetPropEntityArray, "Returns the value of an element in an entity network property array" )
	DEFINE_SCRIPTFUNC( GetPropStringArray, "Returns the value of an element in a string network property array" )
	DEFINE_SCRIPTFUNC( SetPropIntArray, "Sets the value of an element in an integer network property array" )
	DEFINE_SCRIPTFUNC( SetPropFloatArray, "Sets the value of an element in a float network property array" )
	DEFINE_SCRIPTFUNC( SetPropVectorArray, "Sets the value of an element in a vector network property array" )
	DEFINE_SCRIPTFUNC( SetPropEntityArray, "Sets the value of an element in an entity network property array" )
	DEFINE_SCRIPTFUNC( SetPropStringArray, "Sets the value of an element in a string network property array" )
	DEFINE_SCRIPTFUNC( GetPropArraySize, "Returns the size of a network property array" )
	DEFINE_SCRIPTFUNC( HasProp, "Checks if a network property exists" )
	DEFINE_SCRIPTFUNC( GetPropType, "Returns the name of the network property type as a string" )
END_SCRIPTDESC();

static CNetPropManager g_NetPropManager;

#endif // NETPROPMANAGER_L4D2_H
