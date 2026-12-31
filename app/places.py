"""Cities that people write in more than one way. A name found here is stored in Chinese and English, once."""
from __future__ import annotations

import unicodedata

# country code: (Chinese name, English name, other spellings...)
CITIES = {
    "HK": [("香港", "Hong Kong", "hk", "hongkong")],
    "MO": [("澳门", "Macau", "澳門", "macao")],
    "TW": [("台北", "Taipei", "臺北"), ("高雄", "Kaohsiung"), ("台中", "Taichung", "臺中")],
    "CN": [("北京", "Beijing", "peking"), ("上海", "Shanghai"), ("深圳", "Shenzhen"), ("广州", "Guangzhou", "廣州", "canton"),
           ("杭州", "Hangzhou"), ("成都", "Chengdu"), ("重庆", "Chongqing", "重慶"), ("西安", "Xi'an", "xian"), ("南京", "Nanjing"),
           ("苏州", "Suzhou", "蘇州"), ("武汉", "Wuhan", "武漢"), ("厦门", "Xiamen", "廈門"), ("三亚", "Sanya", "三亞"),
           ("珠海", "Zhuhai"), ("青岛", "Qingdao", "青島"), ("昆明", "Kunming")],
    "JP": [("东京", "Tokyo", "東京"), ("大阪", "Osaka"), ("京都", "Kyoto"), ("札幌", "Sapporo"), ("福冈", "Fukuoka", "福岡"),
           ("名古屋", "Nagoya"), ("横滨", "Yokohama", "橫濱", "横浜"), ("奈良", "Nara"), ("神户", "Kobe", "神戶", "神戸")],
    "KR": [("首尔", "Seoul", "首爾"), ("釜山", "Busan", "pusan"), ("济州", "Jeju", "濟州", "济州岛")],
    "SG": [("新加坡", "Singapore")],
    "TH": [("曼谷", "Bangkok"), ("清迈", "Chiang Mai", "清邁", "chiangmai"), ("普吉", "Phuket", "普吉岛")],
    "MY": [("吉隆坡", "Kuala Lumpur", "kl"), ("槟城", "Penang", "檳城")],
    "VN": [("胡志明市", "Ho Chi Minh City", "saigon", "西贡"), ("河内", "Hanoi", "河內"), ("岘港", "Da Nang", "峴港", "danang")],
    "ID": [("雅加达", "Jakarta", "雅加達")],
    "PH": [("马尼拉", "Manila", "馬尼拉")],
    "AE": [("迪拜", "Dubai", "杜拜"), ("阿布扎比", "Abu Dhabi")],
    "GB": [("伦敦", "London", "倫敦"), ("爱丁堡", "Edinburgh", "愛丁堡"), ("曼彻斯特", "Manchester", "曼徹斯特")],
    "FR": [("巴黎", "Paris"), ("波尔多", "Bordeaux", "波爾多"), ("里昂", "Lyon", "lyons"), ("尼斯", "Nice")],
    "IT": [("罗马", "Rome", "羅馬", "roma"), ("米兰", "Milan", "米蘭", "milano"), ("佛罗伦萨", "Florence", "firenze"),
           ("威尼斯", "Venice", "venezia")],
    "ES": [("巴塞罗那", "Barcelona", "巴塞隆納"), ("马德里", "Madrid", "馬德里")],
    "DE": [("柏林", "Berlin"), ("慕尼黑", "Munich", "münchen"), ("法兰克福", "Frankfurt", "法蘭克福")],
    "CH": [("苏黎世", "Zurich", "蘇黎世", "zürich"), ("日内瓦", "Geneva", "日內瓦", "genève")],
    "AT": [("维也纳", "Vienna", "維也納", "wien")],
    "NL": [("阿姆斯特丹", "Amsterdam")],
    "US": [("纽约", "New York", "紐約", "nyc", "new york city"), ("洛杉矶", "Los Angeles", "洛杉磯", "la"),
           ("旧金山", "San Francisco", "舊金山", "三藩市", "sf"), ("西雅图", "Seattle", "西雅圖"), ("波士顿", "Boston", "波士頓"),
           ("芝加哥", "Chicago"), ("拉斯维加斯", "Las Vegas", "拉斯維加斯"), ("华盛顿", "Washington", "華盛頓", "washington dc")],
    "CA": [("温哥华", "Vancouver", "溫哥華"), ("多伦多", "Toronto", "多倫多")],
    "AU": [("悉尼", "Sydney", "雪梨"), ("墨尔本", "Melbourne", "墨爾本")],
    "NZ": [("奥克兰", "Auckland", "奧克蘭")],
}


def plain(name: str | None) -> str:
    return " ".join(unicodedata.normalize("NFKC", name or "").split()).casefold()


def known(name: str | None, country: str) -> tuple[str, ...] | None:
    """Return every way to write this city, Chinese and English first."""
    return next((names for names in CITIES.get(country, ()) if plain(name) in map(plain, names)), None)


def anywhere(name: str | None) -> tuple[str, tuple[str, ...]] | None:
    """The same when only the city was written: its country and every way to write it."""
    return next(((country, names) for country in CITIES if (names := known(name, country))), None)


def same_city(first, second) -> bool:
    """Compare two rows of `cities` in one country by all their names."""
    def spellings(row) -> set[str]:
        found = {plain(row["name_zh"]), plain(row["name_en"])}
        for name in tuple(found):
            found |= set(map(plain, known(name, row["country_iso2"]) or ()))
        return found - {""}
    return bool(spellings(first) & spellings(second))
