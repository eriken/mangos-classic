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

// Spectating: the player watches another one through its camera, whatever map or dungeon copy that one is on.
// The spectator is an invisible game master underneath, which already keeps it from being seen, attacked or counted,
// and is sent the group of the watched player as if it were its own raid, so a client can show frames for it.

#include "Entities/Player.h"
#include "Chat/Chat.h"
#include "Globals/ObjectAccessor.h"
#include "Globals/ObjectMgr.h"
#include "Groups/Group.h"
#include "Maps/MapManager.h"
#include "Server/WorldSession.h"

static const uint32 SPECTATE_UPDATE_INTERVAL = 250;
static const uint32 SPECTATE_STATS_INTERVAL = 1000;
static const uint32 SPECTATE_REPEAT_INTERVAL = 5000;        // for a client that has reloaded its interface
static const uint32 SPECTATE_LOST_TIME = 15000;
static const uint32 SPECTATE_DISPLAY_ID = 11686;            // an invisible model
static const float SPECTATE_BODY_DISTANCE = 100.0f;         // the client loads the world around the body, not the camera

void Player::StartSpectating(Player* target)
{
    if (!m_spectating)
    {
        m_spectating = std::make_unique<Spectating>();
        m_spectating->extraFlags = m_ExtraFlags;

        if (GetMap()->IsDungeon() || GetMap()->IsBattleGround())
            GetHomebindLocation(m_spectating->home.coord_x, m_spectating->home.coord_y, m_spectating->home.coord_z, m_spectating->home.mapid);
        else
            GetPosition(m_spectating->home);

        SetGMVisible(false);
        SetDisplayId(SPECTATE_DISPLAY_ID);                  // the spectator itself would still see its body
    }

    m_spectating->target = target->GetObjectGuid();
    m_spectating->viewed.Clear();
    m_spectating->roster.clear();
    m_spectating->lost = 0;
    m_spectating->timer = SPECTATE_UPDATE_INTERVAL;
}

void Player::StopSpectating()
{
    if (!m_spectating)
        return;

    std::unique_ptr<Spectating> const ended = std::move(m_spectating);

    if (IsInWorld())
        GetCamera().ResetView();

    if (InBattleGround())
        SetBattleGroundId(0, BATTLEGROUND_TYPE_NONE);
    // away before it can be seen and attacked again
    TeleportTo(ended->home);

    if (!(ended->extraFlags & PLAYER_EXTRA_GM_INVISIBLE))
        SetGMVisible(true);
    if (!(ended->extraFlags & PLAYER_EXTRA_GM_ON))
        SetGameMaster(false);
    m_ExtraFlags = ended->extraFlags;
    DeMorph();

    // an empty list, as at leaving a group
    WorldPacket data(SMSG_GROUP_LIST, 24);
    data << uint64(0) << uint64(0) << uint64(0);
    GetSession()->SendPacket(data);
    if (Group* group = GetGroup())
        group->SendUpdateTo(this);
}

DungeonPersistentState* Player::GetSpectatedInstanceSave(uint32 mapid) const
{
    if (!m_spectating || m_spectating->mapId != mapid)
        return nullptr;

    Map* map = sMapMgr.FindMap(mapid, m_spectating->instanceId);
    return map && map->IsDungeon() ? static_cast<DungeonMap*>(map)->GetPersistanceState() : nullptr;
}

bool Player::IsSpectatingOtherCopyOf(uint32 mapid) const
{
    return m_spectating && m_spectating->mapId == mapid && IsInWorld() && GetInstanceId() != m_spectating->instanceId;
}

