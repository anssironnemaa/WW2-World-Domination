#!/usr/bin/env python3
"""Builds client/public/worldmap.svg and client/src/data/adjacency.ts.

Usage:  python3 scripts/generate-map.py <admin1.geojson>

Input is Natural Earth 1:10m "admin 1 - states, provinces, lakes" as GeoJSON
(public domain, ne_10m_admin_1_states_provinces_lakes). It is 41 MB, so it is
not stored in the repo. Needs shapely >= 2.0.

Every province goes to exactly one territory (1939 borders where provinces allow
it), and all zones form one coverage whose borders are simplified once, so
neighbours always share the same line. Movement links are read off those borders.
"""
import json, math, re, sys, time
from collections import defaultdict
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape, box, Polygon, MultiPolygon, Point, LineString
from shapely.ops import unary_union, linemerge, polygonize
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parent.parent
OUT_SVG = ROOT / 'client/public/worldmap.svg'
OUT_ADJ = ROOT / 'client/src/data/adjacency.ts'
TERRITORIES_TS = ROOT / 'client/src/data/territories.ts'

W, H = 1400, 760
LON0 = -169.0          # cut through the Bering Strait so no landmass is split
LAT_TOP, LAT_BOTTOM = 81.5, -57.5
SIMPLIFY = 0.17        # px
GRID = 0.02            # px
MIN_ISLAND = 0.6      # px²

# ── Projection: Miller, plus smooth "lenses" that enlarge the crowded theatres ─
# (centre lon, lat, strength, sigma-x px, sigma-y px)
LENSES = [(16, 49.5, 1.15, 118, 82), (133, 35, 0.45, 62, 46)]

def miller(lat):
    return 1.25 * np.log(np.tan(np.pi / 4 + 0.4 * np.radians(lat)))

def raw_xy(lon, lat):
    s = W / 360
    x = (lon - LON0) * s
    y = -miller(lat) * W / (2 * np.pi)
    return x, y

def lens_xy(lon, lat):
    x, y = raw_xy(np.asarray(lon, float), np.asarray(lat, float))
    dx, dy = np.zeros_like(x), np.zeros_like(y)
    for clon, clat, k, sx, sy in LENSES:
        cx, cy = raw_xy(clon, clat)
        g = k * np.exp(-((x - cx) ** 2 / (2 * sx ** 2) + (y - cy) ** 2 / (2 * sy ** 2)))
        dx += (x - cx) * g
        dy += (y - cy) * g
    return x + dx, y + dy

_, _yt = lens_xy(np.array([-40.0]), np.array([LAT_TOP]))
_, _yb = lens_xy(np.array([-70.0]), np.array([LAT_BOTTOM]))
Y0, YS = float(_yt[0]), H / float(_yb[0] - _yt[0])

def project(lon, lat):
    x, y = lens_xy(lon, lat)
    return x, (y - Y0) * YS

def P(lon, lat):
    if lon < LON0: lon += 360
    x, y = project(np.array([lon]), np.array([lat]))
    return float(x[0]), float(y[0])

def to_px(geom):
    return shapely.transform(geom, lambda c: np.column_stack(project(c[:, 0], c[:, 1])))

def snap(ring):
    # Neighbouring provinces share vertices, so rounding keeps their borders identical.
    c = np.round(np.column_stack(project(ring[:, 0], ring[:, 1])) / GRID) * GRID
    c = c[np.concatenate([[True], np.any(np.abs(np.diff(c, axis=0)) > GRID / 2, axis=1)])]
    return c if len(c) >= 4 else None

def poly_px(p):
    shell = snap(np.asarray(p.exterior.coords))
    if shell is None: return []
    holes = [h for h in (snap(np.asarray(i.coords)) for i in p.interiors) if h is not None]
    return polys(shapely.make_valid(Polygon(shell, holes)))

def merge(geoms):
    g = shapely.union_all(list(geoms), grid_size=GRID)
    return MultiPolygon(polys(g)) if g.geom_type == 'GeometryCollection' else g

_t = time.time()
def step(msg):
    print(f'[{time.time() - _t:5.1f}s] {msg}', flush=True)

def polys(g):
    if g is None or g.is_empty: return []
    if g.geom_type == 'Polygon': return [g]
    if hasattr(g, 'geoms'): return [p for s in g.geoms for p in polys(s)]
    return []

# ── Province → territory ──────────────────────────────────────────────────────
COUNTRY = {}
def assign(tid, names):
    for n in names.split('|'): COUNTRY[n] = tid

assign('t9', 'Greenland|Iceland|Faroe Islands')
assign('t10', 'Mexico|Guatemala|Belize|Honduras|El Salvador|Nicaragua|Costa Rica|Panama|Cuba|Haiti|Dominican Republic|Jamaica|'
              'Puerto Rico|The Bahamas|Trinidad and Tobago|Barbados|Grenada|Saint Lucia|Dominica|Antigua and Barbuda|'
              'Saint Vincent and the Grenadines|Saint Kitts and Nevis|US Naval Base Guantanamo Bay|Turks and Caicos Islands|'
              'Curaçao|Aruba|Caribbean Netherlands|United States Virgin Islands|British Virgin Islands|Cayman Islands|Montserrat|Anguilla|'
              'Saint Martin|Sint Maarten|Saint Barthelemy')
