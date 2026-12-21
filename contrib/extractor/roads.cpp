/*
 * Roads: where the 1.12 client paints road, read from its ADT and WMO files, for the move map generator.
 *
 * The world has no list of roads. Outdoors a road is terrain painted with a road texture (alpha-blended layers per
 * map chunk); in a city such as Orgrimmar it is the floor of a building model (WMO) with a road texture.
 *
 *   ad_roads <client dir> textures               terrain textures on Azeroth and Kalimdor by area, in square yards
 *   ad_roads <client dir> wmotextures            floor textures of the WMOs placed there, by area
 *   ad_roads <client dir> points <file>          terrain textures under each "map x y" line of <file>
 *   ad_roads <client dir> models <adt>           the WMOs placed on one ADT
 *   ad_roads <client dir> wmo <wmo>              floor textures of one WMO
 *   ad_roads <client dir> extract <list> <out> [<patrols>]
 *                                                a road grid per tile (see ROAD_GRID) from the textures in <list>, and
 *                                                corridors along the "map x1 y1 x2 y2" lines of <patrols> (singleplayer/road-patrols.py)
 *
 * <list> holds one texture name per line, terrain (tileset\...) or WMO (dungeons\textures\...), # for comments.
 */

#include "loadlib/loadlib.h"
#include "mpq_libmpq.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <map>
#include <set>
#include <string>
#include <vector>
#include <sys/stat.h>

extern ArchiveSet gOpenArchives;

namespace
{
    const float TILE = 533.33333f;
    const float CHUNK = TILE / 16.0f;
    const int ALPHA = 64;                       // alpha map cells per chunk side

    // Road grid: per tile ROAD_GRID x ROAD_GRID bytes, 0..255 = share of road paint. Row r runs along -X (north to
    // south), column c along -Y (west to east), from the tile's corner of greatest X and Y, as the server's maps.
    // Written as <map id><grid row><grid column>.road, named like the server's .map files.
    const int ROAD_GRID = 256;
    const float ROAD_CELL = TILE / ROAD_GRID;

    struct Map { unsigned id; const char* name; };
    const Map MAPS[] = { {0, "Azeroth"}, {1, "Kalimdor"} };

    const char* MPQS[] = { "texture.MPQ", "model.MPQ", "dbc.MPQ", "terrain.MPQ", "patch.MPQ", "patch-2.MPQ" };

    void OpenArchives(std::string const& client)
    {
        for (const char* name : MPQS)
        {
            std::string path = client + "/Data/" + name;
            struct stat st;
            if (stat(path.c_str(), &st) == 0)
                new MPQArchive(path.c_str());
        }
    }

    uint32 Read32(uint8 const* p) { uint32 v; memcpy(&v, p, 4); return v; }
    float ReadFloat(uint8 const* p) { float v; memcpy(&v, p, 4); return v; }

    std::string Lower(std::string s)
    {
        for (char& ch : s)
            ch = tolower(ch);
        return s;
    }

    bool LoadFile(std::string const& name, std::vector<uint8>& data)
    {
        MPQFile file(name.c_str());
        if (file.isEof())
            return false;
        data.resize(file.getSize());
        file.read(data.data(), data.size());
        file.close();
        return true;
    }

    // calls visit(id, offset of the body, size) for each chunk between from and to
    template <class Visit>
    void Chunks(std::vector<uint8> const& data, size_t from, size_t to, Visit&& visit)
    {
        for (size_t pos = from; pos + 8 <= to;)
        {
            char id[5] = { (char)data[pos + 3], (char)data[pos + 2], (char)data[pos + 1], (char)data[pos], 0 };
            uint32 size = Read32(&data[pos + 4]);
            if (pos + 8 + size > to)
                break;
            visit(id, pos + 8, size);
            pos += 8 + size;
        }
    }

