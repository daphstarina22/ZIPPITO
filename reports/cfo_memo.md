# CFO Memo — Zippto Night Owl

**To:** CFO & Growth Lead | **From:** Data Analytics | **Period:** 28 Sep – 22 Nov 2026 | **Dashboard:** https://zippito-y8z7lmgha8issnyvcfzcx4.streamlit.app

## Decision

1. **End the free-delivery waiver now** and charge ₹25 on all night orders.
2. **Keep night delivery in Bengaluru**, which turns profitable at ₹25.
3. **Keep Mumbai on a 4-week trial at ₹25**, targeting **≥38 orders per store-night**. Mumbai sits on the break-even line (8-week model: 36.7; 4-week forecast: 37.3; break-even: 37.1). Pause or trim stores if missed.
4. **Do not expand Hyderabad or Gurugram.** Test fewer night stores (e.g., two instead of four) or pause there, continuing only if active stores reach **38 orders per store-night** at ₹25 after four weeks.

## Evidence

1. **Fixed store costs and two cities drive the loss.** Night delivery lost **₹6.32 lakh** (₹21.52/order; ₹24.36 with a 22% refund deduction; ₹34.44 with 100%) despite earning **₹48.71/order** before the ₹2,300 nightly store cost. In a model where all users pay ₹25 like control, losses drop 41.7% to **₹3.68 lakh** — improving night margin by **about ₹2.63 lakh**. Bengaluru turns profitable (+₹75,430; +₹7.90/order), Mumbai sits on the line (−₹6,086; −₹0.74/order), and Hyderabad (−₹2.11 lakh) plus Gurugram (−₹2.27 lakh) drive almost all remaining losses.

2. **The waiver cuts total margin per user.** Across 42,000 assigned users, free delivery lifted night orders **14.85%** from existing buyers, with no clear increase in the number of night buyers. Across day and night combined, it lowered margin by **₹7.47 per user** (95% CI: −₹13.77 to −₹1.16) — **about ₹1.57 lakh** across the 21,098 treated users. Because the model omits possible daytime effects, we use **₹1.57 lakh as the careful figure**.

3. **The waiver boost is fading.** Lift dropped from **+31.9%** (Weeks 9–10) to **+3.7%** (Weeks 15–16), not significantly different from zero (p = 0.23). Keeping it pays a permanent ₹25 subsidy for a shrinking effect.

## Risks

- The ₹2.63 lakh figure is a model, not a live test.
- Only eight weeks of night data exist; seasonality could shift demand.
- Both experiment arms had night delivery, so we never tested whether nights add daytime habit (the 85.7% repeat rate does not prove incrementality).
- At ₹25, Bengaluru is profitable under the headline (+₹7.90/order) and 22% refund (+₹4.88/order) definitions, but loses ₹5.80/order if refunds are fully deducted.
- Cutting Hyderabad or Gurugram from four to two night stores still requires retaining roughly **85%** and **89%** of orders (at ₹0 extra rider cost) to break even — and over **100%** if distance adds ₹10/order.