assign('t11', 'Venezuela|Colombia|Guyana|Suriname')
assign('t12', 'Brazil')
assign('t13', 'Argentina|Chile|Uruguay|Paraguay')
assign('t14', 'Peru|Ecuador|Bolivia')
assign('t15', 'United Kingdom|Isle of Man|Jersey|Guernsey')
assign('t16', 'Ireland')
assign('t18', 'Monaco')
assign('t19', 'Spain|Portugal|Andorra|Gibraltar')
assign('t20', 'Belgium|Netherlands|Luxembourg')
assign('t21', 'Denmark')
assign('t22', 'Norway')
assign('t23', 'Sweden')
assign('t28', 'Austria|Czech Republic|Slovakia')
assign('t29', 'Switzerland|Liechtenstein')
assign('t30', 'Poland')
assign('t31', 'Romania|Moldova')
assign('t32', 'Hungary')
assign('t33', 'Slovenia|Croatia|Bosnia and Herzegovina|Republic of Serbia|Montenegro|Kosovo|Macedonia|Albania|Greece')
assign('t34', 'Bulgaria')
assign('t35', 'Turkey')
assign('t36', 'Estonia|Latvia|Lithuania')
assign('t37', 'Belarus')
assign('t38', 'Ukraine')
assign('t40', 'Georgia|Armenia|Azerbaijan')
assign('t41', 'Turkmenistan|Uzbekistan|Kyrgyzstan|Tajikistan|Baykonur Cosmodrome')
assign('t42', 'Mongolia')
assign('t44', 'Finland|Aland')
assign('t45', 'Morocco|Algeria|Tunisia|Western Sahara')
assign('t46', 'Libya')
assign('t47', 'Egypt|Cyprus|Northern Cyprus|Akrotiri Sovereign Base Area|Dhekelia Sovereign Base Area')
assign('t48', 'Israel|West Bank|Gaza Strip|Jordan|Syria|Lebanon|Saudi Arabia|Yemen|Oman|United Arab Emirates|Qatar|Bahrain|Kuwait')
assign('t49', 'Iran|Iraq|Afghanistan')
assign('t50', 'Mauritania|Mali|Niger|Senegal|Gambia|Guinea|Guinea Bissau|Sierra Leone|Liberia|Ivory Coast|Burkina Faso|Ghana|Togo|Benin|Nigeria|Cape Verde')
assign('t51', 'Sudan|S. Sudan|Eritrea|Djibouti|Ethiopia|Somalia|Somaliland|Kenya|Uganda|United Republic of Tanzania|Rwanda|Burundi')
assign('t52', 'South Africa|Namibia|Botswana|Zimbabwe|Zambia|Malawi|Mozambique|Angola|Lesotho|Swaziland|Madagascar')
assign('t53', 'Democratic Republic of the Congo|Republic of the Congo|Gabon|Cameroon|Central African Republic|Chad|Equatorial Guinea')
assign('t55', 'San Marino|Vatican')
assign('t56', 'India|Pakistan|Bangladesh|Myanmar|Sri Lanka|Nepal|Bhutan|Siachen Glacier')
assign('t57', 'Malaysia|Singapore')
assign('t58', 'Indonesia|Brunei|East Timor')
assign('t59', 'Vietnam|Laos|Cambodia')
assign('t60', 'Thailand')
assign('t62', 'Hong Kong S.A.R.|Macau S.A.R')
assign('t64', 'North Korea|South Korea|Taiwan')
assign('t6', 'Philippines')
assign('t70', 'Guam|Northern Mariana Islands')
assign('t67', 'Marshall Islands|Kiribati|Federated States of Micronesia')
assign('t68', 'Australia|New Zealand')
assign('t69', 'Papua New Guinea|Solomon Islands|Vanuatu|New Caledonia')

PROVINCE = {}
def prov(country, tid, names, key='name'):
    for n in names.split('|'): PROVINCE[(country, key, n)] = tid

US = 'United States of America'
prov(US, 't3', 'Washington|Oregon|California|Nevada|Arizona|New Mexico|Idaho|Utah|Montana|Wyoming|Colorado')
prov(US, 't2', 'North Dakota|South Dakota|Nebraska|Kansas|Oklahoma|Texas|Minnesota|Iowa|Missouri|Arkansas|Louisiana|Wisconsin|Illinois|Michigan|Indiana|Ohio')
prov(US, 't4', 'Alaska')
prov(US, 't5', 'Hawaii')
prov(US, 't1', 'Maine|New Hampshire|Vermont|Massachusetts|Rhode Island|Connecticut|New York|New Jersey|Pennsylvania|Delaware|Maryland|'
               'District of Columbia|Virginia|West Virginia|Kentucky|Tennessee|North Carolina|South Carolina|Georgia|Florida|Alabama|Mississippi')
prov('Canada', 't7', 'Ontario|Québec|New Brunswick|Nova Scotia|Prince Edward Island|Newfoundland and Labrador')
prov('Canada', 't8', 'British Columbia|Alberta|Saskatchewan|Manitoba|Yukon|Northwest Territories|Nunavut')
prov('France', 't17', 'Hauts-de-France|Grand Est|Normandie|Bretagne|Île-de-France|Centre-Val de Loire|Pays de la Loire', 'region')
prov('France', 't18', "Nouvelle-Aquitaine|Occitanie|Auvergne-Rhône-Alpes|Provence-Alpes-Côte-d'Azur|Bourgogne-Franche-Comté|Corse", 'region')
prov('France', 't11', 'Guyane française', 'region')
prov('France', 't10', 'Guadeloupe|Martinique', 'region')
prov('Italy', 't54', "Valle d'Aosta|Piemonte|Lombardia|Trentino-Alto Adige|Liguria|Emilia-Romagna|Veneto|Friuli-Venezia Giulia", 'region')
prov('Italy', 't55', 'Marche|Abruzzo|Molise|Apulia|Basilicata|Calabria|Campania|Lazio|Toscana|Sicily|Sardegna|Umbria', 'region')
prov('Germany', 't24', 'Berlin|Brandenburg|Sachsen|Sachsen-Anhalt|Mecklenburg-Vorpommern|Thüringen|Schleswig-Holstein|Hamburg|Niedersachsen|Bremen')
prov('Germany', 't25', 'Nordrhein-Westfalen|Rheinland-Pfalz|Saarland')
prov('Germany', 't26', 'Bayern|Baden-Württemberg|Hessen')
prov('Poland', 't24', 'West Pomeranian|Lubusz|Lower Silesian|Opole')
prov('Poland', 't27', 'Warmian-Masurian')
prov('Lithuania', 't27', 'Klaipedos')
prov('Lithuania', 't30', 'Vilniaus')
prov('Belarus', 't30', 'Brest|Grodno')
prov('Ukraine', 't30', "Volyn|Rivne|L'viv|Ivano-Frankivs'k|Ternopil'")
prov('Ukraine', 't32', 'Transcarpathia')
prov('Ukraine', 't31', 'Chernivtsi')
prov('Malaysia', 't58', 'Sabah|Sarawak|Labuan')
RU = 'Russia'
prov(RU, 't27', 'Kaliningrad')
prov(RU, 't36', "Leningrad|City of St. Petersburg|Pskov|Novgorod|Karelia|Murmansk|Arkhangel'sk")
prov(RU, 't38', 'Crimea|Sevastopol')
prov(RU, 't39', "Smolensk|Bryansk|Kursk|Belgorod|Voronezh|Saratov|Volgograd|Lipetsk|Tambov|Tatarstan|Ul'yanovsk|Penza|Orel|Mordovia|Kaluga|"
                "Kostroma|Yaroslavl'|Vladimir|Ryazan'|Ivanovo|Nizhegorod|Tula|Chuvash|Vologda|Tver'|Moskovskaya|Moskva|Mariy-El|Kirov|Samara")
