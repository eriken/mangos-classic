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

#include "MoveSplineInit.h"
#include "MoveSpline.h"
#include "packet_builder.h"
#include "Entities/Unit.h"
#include "Entities/Transports.h"
#ifdef ENABLE_PLAYERBOTS
#include "Entities/Player.h"
#include "Maps/GridMap.h"
#endif

namespace Movement
{
    static thread_local uint32 splineCounter = 1;

#ifdef ENABLE_PLAYERBOTS
    // Ends a bot's path two yards before lava. The pathfinder avoids lava, but it falls back to a straight
    // line when it finds no path, and bots pick spots (backing off, chasing to the edge, walking to a body)
    // without looking at what is there. Returns false when there is nothing left to walk. A path that starts
    // in lava stays as it is, so that the bot can get out.
    static bool StopBeforeLava(Unit const& unit, PointsArray& path)
    {
        TerrainInfo const* terrain = unit.GetTerrain();
        if (!terrain)
            return true;

        // Not for lava with a floor above it: the liquid only counts when it is above the ground there.
        auto isLava = [terrain](Vector3 const& p, float* above = nullptr)
        {
            GridMapLiquidData liquid;
            if (terrain->getLiquidStatus(p.x, p.y, p.z + 1.0f, MAP_LIQUID_TYPE_MAGMA, &liquid) == LIQUID_MAP_NO_WATER)
                return false;

            if (above)
                *above = p.z - liquid.level;
            return true;
        };

        if (isLava(path[0]))
            return true;

        // Floors have cracks, with lava deep below, that a bot walks across: one a few yards wide is no
        // reason to stop. Where such a stretch began, and how long it is so far.
        float const crackWidth = 5.0f;
        float const crackHeight = 3.0f;
        // Lava further down than this is no danger however wide it is: in Blackrock Mountain bots go straight down
        // through the air a hundred yards above it, and stopping there left them hanging.
        float const deepLava = 10.0f;
        size_t crackPoint = 0;
        Vector3 crackStart;
        float crackLength = 0.0f;

        for (size_t i = 1; i < path.size(); ++i)
        {
            Vector3 const from = path[i - 1];
            Vector3 const step = path[i] - from;
            int const count = std::max(1, int(std::ceil(step.length())));
            bool blocked = false;
            for (int n = 1; n <= count && !blocked; ++n)
            {
                Vector3 const p = from + step * (float(n) / count);
                float above = 0.0f;
                if (!isLava(p, &above))
                {
                    crackPoint = 0;
                    continue;
                }

                if (!crackPoint)
                {
                    crackPoint = i;
                    crackStart = p;
                    crackLength = 0.0f;
                }
                else
                    crackLength += step.length() / count;

                blocked = above < crackHeight || (crackLength > crackWidth && above < deepLava) || (n == count && i + 1 == path.size());
            }

            if (!blocked)
                continue;

            i = crackPoint;
            path[i] = crackStart;
            // Lava on the way to point i: walk back from there along the path
            path.resize(i + 1);
            float back = 2.0f;
            while (path.size() > 1)
            {
                Vector3 const last = path.back() - path[path.size() - 2];
                float const length = last.length();
                if (length > back + 0.1f)
                {
                    Vector3& end = path.back();
                    end = path[path.size() - 2] + last * ((length - back) / length);

                    // A point just under the ground would count as in the lava below it
                    float const ground = terrain->GetHeightStatic(end.x, end.y, end.z + 2.0f);
                    if (std::fabs(ground - end.z) < 3.0f)
                        end.z = ground + 0.05f;
                    return true;
                }
                back -= std::min(back, length);
                path.pop_back();
            }

            return false;
        }

        return true;
    }

