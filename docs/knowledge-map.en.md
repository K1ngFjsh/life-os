# Knowledge map and closet

[简体中文](knowledge-map.md) | English · [Back to the README](../README.en.md)

## Closet (衣柜)

The closet holds two kinds of things: clothes, and items to bring on a trip. Clothes can have a warmth, a formality, a count and a current state. **下雨天用** (I use it in the rain) is your own habit. LIFE-OS has not tested whether anything keeps water out. For travel documents, record only the name and the expiry date, never the number.

Clothes suggested from the phone app wait in **待确认** (To confirm). They enter the closet only after you check and save them.

## Knowledge map (知识图谱)

Every trip, city, restaurant, visit, wine, reminder, card, news item, garment and item to bring becomes a thing on the map automatically. The record itself stays in its module. The map only points to it.

There are two kinds of links:

- **From a record**: the cities of a trip, the city of a restaurant, the restaurant of a visit, the wine you drank there. Also what records of one module share: the type, producer, region and grape of a wine, the cuisine of a restaurant, the purpose of a trip, the topic of a news item. Two wines from one region meet at that region. The whole text is compared, so "Cabernet, Merlot" is one value and is not split. These follow the record and cannot be removed on their own.
- **Added by you**: who came along, a reminder for a trip, what you packed, whether you used it, what you forgot, what something is about, same thing, related. You can remove these at any time.

Open anything to see what it is linked to, and what is one step further. For example, from a trip to its city, and on to the restaurants in that city.

**People and notes** live only on the map. When a trip or a visit names companions, the page lists the names. A person is created only when you press the button.

**One city is stored once.** 香港, Hong Kong and HK are the same city. The list of common cities is in [places.py](../app/places.py). Other cities are told apart by the name you typed. Duplicate cities found during an upgrade are marked as the same place, and both records are kept.

**Training** is health data and is never linked.

## Not there yet

- LIFE-OS does not look up the weather. The trip list uses the lowest temperature you type. See [Thinking ahead](ahead.en.md).
- No links suggested by an AI. The database already requires your approval before such a link counts.
- No graphic view and no export to Obsidian.
- No closet or map screens in the phone app.
- Links you add, people and notes have no change history.