prov(RU, 't40', "Krasnodar|Karachay-Cherkess|Kabardin-Balkar|North Ossetia|Ingush|Chechnya|Dagestan|Rostov|Astrakhan'|Kalmyk|Stavropol'|Adygey")
prov(RU, 't41', "Sverdlovsk|Chelyabinsk|Perm'|Bashkortostan|Orenburg|Kurgan|Udmurt|Komi|Nenets")
prov(RU, 't42', "Tyumen'|Khanty-Mansiy|Yamal-Nenets|Omsk|Tomsk|Novosibirsk|Kemerovo|Altay|Gorno-Altay|Krasnoyarsk|Khakass|Tuva|Irkutsk|Buryat")
prov(RU, 't43', "Chita|Amur|Yevrey|Khabarovsk|Primor'ye|Sakhalin|Sakha (Yakutia)|Maga Buryatdan|Kamchatka|Chukchi Autonomous Okrug")
prov('Kazakhstan', 't41', 'West Kazakhstan|Atyrau|Mangghystau|Aqtöbe|Qyzylorda|South Kazakhstan|Zhambyl|Qostanay')
prov('Kazakhstan', 't42', 'East Kazakhstan|Almaty|Almaty City|North Kazakhstan|Pavlodar|Aqmola|Astana|Qaraghandy')
prov('China', 't61', 'Xinjiang|Xizang|Qinghai|Gansu|Ningxia|Shaanxi|Sichuan|Chongqing|Yunnan|Guizhou|Guangxi|Hunan')
prov('China', 't62', 'Hubei|Henan|Shanxi|Hebei|Beijing|Tianjin|Shandong|Jiangsu|Anhui|Shanghai|Zhejiang|Fujian|Jiangxi|Guangdong|Hainan')
prov('China', 't63', 'Heilongjiang|Jilin|Liaoning')
prov('Japan', 't66', 'Kagoshima|Ōita|Fukuoka|Saga|Nagasaki|Kumamoto|Miyazaki|Tokushima|Kagawa|Ehime|Kōchi|Okinawa')
prov('Japan', 't65', 'Shimane|Yamaguchi|Tottori|Hyōgo|Kyōto|Fukui|Ishikawa|Toyama|Niigata|Yamagata|Akita|Aomori|Iwate|Miyagi|Fukushima|Ibaraki|'
                     'Chiba|Tokyo|Kanagawa|Shizuoka|Aichi|Mie|Wakayama|Ōsaka|Okayama|Hiroshima|Hokkaidō|Gunma|Nagano|Tochigi|Gifu|Shiga|Saitama|Yamanashi|Nara')

SPLIT_COUNTRIES = {US, 'Canada', 'France', 'Italy', 'Germany', RU, 'Kazakhstan', 'China', 'Japan'}
SKIP = {('Norway', 'Bouvet Island'), ('Netherlands', 'St. Eustatius'), ('Netherlands', 'Saba'), ('Ecuador', 'Galápagos'), ('China', 'Paracel Islands')}

# Inner Mongolia is one province: Manchukuo held the east, the coast powers' zone the middle.
MONGOL_EAST = Polygon([(130, 54), (115.3, 54), (115.6, 47.5), (117.6, 46.4), (117.2, 44.6), (118.6, 43.2), (118.2, 41.5), (119, 40), (130, 40)])
MONGOL_WEST = Polygon([(95, 36), (106.9, 36), (106.6, 39.2), (107.7, 40.4), (106.9, 42.6), (95, 44)])

# Atolls are invisible at world scale, so island groups are drawn as enlarged islets.
ATOLLS = {
    't67': [(171.2, 7.1), (167.6, 8.9), (169.6, 5.9), (173.0, 1.4), (174.7, -1.3), (171.9, 3.1), (158.2, 6.9), (163.0, 5.3)],
    't70': [(144.8, 13.45), (145.7, 15.15), (145.9, 18.1)],
}
ENLARGE = {'t5': 2.3}

