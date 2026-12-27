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

// Spectating: whoever logs in on the account SPECTATOR watches other players through their camera, whatever map or
// dungeon copy they are on. The account has no characters and no rights. The client needs a body in the world, so the
// server makes one up, in memory only: it is never seen, attacked, counted or saved, and can do nothing. It is sent the
// group of the watched player as if it were its own raid, so a client can show frames for it.

#include "Accounts/AccountMgr.h"
#include "Anticheat/Anticheat.hpp"
#include "Entities/Player.h"
#include "Movement/MoveSplineInit.h"
#include "Chat/Chat.h"
#include "Globals/ObjectAccessor.h"
#include "Globals/ObjectMgr.h"
#include "Groups/Group.h"
#include "Maps/MapManager.h"
#include "Server/WorldSession.h"
#include "Social/SocialMgr.h"
#include "Spells/Spell.h"
#include "World/World.h"
#ifdef ENABLE_PLAYERBOTS
#include "playerbot/playerbot.h"
#include "playerbot/RandomPlayerbotMgr.h"
#endif

static const char* const SPECTATOR_ACCOUNT = "SPECTATOR";     // also the password: a local server, and an account without rights
static const char* const SPECTATOR_NAME = "Spectator";
static const uint8 SPECTATOR_RACE = RACE_HUMAN;              // of no meaning, but the client wants one
static const uint8 SPECTATOR_CLASS = CLASS_WARRIOR;
static const uint32 SPECTATE_UPDATE_INTERVAL = 250;
static const uint32 SPECTATE_STATS_INTERVAL = 1000;
static const uint32 SPECTATE_REPEAT_INTERVAL = 5000;        // for a client that has reloaded its interface
static const uint32 SPECTATE_LOST_TIME = 15000;
static const uint32 SPECTATE_DISPLAY_ID = 11686;            // an invisible model
static const uint32 SPECTATE_CAST_TOLERANCE = 250;          // a cast that ends no more than this too early was not interrupted
static const float SPECTATE_BODY_DISTANCE = 300.0f;         // further than this the body is teleported (a hearthstone, a portal)
static const float SPECTATE_BODY_TRAIL = 15.0f;             // the body glides after the target once it is further than this
static const float SPECTATE_BODY_CATCH_UP = 1.0f;           // in about this many seconds

void CreateSpectatorAccount()
{
    if (!sAccountMgr.GetId(SPECTATOR_ACCOUNT) && sAccountMgr.CreateAccount(SPECTATOR_ACCOUNT, SPECTATOR_ACCOUNT) == AOR_OK)
        sLog.outString("Created the account %s, which watches other players.", SPECTATOR_ACCOUNT);
}

bool WorldSession::IsSpectator() const
{
    return m_accountName == SPECTATOR_ACCOUNT;
}

// the list of characters of a spectator: its body, which is not in the database
void WorldSession::SendSpectatorEnum()
{
    PlayerInfo const* info = sObjectMgr.GetPlayerInfo(SPECTATOR_RACE, SPECTATOR_CLASS);

    WorldPacket data(SMSG_CHAR_ENUM, 200);
    data << uint8(info ? 1 : 0);
    if (info)
    {
        data << SPECTATOR_GUID;
        data << SPECTATOR_NAME;
        data << SPECTATOR_RACE << SPECTATOR_CLASS << uint8(GENDER_MALE);
        data << uint8(0) << uint8(0) << uint8(0) << uint8(0) << uint8(0);   // skin, face, hair style, hair color, facial hair
        data << uint8(1);                                   // level
        data << uint32(info->areaId) << uint32(info->mapId);
        data << info->positionX << info->positionY << info->positionZ;
        data << uint32(0) << uint32(0) << uint8(0);         // guild, flags, first login
        data << uint32(0) << uint32(0) << uint32(0);        // pet
        for (uint8 slot = 0; slot < INVENTORY_SLOT_BAG_START + 1; ++slot)
            data << uint32(0) << uint8(0);
    }
    m_anticheat->SendCharEnum(std::move(data));
}

