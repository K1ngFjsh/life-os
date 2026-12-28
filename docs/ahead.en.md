# Thinking ahead (想在前面)

[简体中文](ahead.md) | English · [Back to the README](../README.en.md)

Thinking ahead is not a page. LIFE-OS finds patterns in your own records, puts the advice in the module it is about, and offers it to the AI you allow. It only suggests. It never buys, changes or sends anything, and it does not connect to outside services.

## Where advice appears

| Advice | Where | What it reads | When it speaks |
| --- | --- | --- | --- |
| Plan the closet for a trip | Pops up when you add a trip; the closet (衣柜); the next trip on the home page | The trip, the closet, and what you brought and used on earlier trips | When you add it, then within 90 days before you leave, until you decide what to bring |
| A wine is running out | The cellar (酒窖) | The dates and number of bottles you drank. When one wine has too few records, wines of the same grape, region, producer or type are read together | At today's pace it is gone within 30 days |
| A chore you tend to do late | Reminders (提醒) | The planned day and the day you ticked it off | It is usually 2 or more days late. Daily reminders are left out |

One day late does not count, because you may only have ticked it off the next morning.

## What a pattern needs before it speaks

The closet question does not wait: any trip brings it up. The parts of the list learned from earlier trips, and the other two kinds of advice, must first pass these checks.

1. At least four records of the same thing.
2. LIFE-OS hides the later records and guesses them from the earlier ones. It must be right at least two times out of three, and no worse than a simple guess. The simple guess is "the same as last time", or "done on time" for a chore.
3. If the guesses are not good enough, it says nothing. With few records you see no advice.

Every suggestion opens to show the records it used, how many guesses were checked and how many were right. These thresholds are first choices. They have not been checked against long, real records. In a simulation with randomly generated records, it still spoke about 15% to 18% of the time when the drinking dates had no pattern at all, so treat it as a hint, not a conclusion.

## The closet of one trip

Add a trip called "Japan ski", and LIFE-OS asks whether to plan the closet. It lists:

- **What the activity needs.** When the trip's name or notes mention skiing, water or hiking, it looks in the closet for a common list, such as a ski jacket and goggles. It searches by name and tells you what it did not find. This list is written common sense, not learned from you.
- **Clothes**, by the number of days, the purpose and the lowest temperature you type. What was useful before comes first, then what you wear most and what you wear together. A ski trip without a temperature gets a coat for deep cold. The match between warmth and temperature is a first estimate.
- **Things you bring every trip**, and things you once forgot. Those are facts, not guesses.
- **What to watch**: what you are short of, what is in the laundry or lent out, documents that expire before the trip ends, and reminders and card payments due in those days.

Before you leave, press **就带这些** (pack these). When you are back, say on the same page what you used, did not use or forgot. With enough earlier trips for the same activity, the next list learns from those first, then from the same place, then from the same purpose.

You can record what you wore each day in the closet.

## Let an AI organize it

In **AI 授权** (AI access), share **旅行** (travel) and **衣柜** (closet). The AI can then read this advice and the whole closet, including how many days you wore each garment. Tick **可以帮我整理出门要带的** (may prepare a packing list) as well, and it can choose a list for a trip, with reasons. The list appears in **待确认** (to confirm) and on that trip's closet page. Nothing changes until you press **就带这些**. See [AI access](ai-access.en.md).

The AI does not contact you by itself. Ask it, or set your AI assistant to check on a schedule.

## You decide

- **以后再说** or **先不用** (later) hides advice for 7 days. **这次不用** or **不对** (not this one) stops it, and you can undo this at the bottom of the same page.
- Each of the three kinds can be turned off at the bottom of its module's page.
- Advice is worked out each time and never stored. Only your answers are, and a list from an AI that waits for you.
- **Training** is health data and **signals** say nothing about your habits. Neither is used.

## Not there yet

- It does not look up the weather.
- It does not notice that one chore usually follows another.
- It does not recommend restaurants.
- The phone app does not show this advice. The addresses for it exist: `/api/app/v1/advice` and `/api/app/v1/trips/ID/closet`.