# ── Sea zones: later entries win, land always wins (lon in −169..191) ─────────
SEA = [
    ('sz_17', [[(-169, -5), (-66, -5), (-66, 20), (-95, 35), (-169, 35)], [(160, 0), (191, 0), (191, 35), (160, 35)]], (-141, 14), 'CENTRAL PACIFIC'),
    ('sz_16', [[(-169, 35), (-100, 35), (-100, 66), (-169, 66)], [(137.5, 35), (191, 35), (191, 66), (137.5, 66)]], (-146, 45), 'NORTH PACIFIC'),
    ('sz_19', [[(-169, -60), (-68, -60), (-68, -5), (-169, -5)], [(128, -60), (191, -60), (191, 0), (120.5, 0), (120.5, -8.6), (125.2, -8.9), (129.2, -14.9), (131, -20)]], (163, -31), 'SOUTH PACIFIC'),
    ('sz_13', [[(78, -60), (131, -60), (131, -20), (129.2, -14.9), (125.2, -8.9), (120.5, -8.6), (114, -8), (107, -7), (101.5, -0.5), (103.2, 1.2), (103.6, 1.9), (101.5, 5), (99.3, 8), (99, 17), (90, 28), (78, 28)]], (90, -22), 'EASTERN INDIAN OCEAN'),
    ('sz_12', [[(20, -60), (78, -60), (78, 28), (30, 28), (20, -30)]], (64, -14), 'WESTERN INDIAN OCEAN'),
    ('sz_1', [[(-82, 30), (-62, 30), (-30, 41), (-27, 58), (-22, 64.8), (-40, 65.3), (-53, 66.5), (-57, 65.5), (-61.5, 61.8), (-64.5, 60.4), (-82, 50)]], (-44, 47), 'NORTH ATLANTIC'),
    ('sz_2', [[(-60.5, 0), (-28, 0), (-28, 15.5), (0, 15.5), (-5.45, 35.95), (-5.6, 36.3), (0, 41), (-30, 41), (-62, 30), (-75, 29), (-66, 18.3), (-61.4, 16), (-61, 10.4)]], (-41, 26), 'CENTRAL ATLANTIC'),
    ('sz_3', [[(-60, 0), (16, 0), (16, -28), (-14, -28), (-14, -36), (-60, -36)]], (-20, -17), 'SOUTH ATLANTIC'),
    ('sz_23', [[(-28, 0), (16, 0), (16, 15.5), (-28, 15.5)]], (-14, 5), 'WEST AFRICAN COAST'),
    ('sz_21', [[(-14, -60), (20, -60), (20, -28), (-14, -28)]], (3, -43), 'CAPE OF GOOD HOPE'),
    ('sz_22', [[(-68, -60), (-14, -60), (-14, -36), (-68, -36)]], (-38, -46), 'FAR SOUTH ATLANTIC'),
    ('sz_25', [[(-30, 41), (0, 41), (3, 47), (-1.5, 48.6), (-5, 48.45), (-5.4, 50.2), (-3, 53), (-4.6, 58.4), (-1.3, 60.4), (-7, 62.1), (-14, 64.9), (-22, 64.8), (-27, 58)]], (-17, 51), 'NE ATLANTIC'),
    ('sz_4', [[(-99, 17.5), (-88.5, 17.8), (-87.2, 21.2), (-84.6, 22.2), (-80, 22), (-75.5, 20.4), (-71, 18.9), (-66, 18.3), (-75, 29), (-82, 30.3), (-99, 33)]], (-90.5, 25.5), 'GULF OF MEXICO'),
    ('sz_24', [[(-88.5, 17.8), (-87.2, 21.2), (-84.6, 22.2), (-80, 22), (-75.5, 20.4), (-71, 18.9), (-66, 18.3), (-61.4, 16), (-61, 10.4), (-66, 8), (-76, 6), (-78, 8.6), (-79.7, 9.05), (-81.5, 8.6), (-84.5, 10.4), (-87, 14)]], (-73, 14.6), 'CARIBBEAN'),
    ('sz_5', [[(-169, 66), (-141, 66), (-110, 62), (-98, 50), (-78, 50), (-70, 60), (-64.5, 60.4), (-61.5, 61.8), (-57, 65.5), (-53, 66.5), (-40, 65.3), (-22, 64.8), (-14, 64.9), (-7, 62.1), (-1.3, 60.4), (5.5, 61.9), (14, 64), (26, 67.5), (30, 67.2), (30, 63), (46, 60), (191, 66), (191, 85), (-169, 85)]], (1, 69.5), 'ARCTIC / NORWEGIAN SEA'),
    ('sz_7', [[(-5, 48.45), (-1.5, 48.6), (3, 47), (9.5, 53), (9.4, 55.4), (10.4, 55.3), (11.7, 55.6), (13.6, 56), (16, 60), (5.5, 61.9), (-1.3, 60.4), (-4.6, 58.4), (-3, 53), (-5.4, 50.2)]], (3.2, 56.6), 'NORTH SEA'),
    ('sz_6', [[(9.5, 53), (9.4, 55.4), (10.4, 55.3), (11.7, 55.6), (13.6, 56), (16, 60), (16, 66.5), (26, 66.5), (31, 61), (31, 53)]], (19.6, 57.2), 'BALTIC'),
    ('sz_8', [[(-5.45, 35.95), (-5.6, 36.3), (0, 41), (2, 45), (10, 45), (11.5, 43.5), (15.3, 40.6), (16.2, 38.8), (15.65, 38.2), (14.5, 37.6), (12.6, 37.7), (10.9, 36.95), (9, 33), (-5.4, 33)]], (5.5, 39.2), 'W. MEDITERRANEAN'),
    ('sz_9', [[(10.9, 36.95), (12.6, 37.7), (14.5, 37.6), (15.65, 38.2), (16.2, 38.8), (15.3, 40.6), (11.5, 43.5), (11, 46.2), (20, 46.2), (24, 41.7), (28.9, 41.7), (29.12, 41.1), (30, 40), (37, 38), (37, 30.3), (32.5, 30.3), (9, 29), (9, 33)]], (25, 34.1), 'E. MEDITERRANEAN'),
    ('sz_10', [[(26.5, 41.7), (28.9, 41.7), (29.12, 41.1), (30, 40), (42.5, 40), (42.5, 48), (26.5, 48)]], (34.3, 43.4), 'BLACK SEA'),
    ('sz_11', [[(32, 30.3), (36, 30), (45, 16), (52.3, 16), (51.2, 11.7), (48, 9), (36, 10)]], (38.2, 20.5), 'RED SEA'),
    ('sz_20', [[(46, 31), (46, 27), (56.2, 24.5), (58.5, 22), (59.8, 22.4), (61.6, 25.4), (57, 29)]], (51.6, 27.2), 'PERSIAN GULF'),
    ('sz_18', [[(121, 24.5), (120.85, 22.1), (121, 18), (121, 15), (121.7, 13.6), (123, 10), (122, 7), (118, 5), (117, 1), (120.5, 0), (160, 0), (160, 35), (137.5, 35.2), (133, 34.6), (131.3, 33.9), (131, 31.6), (129.4, 28.3), (127.8, 26.4), (124, 24.4)]], (134, 17), 'PHILIPPINE SEA'),
    ('sz_14', [[(99.3, 8), (101.5, 5), (103.6, 1.9), (103.2, 1.2), (101.5, -0.5), (107, -7), (114, -8), (120.5, -8.6), (120.5, 0), (117, 1), (118, 5), (122, 7), (123, 10), (121.7, 13.6), (121, 15), (121, 18), (120.85, 22.1), (120.6, 23.5), (117, 24), (105, 24), (99.5, 16)]], (113.2, 13.4), 'SOUTH CHINA SEA'),
    ('sz_15', [[(117, 24), (120.6, 23.5), (121, 24.5), (124, 24.4), (127.8, 26.4), (129.4, 28.3), (131, 31.6), (131.3, 33.9), (133, 34.6), (137.5, 35.2), (140.5, 38), (140.7, 41.4), (142.2, 43.5), (142, 45.7), (142.7, 47), (142.5, 50), (141.6, 52.2), (138, 53), (117, 42)]], (134.4, 39.7), 'SEA OF JAPAN'),
]
CASPIAN = ('sz_26', (50.8, 41.6), 'CASPIAN')
INLAND_SEEDS = [(34, 43.4), (36.6, 46), (28.2, 40.7), (20, 58), (52, 27), (38, 21)]