void WorldSession::HandleSpectatorLogin()
{
    Player* spectator = new Player(this);
    m_playerLoading = true;
    if (!spectator->CreateSpectator())
    {
        delete spectator;
        m_playerLoading = false;

        WorldPacket data(SMSG_CHARACTER_LOGIN_FAILED, 1);
        data << uint8(CHAR_LOGIN_FAILED);
        SendPacket(data, true);
        return;
    }

    SetPlayer(spectator, SPECTATOR_GUID);
    m_initialZoneUpdated = false;
    SetOnline();
    m_currentPlayerLevel = spectator->GetLevel();
    spectator->GetMotionMaster()->Initialize();

    WorldPacket data(SMSG_LOGIN_VERIFY_WORLD, 20);
    data << spectator->GetMapId();
    data << spectator->GetPositionX() << spectator->GetPositionY() << spectator->GetPositionZ() << spectator->GetOrientation();
    SendPacket(data);

    SendAccountDataTimes();
    SendExpectedSpamRecords();
    SendOfflineNameQueryResponses();

    spectator->SendInitialPacketsBeforeAddToMap();
    spectator->GetMap()->Add(spectator);
    sObjectAccessor.AddObject(spectator);
    spectator->SendInitialPacketsAfterAddToMap(false);
    spectator->SetInGameTime(WorldTimer::getMSTime());
    m_playerLoading = false;

#ifdef ENABLE_PLAYERBOTS
    // bots behave in full where somebody looks on
    spectator->CreatePlayerbotMgr();
    sRandomPlayerbotMgr.OnPlayerLogin(spectator);
#endif
}

bool Player::CreateSpectator()
{
    if (!Create(SPECTATOR_GUID.GetCounter(), SPECTATOR_NAME, SPECTATOR_RACE, SPECTATOR_CLASS, GENDER_MALE, 0, 0, 0, 0, 0, 0))
        return false;

    m_spectating = std::make_unique<Spectating>();
    GetPosition(m_spectating->home);
    SetHomebindToLocation(m_spectating->home, 0);
    m_reputationMgr.LoadFromDB(nullptr);
    m_social = sSocialMgr.LoadFromDB(nullptr, GetObjectGuid());
    setCinematic(1);

    SetVisibility(VISIBILITY_OFF);
    SetImmuneToNPC(true);
    SetImmuneToPlayer(true);
    SetDisplayId(SPECTATE_DISPLAY_ID);                      // it would still see its own body
    FreezeMirrorTimers(true);

    // the client's map hides what its own character has not explored: this one, never saved, knows it all
    for (uint32 i = 0; i < PLAYER_EXPLORED_ZONES_SIZE; ++i)
        SetUInt32Value(PLAYER_EXPLORED_ZONES_1 + i, 0xFFFFFFFF);
    return true;
}

void Player::Spectate(Player* target)
{
    m_spectating->target = target->GetObjectGuid();
    m_spectating->viewed.Clear();
    m_spectating->roster.clear();
    m_spectating->casts.clear();
    m_spectating->lost = 0;
    m_spectating->timer = SPECTATE_UPDATE_INTERVAL;

    // the client colours npcs, players and zones by its own character: show them as the target sees them
    setFaction(target->GetFaction());
    target->GetReputationMgr().SendStandingsTo(this);
}