void Player::UpdateSpectating(uint32 diff)
{
    if (!m_spectating)
        return;

    m_spectating->timer += diff;
    if (m_spectating->timer < SPECTATE_UPDATE_INTERVAL)
        return;
    uint32 const elapsed = m_spectating->timer;
    m_spectating->timer = 0;

    if (!IsInWorld() || IsBeingTeleported())
        return;

    Player* target = ObjectAccessor::FindPlayer(m_spectating->target, false);
    if (!target)
    {
        m_spectating->lost += elapsed;
        if (m_spectating->lost >= SPECTATE_LOST_TIME)
        {
            ChatHandler(this).SendSysMessage("The spectated character has left the game.");
            StopSpectating();
        }
        return;
    }
    m_spectating->lost = 0;

    // on its way to another map
    if (!target->IsInWorld() || target->IsBeingTeleported())
        return;

    bool const otherMap = GetMap() != target->GetMap();
    if (otherMap || !IsWithinDistInMap(target, SPECTATE_BODY_DISTANCE))
    {
        m_spectating->mapId = target->GetMapId();
        m_spectating->instanceId = target->GetInstanceId();
        // a battleground lets nobody in without its id
        if (otherMap && target->GetMap()->IsBattleGround())
            SetBattleGroundId(target->GetBattleGroundId(), target->GetBattleGroundTypeId());
        TeleportTo(target->GetMapId(), target->GetPositionX(), target->GetPositionY(), target->GetPositionZ(), target->GetOrientation(), TELE_TO_GM_MODE);
        return;
    }

    // The client moves its view only from its own body to another one: the old view is taken back first, in an update of
    // its own. One that has just come back may have missed the last change, so this is also done for the same target.
    if (m_spectating->viewed != target->GetObjectGuid())
    {
        GetCamera().ResetView();
        SetGuidValue(PLAYER_FARSIGHT, ObjectGuid());
        m_spectating->viewed = target->GetObjectGuid();
        m_spectating->timer = SPECTATE_UPDATE_INTERVAL;     // and on at the next update
        return;
    }

    if (GetCamera().GetBody() != target)
    {
        // the client has to know the object before it can look through it
        if (!HasAtClient(target))
            return;
        GetCamera().SetView(target);
        m_spectating->roster.clear();
    }

    SendSpectatedGroup(target, elapsed);
}

void Player::SendSpectatedGroup(Player* target, uint32 diff)
{
    // a character without a group is sent as a group of one
    Group* group = target->GetGroup();
    Group::MemberSlotList members;
    if (group)
        members = group->GetMemberSlots();
    else
        members.push_back({ target->GetObjectGuid(), target->GetName(), 0, false, 0 });
    members.remove_if([this](Group::MemberSlot const& member) { return member.guid == GetObjectGuid(); });

    WorldPacket list(SMSG_GROUP_LIST, 64 + members.size() * 24);
    list << uint8(GROUP_FLAG_RAID);
    list << uint8(0);                                       // own subgroup
    list << uint32(members.size());
    for (Group::MemberSlot const& member : members)
    {
        list << member.name;
        list << member.guid;
        list << uint8(GetGroupMemberStatus(sObjectMgr.GetPlayer(member.guid)));
        list << uint8(member.group | (member.assistant ? 0x80 : 0));
    }
    list << (group ? group->GetLeaderGuid() : target->GetObjectGuid());
    list << uint8(GROUP_LOOT);
    list << ObjectGuid();                                   // master looter
    list << uint8(ITEM_QUALITY_UNCOMMON);
    list << uint8(0);

    m_spectating->repeat += diff;
    std::string const roster(reinterpret_cast<char const*>(list.contents()), list.size());
    bool const changed = roster != m_spectating->roster;
    if (changed || m_spectating->repeat >= SPECTATE_REPEAT_INTERVAL)
    {
        if (changed)
        {
            GetSession()->SendPacket(list);
            m_spectating->roster = roster;
        }
        m_spectating->repeat = 0;

        // whom the camera follows, for the interface: CHAT_MSG_ADDON with the prefix "Spectate"
        WorldPacket data;
        std::string const message = std::string("Spectate\t") + target->GetName();
        ChatHandler::BuildChatPacket(data, CHAT_MSG_RAID, message.c_str(), LANG_ADDON, CHAT_TAG_NONE, target->GetObjectGuid(), target->GetName());
        GetSession()->SendPacket(data);
    }

    // the client reads those it sees by itself
    m_spectating->stats += diff;
    if (!changed && m_spectating->stats < SPECTATE_STATS_INTERVAL)
        return;
    m_spectating->stats = 0;
    for (Group::MemberSlot const& member : members)
    {
        Player* player = sObjectMgr.GetPlayer(member.guid);
        if (!player || HasAtClient(player))
            continue;

        WorldPacket data;
        WorldSession::BuildPartyMemberStatsFullPacket(player, data);
        GetSession()->SendPacket(data);
    }
}