# Links that no shared border shows: (a, b, name, lon, lat) — canals and straits.
CHOKEPOINTS = [
    ('sz_2', 'sz_8', 'Gibraltar', -5.5, 36.0),
    ('sz_9', 'sz_11', 'Suez', 32.4, 30.3),
    ('sz_9', 'sz_10', 'Bosphorus', 29.1, 41.1),
    ('sz_17', 'sz_24', 'Panama', -79.7, 9.1),
    ('sz_13', 'sz_14', 'Malacca', 103.4, 1.3),
    ('sz_6', 'sz_7', 'Danish Straits', 11.0, 55.5),
]
# The Wakhan corridor touches China only over a 4,900 m pass.
NO_PASSAGE = [{'t49', 't61'}]
STRAIT_LINKS = [('t65', 't66')]   # Kanmon strait, joined by tunnel from 1942

LABELS = {
    't1': ('EASTERN USA', -80.5, 37.6, 1), 't2': ('CENTRAL USA', -96, 40, 1), 't3': ('WESTERN USA', -113, 41.5, 1), 't4': ('ALASKA', -152, 65.2, 1),
    't5': ('HAWAII', None, None, 2), 't6': ('PHILIPPINES', 122.5, 12.6, 2), 't70': ('GUAM / MARIANAS', None, None, 2),
    't7': ('EASTERN CANADA', -75, 51.5, 1), 't8': ('WESTERN CANADA', -112, 58, 1), 't9': ('GREENLAND / ICELAND', -41, 72, 1),
    't10': ('C. AMERICA / CARIBBEAN', -102.5, 24, 2), 't11': ('VENEZUELA / COLOMBIA', -69.5, 5.5, 2), 't12': ('BRAZIL', -51, -10, 1),
    't13': ('ARGENTINA / CHILE', -65.5, -32, 2), 't14': ('PERU / ECUADOR', -73.5, -9, 2), 't15': ('UNITED KINGDOM', -1.7, 53, 2), 't16': ('IRELAND', -8, 53.4, 3),
    't17': ('N. FRANCE', 0.6, 47.7, 2), 't18': ('S. FRANCE', 2.6, 45.2, 2), 't19': ('SPAIN / PORTUGAL', -4.4, 40.6, 2), 't20': ('BENELUX', 5, 51.6, 3),
    't21': ('DENMARK', 9.3, 56.3, 3), 't22': ('NORWAY', 9.2, 61.4, 2), 't23': ('SWEDEN', 15.3, 62.4, 2), 't24': ('GERMANY', 11.6, 52.6, 1),
    't25': ('RUHR', 7.5, 51.0, 3), 't26': ('BAVARIA', 10.6, 49.3, 3), 't27': ('E. PRUSSIA', 21, 54.2, 3), 't28': ('AUSTRIA / BOHEMIA', 15.3, 48.9, 3),
    't29': ('SWITZ.', 8.2, 46.9, 3), 't30': ('POLAND', 21.3, 52.2, 1), 't31': ('ROMANIA', 25.2, 46, 2), 't32': ('HUNGARY', 19.6, 47.3, 3),
    't33': ('YUGOSLAVIA / GREECE', 19.8, 43.7, 3), 't34': ('BULGARIA', 25.2, 42.8, 3), 't35': ('TURKEY', 34, 39.3, 1), 't36': ('LENINGRAD', 32.5, 60, 2),
    't37': ('BELORUSSIA', 28.9, 54, 3), 't38': ('UKRAINE', 32.7, 49.2, 1), 't39': ('MOSCOW', 41, 54.6, 1), 't40': ('CAUCASUS', 44, 45.6, 2),
    't41': ('URALS', 58.5, 55.4, 1), 't42': ('SIBERIA', 92, 60, 1), 't43': ('SOVIET FAR EAST', 128, 62.5, 1), 't44': ('FINLAND', 26.3, 63.2, 2),
    't45': ('FRENCH N. AFRICA', 1, 29.5, 1), 't46': ('LIBYA', 17.5, 28, 1), 't47': ('EGYPT', 29, 27.5, 2), 't48': ('ARABIA / PALESTINE', 44.8, 24.6, 2),
    't49': ('PERSIA / IRAQ', 53, 33.5, 1), 't50': ('WEST AFRICA', 0.5, 14.5, 1), 't51': ('EAST AFRICA', 34.5, 7.5, 1), 't52': ('SOUTH AFRICA', 22.5, -21.5, 1),
    't53': ('BELGIAN CONGO', 22.5, 0.6, 1), 't54': ('N. ITALY', 9.9, 45.3, 3), 't55': ('ROME', 13.2, 42.2, 2), 't56': ('INDIA', 78.5, 23, 1),
    't57': ('MALAYA', 102.2, 4.2, 3), 't58': ('DUTCH EAST INDIES', 113.5, -0.3, 1), 't59': ('INDOCHINA', 105.6, 15.2, 3), 't60': ('SIAM', 101, 15.8, 3),
    't61': ('CHUNGKING', 101, 33, 1), 't62': ('SHANGHAI', 114.7, 32.4, 1), 't63': ('MANCHURIA', 125.8, 46.4, 2), 't64': ('KOREA', 127.7, 38.3, 3),
    't65': ('JAPAN', 138.3, 36.6, 2), 't66': ('KYUSHU', 131.2, 32.6, 3), 't67': ('GILBERT / MARSHALL', None, None, 2), 't68': ('AUSTRALIA', 134, -24.5, 1),
    't69': ('PAPUA / SOLOMONS', 146.5, -7.3, 2),
}
VC_AT = {'t1': (-77, 38.9), 't3': (-122.3, 37.8), 't5': (-157.9, 21.3), 't15': (-0.1, 51.5), 't56': (88.4, 22.6), 't47': (31.2, 30.0), 't39': (37.6, 55.75),
         't38': (30.5, 50.45), 't36': (30.3, 59.9), 't17': (2.35, 48.86), 't24': (13.4, 52.5), 't55': (12.5, 41.9), 't65': (139.7, 35.7),
         't62': (121.4, 31.2), 't6': (121, 14.6)}

