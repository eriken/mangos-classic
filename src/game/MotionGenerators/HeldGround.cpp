/*
 * This file is part of the CMaNGOS Project. See AUTHORS file for Copyright information
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
 */

#include "MotionGenerators/HeldGround.h"
#include "MotionGenerators/MoveMapSharedDefines.h"
#include "Entities/Creature.h"
#include "Globals/ObjectMgr.h"
#include "Server/DBCStores.h"

#include <DetourCommon.h>
#include <algorithm>
#include <cmath>
#include <mutex>
#include <unordered_map>
#include <vector>

namespace
{
    struct Holder
    {
        float x, y, z, reach;
        bool alliance;
    };

    std::unordered_map<uint32 /*map*/, std::vector<Holder>> holders;
    std::once_flag holdersFound;

    struct FindHolders
    {
        FactionTemplateEntry const* human = sFactionTemplateStore.LookupEntry(1);
        FactionTemplateEntry const* orc = sFactionTemplateStore.LookupEntry(2);

        bool operator()(CreatureDataPair const& pair)
        {
            CreatureData const& data = pair.second;
            CreatureInfo const* info = data.id ? ObjectMgr::GetCreatureTemplate(data.id) : nullptr;
            // Weaker ones are left out: those places are for beginners, who have no business in the other side's.
            if (!info || info->MaxLevel < 15 || (info->ExtraFlags & (CREATURE_EXTRA_FLAG_NO_AGGRO_ON_SIGHT | CREATURE_EXTRA_FLAG_INVISIBLE | CREATURE_EXTRA_FLAG_CIVILIAN)))
                return false;

            FactionTemplateEntry const* faction = sFactionTemplateStore.LookupEntry(info->Faction);
            if (!faction || !human || !orc)
                return false;

            bool const hostileToAlliance = faction->IsHostileTo(*human);
            if (hostileToAlliance == faction->IsHostileTo(*orc))
                return false;

            // From how far it attacks: 20 yards at its own level and one more for each level the bot is below.
            float const reach = 20.0f + std::min(20.0f, info->MaxLevel - 15.0f);
            holders[data.mapid].push_back({ data.posX, data.posY, data.posZ, reach, !hostileToAlliance });
            return false;
        }
    };
}

void HeldGround::MarkTile(uint32 mapId, dtNavMesh* navMesh, dtTileRef tileRef)
{
    std::call_once(holdersFound, []() { FindHolders worker; sObjectMgr.DoCreatureData(worker); });

    auto const onMap = holders.find(mapId);
    dtMeshTile const* tile = navMesh->getTileByRef(tileRef);
    if (onMap == holders.end() || !tile || !tile->header)
        return;

    float const margin = 40.0f;     // the longest reach
    std::vector<Holder const*> near;
    for (Holder const& holder : onMap->second)
        if (holder.y > tile->header->bmin[0] - margin && holder.y < tile->header->bmax[0] + margin &&
                holder.x > tile->header->bmin[2] - margin && holder.x < tile->header->bmax[2] + margin)
            near.push_back(&holder);

    if (near.empty())
        return;

    dtPolyRef const base = navMesh->getPolyRefBase(tile);
    for (int i = 0; i < tile->header->polyCount; ++i)
    {
        dtPoly const& poly = tile->polys[i];
        uint8 const area = poly.getArea();
        if (poly.getType() != DT_POLYTYPE_GROUND || (area != NAV_AREA_GROUND && area != NAV_AREA_ROAD))
            continue;

        float center[3];
        dtCalcPolyCenter(center, poly.verts, poly.vertCount, tile->verts);

        Holder const* nearest = nullptr;
        float nearestDistance = 0.0f;
        for (Holder const* holder : near)
        {
            float const dx = holder->x - center[2], dy = holder->y - center[0];
            float const distance = dx * dx + dy * dy;
            if (distance < holder->reach * holder->reach && std::fabs(holder->z - center[1]) < 15.0f && (!nearest || distance < nearestDistance))
            {
                nearest = holder;
                nearestDistance = distance;
            }
        }

        if (nearest)
            navMesh->setPolyArea(base | dtPolyRef(i), nearest->alliance ?
                (area == NAV_AREA_ROAD ? AREA_ALLIANCE_ROAD : AREA_ALLIANCE_GROUND) :
                (area == NAV_AREA_ROAD ? AREA_HORDE_ROAD : AREA_HORDE_GROUND));
    }
}
