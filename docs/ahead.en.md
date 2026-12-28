# Thinking ahead (想在前面)

[简体中文](ahead.md) | English · [Back to the README](../README.en.md)

This page finds patterns in your own records and tells you early about things that may help. It only suggests. It never buys, changes or sends anything, and it does not connect to outside services.

## What it can say today

| Suggestion | What it reads | When it speaks |
| --- | --- | --- |
| A wine is running out | The dates and number of bottles you drank. When one wine has too few records, wines of the same grape, region, producer or type are read together | At today's pace it is gone within 30 days |
| A chore you tend to do late | The planned day and the day you ticked it off | It is usually 2 or more days late. Daily reminders are left out |
| A trip list | Earlier trips to the same place, else trips with the same purpose, else all trips | Within 30 days before you leave |

One day late does not count, because you may only have ticked it off the next morning.

## What it takes to speak

1. At least four records of the same thing.
2. LIFE-OS hides the later records and guesses them from the earlier ones. It must be right at least two times out of three, and no worse than a simple guess. The simple guess is "the same as last time", or "done on time" for a chore.
3. If the guesses are not good enough, it says nothing. With few records the page is empty.

Every suggestion opens to show the records it used, how many guesses were checked and how many were right. These thresholds are first choices. They have not been checked against long, real records. In a simulation with randomly generated records, it still spoke about 15% to 18% of the time when the drinking dates had no pattern at all, so treat it as a hint, not a conclusion.

## The trip list

- Clothes are chosen by the number of days, the purpose and the lowest temperature you type. What was useful before comes first, then what you wear most and what you wear together. The match between warmth and temperature is a first estimate.
- Things marked **每次都带** (every trip) and things you once forgot are listed without four records. Those are facts, not guesses.
- It points out what the closet is short of, what is in the laundry or lent out, documents that expire before the trip ends, and reminders and card payments due in those days.
- Before you leave, press **就带这些** (pack these). When you are back, say on the same page what you used, did not use or forgot. The next list learns from it.

You can record what you wore each day in the closet (衣柜).

## You decide

- **有用** (useful) keeps it. **先不用** (not now) hides it for 7 days. **不对** (wrong) stops that guess, and you can undo this at any time.
- Each of the three kinds can be turned off.
- Suggestions are worked out each time and never stored. Only your answers are.
- **Training** is health data and **signals** say nothing about your habits. Neither is used.
- AI assistants cannot read these suggestions, nor what you wore each day.

## Not there yet

- It does not look up the weather.
- It does not notice that one chore usually follows another.
- It does not recommend restaurants.
- The phone app does not have this page.
