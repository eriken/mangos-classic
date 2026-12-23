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

#ifndef MANGOS_HELDGROUND_H
#define MANGOS_HELDGROUND_H

#include "Platform/Define.h"
#include <DetourNavMesh.h>

// Ground within reach of guards and townsfolk that attack one of the two factions only, with an area of its own on the navigation
// mesh: a bot of the other faction pays more for it and goes around (PathFinder::createFilter), a bot of the same one doesn't.
// The mesh is shared by all, so the areas say who holds the ground, and each bot's filter what that costs.
namespace HeldGround
{
    enum Area : uint8
    {
        AREA_ALLIANCE_GROUND = 14,
        AREA_ALLIANCE_ROAD   = 15,
        AREA_HORDE_GROUND    = 16,
        AREA_HORDE_ROAD      = 17,
    };

    // Marks a tile that was just loaded.
    void MarkTile(uint32 mapId, dtNavMesh* navMesh, dtTileRef tileRef);
}

#endif