    // Lets a bot swim: its paths go along the bottom of the water, or over it from bank to bank. Where the water is deep
    // the path now goes just under the surface, as people swim, unless it ends well below it. Returns how much of
    // the path is swum, 0 to 1.
    static float SwimThroughWater(Unit const& unit, PointsArray& path)
    {
        TerrainInfo const* terrain = unit.GetTerrain();
        if (!terrain || path.size() < 2)
            return 0.0f;

        // With Water Walking on top of it
        bool const walks = unit.HasAuraType(SPELL_AURA_WATER_WALK);
        float const rest = walks ? 0.0f : unit.GetSwimDepth();
        // Water further down than this is not what the bot is about to swim in: it is on its way through the air.
        float const above = 10.0f;
        auto isDeep = [&](Vector3 const& p, GridMapLiquidData& liquid)
        {
            return terrain->getLiquidStatus(p.x, p.y, p.z, MAP_LIQUID_TYPE_WATER | MAP_LIQUID_TYPE_OCEAN, &liquid) != LIQUID_MAP_NO_WATER &&
                liquid.level - liquid.depth_level > rest && p.z - liquid.level < above;
        };

        GridMapLiquidData liquid;
        bool const dives = !walks && isDeep(path.back(), liquid) && liquid.level - path.back().z > rest + 1.5f;

        PointsArray result;
        result.push_back(path[0]);
        Vector3 sample;
        bool hasSample = false;
        float swum = 0.0f;
        float length = 0.0f;
        Vector3 last = path[0];

        // Samples on a straight line are left out
        auto add = [&](Vector3 const& p, bool keep)
        {
            if (hasSample)
            {
                Vector3 const& from = result.back();
                float const whole = (Vector3(p.x, p.y, 0.0f) - Vector3(from.x, from.y, 0.0f)).length();
                float const part = (Vector3(sample.x, sample.y, 0.0f) - Vector3(from.x, from.y, 0.0f)).length();
                float const z = whole > 0.01f ? from.z + (p.z - from.z) * part / whole : p.z;
                if (std::fabs(z - sample.z) > 0.15f)
                    result.push_back(sample);
            }

            hasSample = !keep;
            if (keep)
                result.push_back(p);
            else
                sample = p;
        };

        for (size_t i = 1; i < path.size(); ++i)
        {
            Vector3 const step = path[i] - path[i - 1];
            int const count = std::max(1, int(std::ceil(step.length() / 4.0f)));
            for (int n = 1; n <= count; ++n)
            {
                Vector3 p = path[i - 1] + step * (float(n) / count);
                bool const isEnd = n == count && i + 1 == path.size();
                bool const deep = isDeep(p, liquid);
                if (deep)
                {
                    float const surface = liquid.level - rest;
                    p.z = dives ? std::min(p.z, surface) : surface;
                    // From the bottom it comes up at an angle
                    if (!isEnd)
                        p.z = std::min(p.z, last.z + (Vector3(p.x, p.y, 0.0f) - Vector3(last.x, last.y, 0.0f)).length());
                    p.z = std::max(p.z, liquid.depth_level);
                }

                float const distance = (p - last).length();
                length += distance;
                if (deep)
                    swum += distance;
                last = p;
                add(p, n == count);
            }
        }

        if (swum <= 0.0f)
            return 0.0f;

        path = result;
        return walks ? 0.0f : swum / length;
    }
#endif

    int32 MoveSplineInit::Launch()
    {
        // show path in the client if need
        if (unit.HaveDebugFlag(CMDEBUGFLAG_WP_PATH))
        {
            uint32 counter = 0;
            for (auto pt : args.path)
            {
                TempSpawnSettings settings;
                settings.spawner = &unit;
                settings.entry = VISUAL_WAYPOINT;
                settings.x = pt.x; settings.y = pt.y; settings.z = pt.z; settings.ori = 0.0f;
                settings.activeObject = true;
                settings.despawnTime = 30 * IN_MILLISECONDS;
                settings.spawnType = TEMPSPAWN_TIMED_DESPAWN;
                settings.spawnDataEntry = 2;

                settings.tempSpawnMovegen = true;
                settings.waypointId = counter++;

                WorldObject::SummonCreature(settings, unit.GetMap());
            }
        }
        MoveSpline& move_spline = *unit.movespline;
        GenericTransport* transport = unit.GetTransport();

        Location real_position(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(), unit.GetOrientation());

        // If boarded use current local position
        if (transport)
            transport->CalculatePassengerOffset(real_position.x, real_position.y, real_position.z, &real_position.orientation);

        // there is a big chance that current position is unknown if current state is not finalized, need compute it
        // this also allows calculate spline position and update map position in much greater intervals
        if (!move_spline.Finalized())
            real_position = move_spline.ComputePosition();

        bool pathEmpty = false;
        if (args.path.empty())
        {
            // should i do the things that user should do?
            MoveTo(real_position);
            pathEmpty = true;
        }

        // corrent first vertex
        args.path[0] = real_position;
        args.flags.enter_cycle = args.flags.cyclic;
        uint32 moveFlags = unit.m_movementInfo.GetMovementFlags();
        if (args.flags.runmode)
            moveFlags &= ~MOVEFLAG_WALK_MODE;
        else
            moveFlags |= MOVEFLAG_WALK_MODE;

        moveFlags |= (MOVEFLAG_SPLINE_ENABLED | MOVEFLAG_FORWARD);

        bool const ownSpeed = args.velocity == 0.f;
        if (args.velocity == 0.f) // ignore swim speed and flight speed because its not used in generic scripting - always possible to override
        {
            args.velocity = unit.GetSpeed(MovementInfo::GetSpeedType(MovementFlags(moveFlags & ~(MOVEFLAG_LEVITATING | MOVEFLAG_SWIMMING))));
            if (args.slowed != 0.f) // when set always > 0.5
                args.velocity *= args.slowed;
        }

#ifdef ENABLE_PLAYERBOTS
        if (!pathEmpty && !transport && !args.flags.falling && !args.flags.flying && unit.IsPlayer() && !static_cast<Player&>(unit).isRealPlayer())
        {
            if (!StopBeforeLava(unit, args.path))
                return 0;

            // A spline has one speed, so one that is partly swum gets what makes it take the right time
            float const swum = args.flags.cyclic ? 0.0f : SwimThroughWater(unit, args.path);
            float const swimSpeed = unit.GetSpeed(MOVE_SWIM);
            if (ownSpeed && swum > 0.0f && swimSpeed > 0.0f && args.velocity > swimSpeed)
                args.velocity = 1.0f / ((1.0f - swum) / args.velocity + swum / swimSpeed);
        }
#endif

        if (!args.Validate(&unit))
            return 0;

        if (moveFlags & MOVEFLAG_ROOT && !pathEmpty)
        {
            sLog.outCustomLog("Invalid movement during root. Entry: %u IsImmobilized %s, moveflags %u", unit.GetEntry(), unit.IsImmobilizedState() ? "true" : "false", moveFlags);
            sLog.traceLog();
            return 0;
        }

        args.splineId = splineCounter++;

        unit.m_movementInfo.SetMovementFlags(MovementFlags(moveFlags));
        move_spline.Initialize(args);

        WorldPacket data(SMSG_MONSTER_MOVE, 64);
        data << unit.GetPackGUID();

        if (transport)
        {
            data.SetOpcode(SMSG_MONSTER_MOVE_TRANSPORT);
            data << transport->GetPackGUID();
        }

        PacketBuilder::WriteMonsterMove(move_spline, data);
        unit.SendMessageToAllWhoSeeMeMove(data, ObjectGuid());

        return move_spline.Duration();
    }

