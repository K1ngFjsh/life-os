# Knowledge map and closet

[简体中文](knowledge-map.md) | English · [Back to the README](../README.en.md)

## Closet (衣柜)

The closet holds two kinds of things: clothes, and items to bring on a trip. Clothes can have a warmth, a formality, a count and a current state. **下雨天用** (I use it in the rain) is your own habit. LIFE-OS has not tested whether anything keeps water out. For travel documents, record only the name and the expiry date, never the number.

Clothes suggested from the phone app wait in **待确认** (To confirm). They enter the closet only after you check and save them.

## Knowledge map (知识图谱)

The knowledge map is a layer of links underneath the data. **It has no page.** The advice in LIFE-OS and the AIs you allow use it. You keep records as usual and the links appear by themselves.

- **Every record is a thing**: trips, cities, restaurants, visits, wines, reminders, cards, news, clothes and items to bring. The record itself stays in its module. The map only points to it.
- **Links follow the record**: the cities of a trip, the city of a restaurant, the restaurant of a visit, the wine you drank there. Also what records of one module share, such as the region of a wine, the cuisine of a restaurant or the purpose of a trip. Change the record and the links change with it. The whole text is compared, so "Cabernet, Merlot" is one value and is not split.
- **Companions**: names written in a trip or a visit become people. Separate names with commas, semicolons or slashes. The same name is the same person, so write two people with one name differently, for example "Lin (work)". A person no record mentions any more goes away.
- **What you packed**: what you tick, use or forget on a trip's closet page is linked to that trip.

**What an AI can see**: the modules you open under **AI 授权** (AI access). It sees a link only when both ends are open.

**One city is stored once.** 香港, Hong Kong and HK are the same city. The list of common cities is in [places.py](../app/places.py). Other cities are told apart by the name you typed. Duplicate cities found during an upgrade are marked as the same place, and both records are kept.

**Training** is health data and is never linked.

## Not there yet

- LIFE-OS does not look up the weather. The trip list uses the lowest temperature you type. See [Thinking ahead](ahead.en.md).
- No links suggested by an AI. The database already requires your approval before such a link counts.
- No closet in the phone app.