OWNER_FILL = {'Germany': '#5C5C68', 'USSR': '#B3382E', 'UK': '#1F3E78', 'USA': '#8C9A4A', 'Japan': '#C99A2E', 'France': '#5B86C9', 'Italy': '#1F7A42', 'Neutral': '#C7BE9E'}


def load_provinces(path):
    groups, unassigned = defaultdict(list), defaultdict(float)
    for f in json.load(open(path))['features']:
        p = f['properties']
        admin, name, region = p['admin'], p.get('name'), p.get('region')
        if (admin, name) in SKIP: continue
        tid = PROVINCE.get((admin, 'name', name)) or PROVINCE.get((admin, 'region', region))
        if tid is None and admin not in SPLIT_COUNTRIES: tid = COUNTRY.get(admin)
        parts = []
        for g in polys(shapely.make_valid(shape(f['geometry']))):
            if g.bounds[2] <= LON0: g = shapely.affinity.translate(g, 360)
            elif g.bounds[0] < LON0: g = g.intersection(box(LON0, -90, 200, 90))
            parts += polys(g)
        if admin == 'China' and name == 'Inner Mongol':
            whole = unary_union(parts)
            groups['t63'] += polys(whole.intersection(MONGOL_EAST))
            groups['t61'] += polys(whole.intersection(MONGOL_WEST))
            groups['t62'] += polys(whole.difference(MONGOL_EAST).difference(MONGOL_WEST))
        elif tid is None:
            unassigned[f'{admin}/{name}' if admin in SPLIT_COUNTRIES else admin] += sum(g.area for g in parts)
        elif tid not in ATOLLS:
            groups[tid] += parts
    print('Not on the board:', ', '.join(sorted(k for k, a in unassigned.items() if a > 0.05)))
    return groups


def build_land(groups):
    land = {}
    for tid, parts in groups.items():
        g = merge(q for p in parts for q in poly_px(p))
        if tid in ENLARGE:
            k = ENLARGE[tid]
            big = max(polys(g), key=lambda q: q.area)
            near = [q for q in polys(g) if q.distance(big) < 25]
            c = MultiPolygon(near).centroid
            g = unary_union([shapely.affinity.scale(q, k, k, origin=c) for q in near])
        land[tid] = g
    for tid, pts in ATOLLS.items():
        islets = []
        for i, (lon, lat) in enumerate(pts):
            x, y = P(lon, lat)
            n = 9
            ring = [(x + (1.5 + 0.45 * math.sin(i * 2.1 + a * 2.7)) * math.cos(a * 2 * math.pi / n) * 1.25,
                     y + (1.5 + 0.45 * math.cos(i * 1.7 + a * 1.9)) * math.sin(a * 2 * math.pi / n)) for a in range(n)]
            islets.append(Polygon(ring))
        land[tid] = unary_union(islets)

    step('provinces dissolved')
    out = {}
    for tid in sorted(land, key=lambda t: land[t].area):
        g = land[tid]
        rivals = [o for o in out.values() if o.intersects(g)]
        if rivals: g = shapely.difference(g, merge(rivals), grid_size=GRID)
        out[tid] = MultiPolygon([q for q in polys(g) if tid in ATOLLS or tid in ENLARGE or q.area >= MIN_ISLAND])
    taken = merge(out.values())
    step('overlaps resolved')

    # Hand hairline cracks and ponds to whichever neighbour they touch most.
    cracks = shapely.difference(taken.buffer(0.12, join_style='mitre').buffer(-0.12, join_style='mitre'), taken, grid_size=GRID)
    ponds = [q for p in polys(taken) for q in map(Polygon, p.interiors) if q.area < 0.8]
    ids = list(out)
    tree = STRtree([out[i] for i in ids])
    extra = defaultdict(list)
    for c in polys(merge([*polys(cracks), *ponds])):
        near = [ids[k] for k in tree.query(c.buffer(0.05))]
        if not near: continue
        extra[max(near, key=lambda i: out[i].intersection(c.buffer(0.05)).area)].append(c)
    for tid, cs in extra.items(): out[tid] = merge([out[tid], *cs])
    step('cracks filled')
    return out


def build_sea(land):
    all_land = merge(land.values())
    frame = box(0, 0, W, H)
    water = shapely.difference(frame, all_land, grid_size=GRID)
    main = max(polys(water), key=lambda q: q.area)
    seeds = [Point(P(*s)) for s in INLAND_SEEDS]
    caspian_at = Point(P(*CASPIAN[1]))
    ocean, lakes, sea = [main], [], {}
    for q in polys(water):
        if q is main: continue
        if q.contains(caspian_at): sea[CASPIAN[0]] = q
        elif any(q.contains(s) for s in seeds) or q.intersects(frame.exterior): ocean.append(q)
        else: lakes.append(q)
    ocean = MultiPolygon(ocean)
    left = ocean
    for szid, rings, _, _ in reversed(SEA):
        area = unary_union([shapely.make_valid(to_px(shapely.segmentize(Polygon(r), 1.0))) for r in rings])
        sea[szid] = MultiPolygon(polys(shapely.intersection(left, area, grid_size=GRID)))
        left = MultiPolygon(polys(shapely.difference(left, area, grid_size=GRID)))

    # Water outside every outline, and scraps cut off behind a cape, join the zone they touch most.
    loose = polys(left)
    for z in list(sea):
        ps = sorted(polys(sea[z]), key=lambda q: -q.area)
        keep = [q for i, q in enumerate(ps) if i == 0 or q.area > 60]
        loose += [q for q in ps if q not in keep]
        sea[z] = MultiPolygon(keep)
    for _ in range(4):
        rest = []
        for q in loose:
            ring = q.buffer(0.06)
            touch = {z: sea[z].intersection(ring).area for z in sea if sea[z].intersects(ring)}
            best = max(touch, key=touch.get, default=None) or ('sz_5' if q.bounds[1] < 5 else None)
            if best: sea[best] = merge([sea[best], q])
            else: rest.append(q)
        loose = rest
    if loose: print('Unplaced water:', [(round(q.centroid.x), round(q.centroid.y), round(q.area, 1)) for q in loose if q.area > 0.5])
    return sea, lakes