    void MoveSplineInit::Stop(bool forceSend /*= false*/)
    {
        MoveSpline& move_spline = *unit.movespline;

        // No need to stop if we are not moving
        if (!forceSend && move_spline.Finalized())
            return;

        GenericTransport* transport = unit.GetTransport();

        Location current_position;
        if (!move_spline.Finalized())
        {
            // the spline is cleared below: the unit stays at its point on the spline, where clients see it stop
            unit.UpdateSplinePosition(true);
            unit.GetPosition(current_position.x, current_position.y, current_position.z, transport);
        }
        else
        {
            // current position, local when boarded
            current_position = Location(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(), unit.GetOrientation());
            if (transport)
                transport->CalculatePassengerOffset(current_position.x, current_position.y, current_position.z, &current_position.orientation);
        }

        if (args.path.empty())
        {
            // should i do the things that user should do?
            MoveTo(current_position);
        }

        // corrent first vertex
        args.path[0] = current_position;

        args.splineId = splineCounter++;

        args.flags = MoveSplineFlag::Done;
        unit.m_movementInfo.RemoveMovementFlag(MovementFlags(MOVEFLAG_FORWARD | MOVEFLAG_SPLINE_ENABLED));
        move_spline.Initialize(args);

        WorldPacket data(SMSG_MONSTER_MOVE, 64);
        data << unit.GetPackGUID();

        if (transport)
        {
            data.SetOpcode(SMSG_MONSTER_MOVE_TRANSPORT);
            data << transport->GetPackGUID();
        }

        data << current_position.x << current_position.y << current_position.z;
        data << move_spline.GetId();
        data << uint8(MonsterMoveStop);
        unit.SendMessageToAllWhoSeeMeMove(data, ObjectGuid());
    }

    MoveSplineInit::MoveSplineInit(Unit& m) : unit(m)
    {
        // mix existing state into new
        args.flags.runmode = !unit.m_movementInfo.HasMovementFlag(MOVEFLAG_WALK_MODE);
        args.flags.flying = unit.m_movementInfo.HasMovementFlag((MovementFlags)(MOVEFLAG_CAN_FLY | MOVEFLAG_HOVER | MOVEFLAG_LEVITATING));
    }

    void MoveSplineInit::SetFacing(const WorldObject* target)
    {
        args.flags.EnableFacingTarget();
        args.facing.target = target->GetObjectGuid().GetRawValue();
    }

    void MoveSplineInit::SetFacing(float angle)
    {
        args.facing.angle = G3D::wrap(angle, 0.f, (float)G3D::twoPi());
        args.flags.EnableFacingAngle();
    }
}