    std::vector<std::string> Names(std::vector<uint8> const& data, size_t at, uint32 size)
    {
        std::vector<std::string> names;
        for (size_t i = 0; i < size;)
        {
            std::string name((char const*)&data[at + i]);
            if (!name.empty())
                names.push_back(name);
            i += name.size() + 1;
        }
        return names;
    }

    // a WMO placed on an ADT
    struct Placement
    {
        uint32 nameId, uniqueId;
        float pos[3], rot[3];
        uint16 flags;
    };

    // One ADT: texture names, WMO placements, and for each of its 16x16 chunks the weight of each texture in 64x64 cells.
    struct Adt
    {
        std::vector<std::string> textures;
        std::vector<std::string> models;
        std::vector<Placement> placements;
        struct Chunk
        {
            bool present = false;
            std::vector<uint32> layerTexture;
            std::vector<std::vector<float>> weight;  // per layer, ALPHA*ALPHA, final share after blending
        } chunks[16][16];                            // [row along -X][column along -Y]

        bool Load(std::string const& name)
        {
            std::vector<uint8> data;
            if (!LoadFile(name, data))
                return false;

            Chunks(data, 0, data.size(), [&](char const* id, size_t at, uint32 size)
            {
                if (!strcmp(id, "MTEX"))
                    textures = Names(data, at, size);
                else if (!strcmp(id, "MWMO"))
                    models = Names(data, at, size);
                else if (!strcmp(id, "MODF"))
                {
                    for (uint32 i = 0; i + 64 <= size; i += 64)
                    {
                        uint8 const* p = &data[at + i];
                        Placement place;
                        place.nameId = Read32(p);
                        place.uniqueId = Read32(p + 4);
                        for (int k = 0; k < 3; ++k)
                        {
                            place.pos[k] = ReadFloat(p + 8 + k * 4);
                            place.rot[k] = ReadFloat(p + 20 + k * 4);
                        }
                        memcpy(&place.flags, p + 56, 2);
                        placements.push_back(place);
                    }
                }
                else if (!strcmp(id, "MCNK"))
                    LoadChunk(&data[at - 8], size + 8);
            });
            return true;
        }

        // the model of a placement, as its MWMO name (MODF refers to the n-th name)
        std::string Model(Placement const& place) const
        {
            return place.nameId < models.size() ? models[place.nameId] : std::string();
        }

        void LoadChunk(uint8 const* chunk, size_t size)
        {
            uint8 const* header = chunk + 8;
            uint32 ix = Read32(header + 4);         // along -Y
            uint32 iy = Read32(header + 8);         // along -X
            uint32 layers = Read32(header + 12);
            uint32 offsMCLY = Read32(header + 28);
            uint32 offsMCAL = Read32(header + 36);
            if (ix > 15 || iy > 15 || !layers || layers > 4 || offsMCLY + 8 + layers * 16 > size)
                return;

            Chunk& c = chunks[iy][ix];
            c.present = true;
            std::vector<std::vector<float>> alpha(layers, std::vector<float>(ALPHA * ALPHA, 1.0f));
            for (uint32 l = 0; l < layers; ++l)
            {
                uint8 const* layer = chunk + offsMCLY + 8 + l * 16;
                c.layerTexture.push_back(Read32(layer));
                uint32 flags = Read32(layer + 4);
                uint32 offset = Read32(layer + 8);
                if (l == 0 || !(flags & 0x100) || !offsMCAL)    // 0x100: uses an alpha map
                    continue;

                uint8 const* map = chunk + offsMCAL + 8 + offset;
                if (map + ALPHA * ALPHA / 2 > chunk + size)
                    continue;
                for (int i = 0; i < ALPHA * ALPHA; ++i)
                {
                    uint8 b = map[i / 2];
                    alpha[l][i] = ((i & 1) ? (b >> 4) : (b & 0x0F)) / 15.0f;
                }
            }

            // each layer is painted over those before it
            c.weight.assign(layers, std::vector<float>(ALPHA * ALPHA, 0.0f));
            for (int i = 0; i < ALPHA * ALPHA; ++i)
            {
                float above = 1.0f;
                for (int l = layers - 1; l >= 0; --l)
                {
                    float a = l == 0 ? 1.0f : alpha[l][i];
                    c.weight[l][i] = a * above;
                    above *= 1.0f - a;
                }
            }
        }