def simplify_coverage(zones):
    """Simplify every border exactly once, then rebuild the zones from the borders."""
    ids = list(zones)
    snapped = zones
    lines = linemerge(merge(g.boundary for g in snapped.values()))
    arcs = [a.simplify(SIMPLIFY) for a in (lines.geoms if hasattr(lines, 'geoms') else [lines])]
    faces = list(polygonize(merge(arcs)))
    step(f'{len(arcs)} borders simplified')
    parts = [(z, q) for z in ids for q in polys(snapped[z])]
    tree = STRtree([q for _, q in parts])
    out = defaultdict(list)
    inside = [f.representative_point() for f in faces]
    owner = dict(zip(*tree.query(inside, predicate='within').tolist()))
    for i, f in enumerate(faces):
        if i in owner: out[parts[owner[i]][0]].append(f)
    # A sliver whose test point fell between zones goes to whichever zone it borders.
    for i, f in enumerate(faces):
        if i not in owner and f.area > 0:
            out[max(out, key=lambda z: sum(f.intersection(q).length for q in out[z] if q.intersects(f)))].append(f)
    return {z: unary_union(fs) for z, fs in out.items()}


def border_arcs(zones):
    """Every border segment with the zones on either side, merged into arcs per pair."""
    seg = defaultdict(list)
    for z, g in zones.items():
        for p in polys(g):
            for r in [p.exterior, *p.interiors]:
                c = [(round(x, 4), round(y, 4)) for x, y in r.coords]
                for a, b in zip(c, c[1:]):
                    if a != b: seg[(a, b) if a < b else (b, a)].append(z)
    pairs = defaultdict(list)
    for (a, b), zs in seg.items():
        zs = sorted(set(zs))
        pairs[tuple(zs)].append(LineString([a, b]))
    return {k: linemerge(v) if len(v) > 1 else v[0] for k, v in pairs.items()}


def num(v):
    s = f'{v:.2f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s.replace('0.', '.', 1) if s.startswith(('0.', '-0.')) else s

def line_d(coords, close=False):
    pts = [(round(x, 2), round(y, 2)) for x, y in coords]
    if close: pts = pts[:-1]
    d, (px, py) = f'M{num(pts[0][0])} {num(pts[0][1])}l', pts[0]
    out = []
    for x, y in pts[1:]:
        if (x, y) == (px, py): continue
        out.append(f'{num(x - px)} {num(y - py)}')
        px, py = x, y
    return (d + ' '.join(out) + ('z' if close else '')).replace(' -', '-') if out else ''

def geom_d(g):
    return ''.join(line_d(r.coords, True) for p in polys(g) for r in [p.exterior, *p.interiors])

def lines_d(g):
    return ''.join(line_d(l.coords) for l in (g.geoms if hasattr(g, 'geoms') else [g]))


def territory_meta():
    meta = {}
    for line in TERRITORIES_TS.read_text().splitlines():
        m = re.search(r'id: "(t\d+)".*?nameEN: "([^"]*)".*?owner: "(\w+)".*?isVC: (\w+), vcName: "([^"]*)", hasFactory: (\w+)', line)
        if m: meta[m[1]] = dict(name=m[2], owner=m[3], vc=m[5] if m[4] == 'true' else '', factory=m[6] == 'true')
    return meta