void Player::LoseSpectated()
{
    m_spectating->target.Clear();
    m_spectating->viewed.Clear();
    m_spectating->roster.clear();
    ChatHandler(this).SendSysMessage("The spectated character has left the game.");

    GetCamera().ResetView();
    SetGuidValue(PLAYER_FARSIGHT, ObjectGuid());
    if (InBattleGround())
        SetBattleGroundId(0, BATTLEGROUND_TYPE_NONE);
    TeleportTo(m_spectating->home);                         // it would keep a dungeon copy open

    // an empty list, as at leaving a group
    WorldPacket data(SMSG_GROUP_LIST, 24);
    data << uint64(0) << uint64(0) << uint64(0);
    GetSession()->SendPacket(data);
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
    if (!m_spectating || !m_spectating->target)
        return;

    // A cast can be over in the time between two of the other updates.
    if (IsInWorld() && !IsBeingTeleported())
        if (Player* target = ObjectAccessor::FindPlayer(m_spectating->target); target && GetCamera().GetBody() == target)
            SendSpectatedCasts(target);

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
            LoseSpectated();
        return;
    }
    m_spectating->lost = 0;

    // on its way to another map
    if (!target->IsInWorld() || target->IsBeingTeleported())
        return;

    // The client shows a level only up to nine above its own character's, and colours it by the difference:
    // the body takes the target's level, so creatures show theirs, coloured as the target sees them.
    if (GetLevel() != target->GetLevel())
        SetLevel(target->GetLevel());

    // Nobody is sent the experience of another: the body shows the target's as its own.
    SetUInt32Value(PLAYER_XP, target->GetUInt32Value(PLAYER_XP));
    SetUInt32Value(PLAYER_NEXT_LEVEL_XP, target->GetUInt32Value(PLAYER_NEXT_LEVEL_XP));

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

    // The client loads the world around the body, not the camera, so the body goes along. A teleport would reset the
    // view, every hundred yards on a flight: the body glides instead, straight through the air, as on a flight path.
    // Being out of sight and doing nothing, it needs no way around anything.
    float const distance = GetDistance(target, true, DIST_CALC_BOUNDING_RADIUS);
    if (distance > SPECTATE_BODY_TRAIL)
    {
        Movement::MoveSplineInit init(*this);
        init.MoveTo(target->GetPositionX(), target->GetPositionY(), target->GetPositionZ(), false, true);
        init.SetFly();
        init.SetVelocity(std::max(distance / SPECTATE_BODY_CATCH_UP, target->GetSpeed(MOVE_RUN)));
        init.Launch();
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
    SendSpectatedAuraTimes(target, elapsed);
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

// Whether the client lists an aura of this spell among the buffs and debuffs of a unit
static bool IsListedAura(SpellEntry const* spellInfo)
{
    return !spellInfo->HasAttribute(SPELL_ATTR_DO_NOT_DISPLAY) && !spellInfo->HasAttribute(SPELL_ATTR_EX_NO_AURA_ICON) &&
           !spellInfo->RequiredAuraVision &&
           !IsSpellHaveAura(spellInfo, SPELL_AURA_TRACK_CREATURES) && !IsSpellHaveAura(spellInfo, SPELL_AURA_TRACK_RESOURCES) &&
           !IsSpellHaveAura(spellInfo, SPELL_AURA_TRACK_STEALTHED);
}

// The client reads icons and stacks of auras from the units themselves, but is told the time left of its own character's
// alone. So the seconds left on those of the target, of the target's target and of whom the spectator itself has selected go
// to the interface, in the order in which the client lists them: CHAT_MSG_ADDON with the prefix "SpectateAuras" and
// "<self, target or picked> <name> <buffs> <debuffs>",
// separated by tabs, the times by commas; 0 is an aura without an end.
void Player::SendSpectatedAuraTimes(Player* target, uint32 diff)
{
    static char const* const who[] = { "self", "target", "picked" };
    Unit const* const units[] = { target, target->GetTarget(), GetSpectatorsPick() };
    std::string auras;
    std::string messages[3];
    for (uint32 i = 0; i < 3; ++i)
    {
        if (!units[i])
            continue;

        SpellAuraHolder const* slots[MAX_AURAS] = {};
        for (auto const& holder : units[i]->GetSpellAuraHolderMap())
            if (holder.second->GetAuraSlot() < MAX_AURAS && IsListedAura(holder.second->GetSpellProto()))
                slots[holder.second->GetAuraSlot()] = holder.second;

        std::string times[2];
        auras += who[i] + units[i]->GetObjectGuid().GetString();
        for (uint32 slot = 0; slot < MAX_AURAS; ++slot)
        {
            if (!slots[slot])
                continue;

            int32 const left = slots[slot]->IsPermanent() ? 0 : std::max(slots[slot]->GetAuraDuration(), 0);
            std::string& list = times[slot < MAX_POSITIVE_AURAS ? 0 : 1];
            if (!list.empty())
                list += ',';
            list += std::to_string((left + IN_MILLISECONDS - 1) / IN_MILLISECONDS);
            auras += ' ' + std::to_string(slot) + ':' + std::to_string(slots[slot]->GetId());
        }
        messages[i] = std::string("SpectateAuras\t") + who[i] + '\t' + units[i]->GetName() + '\t' + times[0] + '\t' + times[1];
    }

    m_spectating->auraTimer += diff;
    if (auras == m_spectating->auras && m_spectating->auraTimer < SPECTATE_STATS_INTERVAL)
        return;
    m_spectating->auraTimer = 0;
    m_spectating->auras = auras;

    for (std::string const& message : messages)
    {
        if (message.empty())
            continue;

        WorldPacket data;
        ChatHandler::BuildChatPacket(data, CHAT_MSG_RAID, message.c_str(), LANG_ADDON, CHAT_TAG_NONE, target->GetObjectGuid(), target->GetName());
        GetSession()->SendPacket(data);
    }
}

// Whom the spectator has clicked on, to look at besides the target
Unit* Player::GetSpectatorsPick() const
{
    Unit* unit = GetSelectionGuid() && GetSelectionGuid() != GetObjectGuid() ? GetMap()->GetUnit(GetSelectionGuid()) : nullptr;
    return unit && HasAtClient(unit) ? unit : nullptr;
}

// The client's interface learns of its own character's casts alone. Those of the target, of the target's target, of the
// spectator's own pick and of a party go to it as CHAT_MSG_ADDON with the prefix "SpectateCast" and, separated by tabs:
// "self", "target", "picked" or "member", the caster's name, the state, the milliseconds left and in all, and the spell's name. The state is "cast", "channel" (sent
// at the start, and again when a hit has moved the end), "done" or "stopped".
void Player::SendSpectatedCasts(Player* target)
{
    std::vector<std::pair<char const*, Unit const*>> units = { { "self", target } };
    if (Unit const* its = target->GetTarget())
        units.emplace_back("target", its);
    if (Unit const* pick = GetSpectatorsPick())
        units.emplace_back("picked", pick);
    if (Group* group = target->GetGroup(); group && group->GetMembersCount() <= MAX_GROUP_SIZE)
        for (GroupReference* itr = group->GetFirstMember(); itr; itr = itr->next())
            if (Player const* member = itr->getSource(); member && member != target && member->IsInMap(target))
                units.emplace_back("member", member);

    if (m_spectating->casts.size() > 100)                   // every kind of creature it has fought
        m_spectating->casts.clear();

    uint32 const now = WorldTimer::getMSTime();
    for (auto const& [who, unit] : units)
    {
        Spectating::Cast cast;
        cast.caster = unit->GetObjectGuid();
        uint32 total = 0;
        Spell const* spell = unit->GetCurrentSpell(CURRENT_GENERIC_SPELL);
        if (spell && (spell->getState() == SPELL_STATE_CASTING || spell->getState() == SPELL_STATE_DELAYED) && spell->GetCastTime() > 0)
            total = spell->GetCastTime();
        else if ((spell = unit->GetCurrentSpell(CURRENT_CHANNELED_SPELL)) && spell->getState() == SPELL_STATE_CHANNELING && spell->GetChannelDuration() > 0)
        {
            total = spell->GetChannelDuration();
            cast.channeled = true;
        }
        if (total)
        {
            cast.spell = spell->m_spellInfo->Id;
            cast.end = now + std::min(spell->GetCastedTime(), total);
        }

        // the two of them may share a name, and the target changes: only what goes on with one caster is one cast
        Spectating::Cast& last = m_spectating->casts[std::string(who) + '\t' + unit->GetName()];
        bool const same = last.caster == cast.caster && last.spell == cast.spell && last.channeled == cast.channeled;
        if (same && (!cast.spell || std::abs(int32(cast.end - last.end)) < int32(SPECTATE_CAST_TOLERANCE)))
            continue;

        std::string message = std::string("SpectateCast\t") + who + '\t' + unit->GetName() + '\t';
        if (cast.spell)
            message += std::string(cast.channeled ? "channel" : "cast") + '\t' + std::to_string(cast.end - now) + '\t' + std::to_string(total) + '\t' + spell->m_spellInfo->SpellName[0];
        else
        {
            bool const stopped = last.caster == cast.caster && !last.channeled && int32(last.end - now) > int32(SPECTATE_CAST_TOLERANCE);
            message += std::string(stopped ? "stopped" : "done") + "\t0\t0\t";
        }
        last = cast;

        WorldPacket data;
        ChatHandler::BuildChatPacket(data, CHAT_MSG_RAID, message.c_str(), LANG_ADDON, CHAT_TAG_NONE, target->GetObjectGuid(), target->GetName());
        GetSession()->SendPacket(data);
    }
}