        // weight of each texture at a point of the tile, given as offsets from its corner in yards
        std::map<std::string, float> At(float down, float right) const
        {
            std::map<std::string, float> result;
            int row = (int)(down / CHUNK), col = (int)(right / CHUNK);
            if (row < 0 || row > 15 || col < 0 || col > 15 || !chunks[row][col].present)
                return result;
            Chunk const& c = chunks[row][col];
            int ar = std::min(ALPHA - 1, (int)((down - row * CHUNK) / CHUNK * ALPHA));
            int ac = std::min(ALPHA - 1, (int)((right - col * CHUNK) / CHUNK * ALPHA));
            for (size_t l = 0; l < c.layerTexture.size(); ++l)
                if (c.layerTexture[l] < textures.size())
                    result[Lower(textures[c.layerTexture[l]])] += c.weight[l][ar * ALPHA + ac];
            return result;
        }
    };

    std::string AdtName(Map const& map, int x, int y)
    {
        char name[256];
        snprintf(name, sizeof(name), "World\\Maps\\%s\\%s_%d_%d.adt", map.name, map.name, x, y);
        return name;
    }

    // The floor of a WMO: its collision faces that face up, in the model's own coordinates.
    struct Floor
    {
        std::string texture;
        float v[3][3];
        float Area() const
        {
            float u[3], w[3];
            for (int k = 0; k < 3; ++k) { u[k] = v[1][k] - v[0][k]; w[k] = v[2][k] - v[0][k]; }
            float n[3] = { u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0] };
            return std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) / 2;
        }
    };

    std::vector<Floor> const& WmoFloors(std::string const& root)
    {
        static std::map<std::string, std::vector<Floor>> cache;
        auto found = cache.find(Lower(root));
        if (found != cache.end())
            return found->second;
        std::vector<Floor>& floors = cache[Lower(root)];

        std::vector<uint8> data;
        if (!LoadFile(root, data))
            return floors;
        std::string names;
        std::vector<uint32> materialTexture;
        uint32 groups = 0;
        Chunks(data, 0, data.size(), [&](char const* id, size_t at, uint32 size)
        {
            if (!strcmp(id, "MOTX"))
                names.assign((char const*)&data[at], size);
            else if (!strcmp(id, "MOMT"))
                for (uint32 i = 0; i + 64 <= size; i += 64)
                    materialTexture.push_back(Read32(&data[at + i + 12]));
            else if (!strcmp(id, "MOHD"))
                groups = Read32(&data[at + 4]);
        });

        std::string base = root.substr(0, root.size() - 4);
        for (uint32 g = 0; g < groups; ++g)
        {
            char name[512];
            snprintf(name, sizeof(name), "%s_%03u.wmo", base.c_str(), g);
            std::vector<uint8> group;
            if (!LoadFile(name, group))
                continue;
            size_t mogp = 0, mogpSize = 0;
            Chunks(group, 0, group.size(), [&](char const* id, size_t at, uint32 size) { if (!strcmp(id, "MOGP")) { mogp = at; mogpSize = size; } });
            if (!mogp)
                continue;
            size_t mopy = 0, movi = 0, movt = 0;
            uint32 faces = 0, vertices = 0;
            Chunks(group, mogp + 68, mogp + mogpSize, [&](char const* id, size_t at, uint32 size)
            {
                if (!strcmp(id, "MOPY")) { mopy = at; faces = size / 2; }
                else if (!strcmp(id, "MOVI")) movi = at;
                else if (!strcmp(id, "MOVT")) { movt = at; vertices = size / 12; }
            });
            if (!mopy || !movi || !movt)
                continue;
            for (uint32 f = 0; f < faces; ++f)
            {
                uint8 flags = group[mopy + f * 2], material = group[mopy + f * 2 + 1];
                bool render = (flags & 0x20) && !(flags & 0x04);  // as the vmap extractor: collision, or rendered and not detail
                if (!((flags & 0x08) || render) || material == 0xFF)
                    continue;
                uint16 index[3];
                memcpy(index, &group[movi + f * 6], 6);
                Floor floor;
                bool ok = true;
                for (int k = 0; k < 3; ++k)
                {
                    if (index[k] >= vertices) { ok = false; break; }
                    for (int d = 0; d < 3; ++d)
                        floor.v[k][d] = ReadFloat(&group[movt + index[k] * 12 + d * 4]);
                }
                if (!ok)
                    continue;
                float u[3], w[3];
                for (int k = 0; k < 3; ++k) { u[k] = floor.v[1][k] - floor.v[0][k]; w[k] = floor.v[2][k] - floor.v[0][k]; }
                float nz = u[0] * w[1] - u[1] * w[0], len = 2 * floor.Area();
                if (len <= 0 || nz / len < 0.7f)            // floors only (z is up in a WMO)
                    continue;
                floor.texture = material < materialTexture.size() && materialTexture[material] < names.size()
                    ? Lower(std::string(names.c_str() + materialTexture[material])) : "?";
                floors.push_back(floor);
            }
        }
        return floors;
    }

    // A placed WMO's vertex in world coordinates, as the move map generator places it (TerrainBuilder::loadVMap).
    struct Transform
    {
        float m[3][3];
        float position[3];
        explicit Transform(Placement const& place)
        {
            // fixCoords (vmap extractor): (z, x, y); then less the 32 tiles the generator takes off
            position[0] = place.pos[2] - 32 * TILE;
            position[1] = place.pos[0] - 32 * TILE;
            position[2] = place.pos[1];
            // G3D::Matrix3::fromEulerAnglesXYZ(pi*rot.z/-180, pi*rot.x/-180, pi*rot.y/-180) = Rx * Ry * Rz
            float const k = 3.14159265f / -180.0f;
            float x = place.rot[2] * k, y = place.rot[0] * k, z = place.rot[1] * k;
            float rx[3][3] = { {1, 0, 0}, {0, std::cos(x), -std::sin(x)}, {0, std::sin(x), std::cos(x)} };
            float ry[3][3] = { {std::cos(y), 0, std::sin(y)}, {0, 1, 0}, {-std::sin(y), 0, std::cos(y)} };
            float rz[3][3] = { {std::cos(z), -std::sin(z), 0}, {std::sin(z), std::cos(z), 0}, {0, 0, 1} };
            float yz[3][3];
            Multiply(ry, rz, yz);
            Multiply(rx, yz, m);
        }
        static void Multiply(float const a[3][3], float const b[3][3], float out[3][3])
        {
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j)
                    out[i][j] = a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j];
        }
        // G3D's vector * matrix (a row vector), plus position, then mirrored along both horizontal axes
        void Apply(float const v[3], float out[3]) const
        {
            for (int i = 0; i < 3; ++i)
                out[i] = v[0] * m[0][i] + v[1] * m[1][i] + v[2] * m[2][i] + position[i];
            out[0] = -out[0];
            out[1] = -out[1];
        }
    };

    // every WMO placed on the map once (a big one is listed on each ADT it touches), with its model name
    std::vector<std::pair<Placement, std::string>> Placements(Map const& map)
    {
        std::vector<std::pair<Placement, std::string>> result;
        std::set<uint32> seen;
        for (int x = 0; x < 64; ++x)
            for (int y = 0; y < 64; ++y)
            {
                Adt adt;
                if (!adt.Load(AdtName(map, x, y)))
                    continue;
                for (Placement const& place : adt.placements)
                {
                    if ((place.flags & 0x1) || !seen.insert(place.uniqueId).second)  // destructible: not in the vmaps
                        continue;
                    std::string model = adt.Model(place);
                    if (!model.empty())
                        result.emplace_back(place, model);
                }
            }
        return result;
    }

    int Textures()
    {
        std::map<std::string, double> coverage;
        const double cellArea = (CHUNK / ALPHA) * (CHUNK / ALPHA);
        for (Map const& map : MAPS)
            for (int x = 0; x < 64; ++x)
                for (int y = 0; y < 64; ++y)
                {
                    Adt adt;
                    if (!adt.Load(AdtName(map, x, y)))
                        continue;
                    for (auto& row : adt.chunks)
                        for (auto& c : row)
                            for (size_t l = 0; l < c.layerTexture.size(); ++l)
                            {
                                if (c.layerTexture[l] >= adt.textures.size())
                                    continue;
                                double sum = 0;
                                for (float w : c.weight[l])
                                    sum += w;
                                coverage[Lower(adt.textures[c.layerTexture[l]])] += sum * cellArea;
                            }
                }
        for (auto& [name, area] : coverage)
            printf("%.0f\t%s\n", area, name.c_str());
        return 0;
    }

    int WmoTextures()
    {
        std::map<std::string, double> area;
        for (Map const& map : MAPS)
            for (auto& [place, model] : Placements(map))
                for (Floor const& floor : WmoFloors(model))
                    area[floor.texture] += floor.Area();
        for (auto& [name, a] : area)
            printf("%.0f\t%s\n", a, name.c_str());
        return 0;
    }

    int Wmo(std::string const& root)
    {
        std::map<std::string, double> area;
        for (Floor const& floor : WmoFloors(root))
            area[floor.texture] += floor.Area();
        for (auto& [name, a] : area)
            printf("%.0f\t%s\n", a, name.c_str());
        return 0;
    }

    // world position to the ADT holding it, and offsets within it from its corner of greatest X and Y
    void Locate(float wx, float wy, int& adtX, int& adtY, float& down, float& right)
    {
        float gx = 32.0f - wx / TILE, gy = 32.0f - wy / TILE;   // grid row (from X), grid column (from Y)
        adtY = (int)std::floor(gx);                             // the ADT's second number
        adtX = (int)std::floor(gy);                             // the ADT's first number
        down = (gx - adtY) * TILE;
        right = (gy - adtX) * TILE;
    }

    int Points(std::string const& file)
    {
        std::ifstream in(file);
        std::string line;
        std::map<std::string, Adt> cache;
        while (std::getline(in, line))
        {
            unsigned mapId;
            float wx, wy;
            if (sscanf(line.c_str(), "%u %f %f", &mapId, &wx, &wy) != 3)
                continue;
            Map const* map = nullptr;
            for (Map const& m : MAPS)
                if (m.id == mapId)
                    map = &m;
            if (!map)
                continue;

            int ax, ay;
            float down, right;
            Locate(wx, wy, ax, ay, down, right);
            std::string name = AdtName(*map, ax, ay);
            auto it = cache.find(name);
            if (it == cache.end())
            {
                Adt adt;
                adt.Load(name);
                it = cache.emplace(name, std::move(adt)).first;
            }

            printf("%u %.1f %.1f", mapId, wx, wy);
            for (auto& [texture, weight] : it->second.At(down, right))
                if (weight > 0.01f)
                    printf("\t%s=%.2f", texture.c_str(), weight);
            printf("\n");
        }
        return 0;
    }

    const float PATROL_HALF_WIDTH = 2.5f;       // a corridor about five yards wide along each patrol step

    int Extract(std::string const& listFile, std::string const& out, std::string const& patrolFile)
    {
        std::set<std::string> roads;
        std::ifstream in(listFile);
        std::string line;
        while (std::getline(in, line))
        {
            line = line.substr(0, line.find('#'));
            while (!line.empty() && isspace((unsigned char)line.back()))
                line.pop_back();
            if (!line.empty())
                roads.insert(Lower(line));
        }
        mkdir(out.c_str(), 0755);

        int written = 0;
        for (Map const& map : MAPS)
        {
            std::map<std::pair<int, int>, std::vector<uint8>> grids;   // by (ADT x, ADT y)
            auto grid = [&](int ax, int ay) -> std::vector<uint8>& {
                auto& g = grids[{ ax, ay }];
                if (g.empty())
                    g.assign(ROAD_GRID * ROAD_GRID, 0);
                return g;
            };

            // terrain
            for (int x = 0; x < 64; ++x)
                for (int y = 0; y < 64; ++y)
                {
                    Adt adt;
                    if (!adt.Load(AdtName(map, x, y)))
                        continue;
                    const int per = ROAD_GRID / 16;                 // grid cells per chunk side
                    const int share = (ALPHA / per) * (ALPHA / per); // alpha cells per grid cell
                    for (int row = 0; row < 16; ++row)
                        for (int col = 0; col < 16; ++col)
                        {
                            auto const& c = adt.chunks[row][col];
                            for (size_t l = 0; l < c.layerTexture.size(); ++l)
                            {
                                if (c.layerTexture[l] >= adt.textures.size() || !roads.count(Lower(adt.textures[c.layerTexture[l]])))
                                    continue;
                                std::vector<uint8>& g = grid(x, y);
                                for (int i = 0; i < ALPHA * ALPHA; ++i)
                                {
                                    int r = row * per + (i / ALPHA) * per / ALPHA, cc = col * per + (i % ALPHA) * per / ALPHA;
                                    uint8& cell = g[r * ROAD_GRID + cc];
                                    cell = (uint8)std::min(255, cell + (int)std::lround(c.weight[l][i] * 255.0f / share));
                                }
                            }
                        }
                }

            // the floors of buildings, drawn from above: every grid cell whose centre a road floor covers
            for (auto& [place, model] : Placements(map))
            {
                Transform transform(place);
                for (Floor const& floor : WmoFloors(model))
                {
                    if (!roads.count(floor.texture))
                        continue;
                    float p[3][3];
                    for (int k = 0; k < 3; ++k)
                        transform.Apply(floor.v[k], p[k]);
                    float minX = std::min({ p[0][0], p[1][0], p[2][0] }), maxX = std::max({ p[0][0], p[1][0], p[2][0] });
                    float minY = std::min({ p[0][1], p[1][1], p[2][1] }), maxY = std::max({ p[0][1], p[1][1], p[2][1] });
                    float denominator = (p[1][1] - p[2][1]) * (p[0][0] - p[2][0]) + (p[2][0] - p[1][0]) * (p[0][1] - p[2][1]);
                    if (std::fabs(denominator) < 1e-6f)
                        continue;
                    // cell centres on the grid: X = (32 - (row + 0.5) / ROAD_GRID - adtY) * TILE, likewise Y
                    for (float wx = std::floor(maxX / ROAD_CELL) * ROAD_CELL + ROAD_CELL / 2; wx >= minX - ROAD_CELL; wx -= ROAD_CELL)
                        for (float wy = std::floor(maxY / ROAD_CELL) * ROAD_CELL + ROAD_CELL / 2; wy >= minY - ROAD_CELL; wy -= ROAD_CELL)
                        {
                            float a = ((p[1][1] - p[2][1]) * (wx - p[2][0]) + (p[2][0] - p[1][0]) * (wy - p[2][1])) / denominator;
                            float b = ((p[2][1] - p[0][1]) * (wx - p[2][0]) + (p[0][0] - p[2][0]) * (wy - p[2][1])) / denominator;
                            if (a < 0 || b < 0 || a + b > 1)
                                continue;
                            int ax, ay;
                            float down, right;
                            Locate(wx, wy, ax, ay, down, right);
                            if (ax < 0 || ax > 63 || ay < 0 || ay > 63)
                                continue;
                            int r = std::min(ROAD_GRID - 1, (int)(down / ROAD_CELL)), c = std::min(ROAD_GRID - 1, (int)(right / ROAD_CELL));
                            grid(ax, ay)[r * ROAD_GRID + c] = 255;
                        }
                }
            }

            // patrol routes of friendly creatures: where they walk is street
            if (!patrolFile.empty())
            {
                std::ifstream patrols(patrolFile);
                std::string step;
                while (std::getline(patrols, step))
                {
                    unsigned mapId;
                    float x1, y1, x2, y2;
                    if (sscanf(step.c_str(), "%u %f %f %f %f", &mapId, &x1, &y1, &x2, &y2) != 5 || mapId != map.id)
                        continue;
                    float dx = x2 - x1, dy = y2 - y1, length2 = dx * dx + dy * dy;
                    float w = PATROL_HALF_WIDTH + ROAD_CELL;
                    for (float wx = std::floor(std::max(x1, x2) / ROAD_CELL) * ROAD_CELL + ROAD_CELL / 2 + ROAD_CELL; wx >= std::min(x1, x2) - w; wx -= ROAD_CELL)
                        for (float wy = std::floor(std::max(y1, y2) / ROAD_CELL) * ROAD_CELL + ROAD_CELL / 2 + ROAD_CELL; wy >= std::min(y1, y2) - w; wy -= ROAD_CELL)
                        {
                            float t = length2 > 0 ? std::clamp(((wx - x1) * dx + (wy - y1) * dy) / length2, 0.0f, 1.0f) : 0.0f;
                            float ex = x1 + t * dx - wx, ey = y1 + t * dy - wy;
                            if (ex * ex + ey * ey > PATROL_HALF_WIDTH * PATROL_HALF_WIDTH)
                                continue;
                            int ax, ay;
                            float down, right;
                            Locate(wx, wy, ax, ay, down, right);
                            if (ax < 0 || ax > 63 || ay < 0 || ay > 63)
                                continue;
                            int r = std::min(ROAD_GRID - 1, (int)(down / ROAD_CELL)), c = std::min(ROAD_GRID - 1, (int)(right / ROAD_CELL));
                            grid(ax, ay)[r * ROAD_GRID + c] = 255;
                        }
                }
            }

            for (auto& [tile, g] : grids)
            {
                if (std::none_of(g.begin(), g.end(), [](uint8 v) { return v > 0; }))
                    continue;
                // named as the server's maps: map id, grid row (the ADT's second number), grid column
                char name[512];
                snprintf(name, sizeof(name), "%s/%03u%02d%02d.road", out.c_str(), map.id, tile.second, tile.first);
                FILE* f = fopen(name, "wb");
                if (!f)
                    return 1;
                fwrite(g.data(), 1, g.size(), f);
                fclose(f);
                ++written;
            }
        }
        fprintf(stderr, "%d tiles with roads\n", written);
        return 0;
    }
}

int main(int argc, char* argv[])
{
    if (argc < 3)
    {
        fprintf(stderr, "usage: %s <client dir> textures | wmotextures | points <file> | models <adt> | wmo <wmo> | extract <list> <out dir> [<patrols>]\n", argv[0]);
        return 1;
    }
    OpenArchives(argv[1]);
    std::string mode = argv[2];
    int result = 1;
    if (mode == "textures")
        result = Textures();
    else if (mode == "wmotextures")
        result = WmoTextures();
    else if (mode == "points" && argc > 3)
        result = Points(argv[3]);
    else if (mode == "models" && argc > 3)
    {
        Adt adt;
        result = adt.Load(argv[3]) ? 0 : 1;
        for (auto& m : adt.models)
            printf("%s\n", m.c_str());
    }
    else if (mode == "wmo" && argc > 3)
        result = Wmo(argv[3]);
    else if (mode == "extract" && argc > 4)
        result = Extract(argv[3], argv[4], argc > 5 ? argv[5] : "");
    for (auto* archive : gOpenArchives)
        archive->close();
    return result;
}