def main():
    groups = load_provinces(sys.argv[1])
    step('provinces loaded')
    land = build_land(groups)
    sea, lakes = build_sea(land)
    step('sea zones cut')
    zones = simplify_coverage({**land, **sea, **{f'lake{i}': q for i, q in enumerate(lakes)}})
    step('coverage rebuilt')
    meta = territory_meta()
    is_land = lambda z: z.startswith('t')
    is_sea = lambda z: z.startswith('sz')
    order = lambda z: (is_sea(z), int(re.sub(r'\D', '', z)))
    ids = sorted((z for z in zones if is_land(z) or is_sea(z)), key=order)
    missing = set(meta) ^ {z for z in ids if is_land(z)}
    if missing: raise SystemExit(f'Map and territories.ts disagree on: {sorted(missing)}')

    arcs = border_arcs(zones)
    adj = {z: set() for z in ids}
    def link(a, b): adj[a].add(b); adj[b].add(a)
    for pair, g in arcs.items():
        if len(pair) == 2 and all(z in adj for z in pair):
            if g.length < 4: print(f'Short border {pair[0]}-{pair[1]}: {g.length:.1f} px')
            if g.length > 0.95 and set(pair) not in NO_PASSAGE: link(*pair)
    link('sz_16', 'sz_5')
    for a, b, *_ in CHOKEPOINTS: link(a, b)
    for a, b in STRAIT_LINKS: link(a, b)

    anchors = {}
    for z in ids:
        if is_land(z):
            _, lon, lat, _ = LABELS[z]
        elif z == CASPIAN[0]: lon, lat = CASPIAN[1]
        else: lon, lat = next(s[2] for s in SEA if s[0] == z)
        if lon is None:
            b = zones[z].bounds
            anchors[z] = ((b[0] + b[2]) / 2, b[3] + 7)
        else:
            anchors[z] = P(lon, lat)
            if not zones[z].contains(Point(anchors[z])): print('Anchor outside its zone:', z)

    sea_names = {s[0]: s[3] for s in SEA} | {CASPIAN[0]: CASPIAN[2]}
    shades = {}
    palette = ['#1c4f6c', '#1f5673', '#194863', '#225c7a']
    for z in sorted((i for i in ids if is_sea(i)), key=order):
        used = {shades.get(n) for n in adj[z]}
        shades[z] = next((c for c in palette if c not in used), palette[0])

    svg = [f'<svg viewBox="0 0 {W} {H}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" xmlns="http://www.w3.org/2000/svg" id="ww2-map">',
           '''<defs><style>
.sz{cursor:pointer}
.territory{cursor:pointer;stroke-width:.35;stroke-linejoin:round}
.sz:hover,.territory:hover{filter:brightness(1.22)}
.shelf{fill:none;stroke:#8fd0e6;stroke-linejoin:round;pointer-events:none}
.seaborder{fill:none;stroke:#7fb4cc;stroke-opacity:.55;stroke-width:.7;stroke-dasharray:3 2.4;pointer-events:none}
.border{fill:none;stroke:#14110c;stroke-opacity:.7;stroke-width:calc(.55px*var(--lscale,1));stroke-linejoin:round;stroke-linecap:round;pointer-events:none}
.border.national{stroke-opacity:.95;stroke-width:calc(1.1px*var(--lscale,1))}
.coast{fill:none;stroke:#0b1a24;stroke-width:calc(.55px*var(--lscale,1));stroke-linejoin:round;pointer-events:none}
.lake{fill:#1f5674;pointer-events:none}
.isle{fill:#9fd6ea;fill-opacity:.1;stroke:#9fd6ea;stroke-opacity:.55;stroke-width:.5;stroke-dasharray:1.6 1.4;cursor:pointer}
#map-selection{fill:#ffe066;fill-opacity:.16;stroke:#ffe066;stroke-width:calc(1.6px*var(--lscale,1));stroke-linejoin:round;pointer-events:none}
text{font-family:Arial,Helvetica,sans-serif;pointer-events:none;text-anchor:middle}
.tlabel{fill:#fff;font-size:6.5px;font-weight:bold;letter-spacing:.02em;paint-order:stroke;stroke:#14110c;stroke-opacity:.75;stroke-width:.24em;stroke-linejoin:round}
.slabel{fill:#a9d8ea;font-size:5.5px;font-style:italic;letter-spacing:.08em}
.clabel{fill:#ffe066;font-size:5px;paint-order:stroke;stroke:#0b1a24;stroke-width:.24em}
.vc{fill:#ffe066;font-size:9px;paint-order:stroke;stroke:#14110c;stroke-width:.16em;dominant-baseline:central}
.fi{fill:#ffe9b0;font-size:.95em}
[data-detail="far"] .lod3{display:none}
.choke{fill:#ffe066;stroke:#0b1a24;stroke-width:.5;pointer-events:none}
</style></defs>''',
           f'<rect width="{W}" height="{H}" fill="#1b4c69"/>']
    f1 = lambda v: f'{v:.1f}'
    for z in filter(is_sea, ids):
        x, y = anchors[z]
        svg.append(f'<path id="{z}" class="sz" fill="{shades[z]}" data-id="{z}" data-cx="{f1(x)}" data-cy="{f1(y)}" d="{geom_d(zones[z])}"/>')
    coast = ''.join(lines_d(g) for k, g in arcs.items() if sum(map(is_land, k)) == 1)
    svg.append(f'<defs><path id="coastline" d="{coast}"/></defs>')
    for w, o in ((9, .05), (5.5, .07), (2.6, .12)):
        svg.append(f'<use href="#coastline" class="shelf" stroke-width="{w}" stroke-opacity="{o}"/>')
    seaborder = ''.join(lines_d(g) for k, g in arcs.items() if len(k) == 2 and all(map(is_sea, k)))
    svg.append(f'<path class="seaborder" d="{seaborder}"/>')
    for z in ('t5', 't67', 't70'):
        b = zones[z].bounds
        svg.append(f'<ellipse class="isle" data-id="{z}" cx="{f1((b[0]+b[2])/2)}" cy="{f1((b[1]+b[3])/2)}" rx="{f1((b[2]-b[0])/2+5)}" ry="{f1((b[3]-b[1])/2+5)}"/>')
    for z in filter(is_land, ids):
        x, y = anchors[z]
        fill = OWNER_FILL[meta[z]['owner']]
        svg.append(f'<path id="{z}" class="territory" fill="{fill}" stroke="{fill}" data-id="{z}" data-cx="{f1(x)}" data-cy="{f1(y)}" d="{geom_d(zones[z])}"><title>{meta[z]["name"]}</title></path>')
    lake_d = ''.join(geom_d(g) for z, g in zones.items() if z.startswith('lake'))
    svg.append(f'<path class="lake" d="{lake_d}"/>')
    for (a, b), g in sorted((k, g) for k, g in arcs.items() if len(k) == 2 and all(map(is_land, k))):
        nat = ' national' if meta[a]['owner'] != meta[b]['owner'] else ''
        svg.append(f'<path class="border{nat}" data-a="{a}" data-b="{b}" d="{lines_d(g)}"/>')
    svg.append('<use href="#coastline" class="coast"/>')
    svg.append('<path id="map-selection" d=""/>')
    for z in filter(is_sea, ids):
        x, y = anchors[z]
        svg.append(f'<text class="slabel" x="{f1(x)}" y="{f1(y-1.5)}">{sea_names[z]}</text>')
    for a, b, name, lon, lat in CHOKEPOINTS:
        x, y = P(lon, lat)
        svg.append(f'<circle class="choke" cx="{f1(x)}" cy="{f1(y)}" r="1.7"/><text class="clabel lod3" x="{f1(x)}" y="{f1(y-3)}">{name}</text>')
    for z, name in ((z, m['vc']) for z, m in meta.items() if m['vc']):
        x, y = P(*VC_AT[z])
        svg.append(f'<text class="vc" x="{f1(x)}" y="{f1(y)}">★</text>')
    for z in filter(is_land, ids):
        x, y = anchors[z]
        name, _, _, lod = LABELS[z]
        gear = ' <tspan class="fi">⚙</tspan>' if meta[z]['factory'] else ''
        svg.append(f'<text class="tlabel lod{lod}" x="{f1(x)}" y="{f1(y-1.5)}">{name}{gear}</text>')
    svg.append('</svg>\n')
    OUT_SVG.write_text('\n'.join(svg))

    kind = {z: 'land' if is_land(z) else 'sea' for z in ids}
    rows = lambda d, f: '{\n' + ''.join(f'  {z}: {f(d[z])},\n' for z in ids) + '}'
    OUT_ADJ.write_text(
        '// AUTO-GENERATED by scripts/generate-map.py from the map geometry — do not edit manually\n'
        'export const ADJACENCY: Record<string, string[]> = ' + rows(adj, lambda s: json.dumps(sorted(s, key=order))) + '\n\n'
        "export const ZONE_KIND: Record<string, 'land' | 'sea'> = " + rows(kind, lambda s: f"'{s}'") + '\n')
    print(f'{len(ids)} zones, {sum(map(len, adj.values())) // 2} links, {OUT_SVG.stat().st_size // 1024} KB')

    holes = box(0, 0, W, H).difference(unary_union(list(zones.values())).buffer(0.01)).area
    overlap = sum(g.area for g in zones.values()) - unary_union(list(zones.values())).area
    print(f'Uncovered {holes:.2f} px², overlapping {overlap:.4f} px²')


if __name__ == '__main__':
    main()
