# To do

What CleanLines could do next, roughly in order. Tick a box in the same commit that finishes the work.
Add new ideas at the bottom of the section they fit in.

## Before real customer data, or a public address

- [ ] Lock the exact package versions, so every build gets what was tested
- [ ] HTTPS through Caddy, with `HTTPS_ONLY=true`
- [ ] Limit login attempts
- [ ] Automatic backups to another device, and a tested restore with steps in the README
- [ ] Try it on a real phone: receipt camera, signing, and the text, call and email buttons

## Next

- [ ] Budget vs. actual: what each part of a job was meant to cost, and what it has cost so far
- [ ] Time tracking: our own hours on a job, counted in its cost
- [ ] Daily log: who was on site, the weather, what got done
- [ ] Punch list: the last small fixes before the final payment
- [ ] Estimate templates: start from an earlier estimate
- [ ] Job files: plans, permits and contracts

## Later

- [ ] Selections and allowances: the customer's choices, when they are needed, and what goes over budget
- [ ] Compare bids from several subs for the same work
- [ ] Check insurance, W-9 and lien waiver before paying a sub
- [ ] Linked schedule: when one sub slips, the work after it moves too. Include inspections
- [ ] Reminders for overdue invoices and unanswered change orders
- [ ] Address lookup while typing (Google Places; needs an API key and a billing account)
- [ ] Keep files in Cloudflare R2 instead of a folder (one new class in `storage.py`)

## Needs a public address first

- [ ] Email estimates, change orders and invoices from the app
- [ ] Customer link: see progress, approve and sign without a login
- [ ] Online payments

## Not planned

Accounting, payroll, detailed user permissions, a native phone app, and measuring from plans.
