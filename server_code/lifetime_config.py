"""What lifetime access means in THIS app (Lifetime.py is the same in every app; this file is the app's own).

    APP_NAME   shown on the offer and on the Stripe receipt
    FREE       what everyone gets (shown on the offer, so people see what they keep)
    PAID       what the one-time price unlocks (shown on the offer); keep each line short
    PRICE      the one-time price in US dollars
    CAPS       fair-use limits for lifetime buyers per month, e.g. {"scans": 20} (check with Lifetime.within_cap)
    FREE_CAPS  the same limits for free users, e.g. {"scans": 3}
Written by tools/lifetime_rollout.py from APP_MAKER/money/lifetime/plan.json; edit freely afterwards.
"""
APP_NAME = "HR Platform Planning pack"
FREE = [
    "All your records, time off, hiring, onboarding, reviews and policies",
    "Reports for today with any fields, filters and groups, as CSV",
    "The company model and flat org chart, with picture export",
    "One re-org draft, with everything it would change",
    "Payroll export and the full export of your company",
    "Access review, Québec leave rules, who's away screen, dates to watch, suggestion box",
    "10 signature requests a month; signing and signed copies are never limited",
]
PAID = [
    "Reports as the company was on any past date",
    "Re-org plans carried out on the day you choose, and as many drafts as you need",
    "What changed between two dates: joined, left, moved, pay",
    "The org chart and company model on a past date",
    "As many saved reports as you need",
    "Payroll files in your provider's own column layout, with a totals check",
    "As many signature requests as you need",
    "One payment covers every HR admin in your company",
]
PRICE = 149
CAPS = {}
FREE_CAPS = {}
