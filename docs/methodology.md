# Methodology

This document explains how the engine turns an asset description into a
cash-flow table and the core metrics, using one worked example with round
numbers. Every figure below follows from the formulas shown. A test reads
this file and compares each figure with the one the model gives, at the
precision printed, so a digit copied wrong fails it. What it cannot find
is a formula that is wrong here and in the code alike.

## The cash-flow table

An asset spends its capex at year 0. Each operating year `t` from 1 to the
project life earns every revenue stream escalated from its year-1 amount
and pays the fixed opex escalated the same way. A stream can also be earned
in [some of the years only](#a-revenue-that-starts-late-or-ends-early), or
have [a price per MWh](#a-revenue-with-a-price-per-mwh).

```
revenue(t) = year_one_amount * (1 + escalation)^(t - 1)
opex(t)    = fixed_opex      * (1 + opex_escalation)^(t - 1)
net(t)     = revenue(t) - opex(t)
```

The discount factor for year `t` is `1 / (1 + rate)^t`, with year 0 never
discounted.

## Worked example

- Capex: 1,000,000 EUR at year 0
- One revenue stream: 150,000 EUR in year 1, escalating 2% per year
- Fixed opex: 30,000 EUR in year 1, escalating 2% per year
- Project life: 10 years
- Discount rate: 8%

Because revenue and opex share the same escalation, the net flow is simply
120,000 × 1.02^(t−1). The full table, rounded to cents:

| Year | Revenue | Opex | Net flow | Factor | Discounted | Cumulative | Cum. discounted |
|-----:|--------:|-----:|---------:|-------:|-----------:|-----------:|----------------:|
| 0 | 0.00 | 0.00 | -1,000,000.00 | 1.000000 | -1,000,000.00 | -1,000,000.00 | -1,000,000.00 |
| 1 | 150,000.00 | 30,000.00 | 120,000.00 | 0.925926 | 111,111.11 | -880,000.00 | -888,888.89 |
| 2 | 153,000.00 | 30,600.00 | 122,400.00 | 0.857339 | 104,938.27 | -757,600.00 | -783,950.62 |
| 3 | 156,060.00 | 31,212.00 | 124,848.00 | 0.793832 | 99,108.37 | -632,752.00 | -684,842.25 |
| 4 | 159,181.20 | 31,836.24 | 127,344.96 | 0.735030 | 93,602.35 | -505,407.04 | -591,239.90 |
| 5 | 162,364.82 | 32,472.96 | 129,891.86 | 0.680583 | 88,402.22 | -375,515.18 | -502,837.69 |
| 6 | 165,612.12 | 33,122.42 | 132,489.70 | 0.630170 | 83,490.98 | -243,025.48 | -419,346.70 |
| 7 | 168,924.36 | 33,784.87 | 135,139.49 | 0.583490 | 78,852.59 | -107,885.99 | -340,494.11 |
| 8 | 172,302.85 | 34,460.57 | 137,842.28 | 0.540269 | 74,471.89 | 29,956.29 | -266,022.21 |
| 9 | 175,748.91 | 35,149.78 | 140,599.13 | 0.500249 | 70,334.57 | 170,555.41 | -195,687.65 |
| 10 | 179,263.89 | 35,852.78 | 143,411.11 | 0.463193 | 66,427.09 | 313,966.52 | -129,260.55 |

Spot checks. Year 4 revenue is 150,000 × 1.02³ = 150,000 × 1.061208 =
159,181.20. The year-4 factor is 1/1.08⁴ = 0.735030, so the discounted
flow is 127,344.96 × 0.735030 = 93,602.35.

### NPV

The NPV is the last cumulative discounted value:

```
NPV = -1,000,000 + 111,111.11 + ... + 66,427.09 = -129,260.55 EUR
```

The project does not clear an 8% hurdle.

### IRR

The IRR is the rate that makes the NPV zero. The stream has exactly one
sign change (negative at year 0, positive afterwards), so a unique
conventional IRR exists, and bisection finds

```
IRR = 5.1310%
```

Check: discounting the table at 5.1310% instead of 8% gives an NPV within
a few euros of zero. Since 5.13% < 8%, the IRR agrees with the negative NPV.
Streams with zero or several sign changes have no unique IRR, and the
engine reports none rather than guessing.

### Payback

Simple payback interpolates inside the year where the cumulative flow
crosses zero. The cumulative flow is -107,885.99 after year 7 and turns
positive during year 8, which brings in 137,842.28:

```
simple payback = 7 + 107,885.99 / 137,842.28 = 7.7827 years
```

Discounted payback applies the same rule to the cumulative discounted
column. That column is still -129,260.55 at year 10, so the discounted
payback never happens and the engine reports none.

### A revenue that starts late or ends early

A revenue stream can state a `first_year`, a `last_year`, or both. They are operating
years, counted as in the table, and both are included. Year 1 is the first year after
the capex. Outside those years the stream earns nothing. A stream that states neither
earns in every year of the project.

The amount is always the one of year 1, also for a stream that starts later, and it
escalates from year 1 and not from the first year of the stream:

```
revenue(t) = year_one_amount * (1 + escalation)^(t - 1)   from first_year to last_year
revenue(t) = 0                                            in any other year
```

A contract and the market price that follows it can therefore both be given in the
money of year 1. Suppose that the 150,000 EUR of the example are paid under a contract
that ends with year 6, and that the market pays 30% less from year 7 on. That is a
second stream of 105,000 EUR in year 1, at the same 2% per year. From year 5:

| Year | Contract | Market | Opex | Net flow | Discounted |
|-----:|---------:|-------:|-----:|---------:|-----------:|
| 5 | 162,364.82 | 0.00 | 32,472.96 | 129,891.86 | 88,402.22 |
| 6 | 165,612.12 | 0.00 | 33,122.42 | 132,489.70 | 83,490.98 |
| 7 | 0.00 | 118,247.05 | 33,784.87 | 84,462.18 | 49,282.87 |
| 8 | 0.00 | 120,612.00 | 34,460.57 | 86,151.43 | 46,544.93 |
| 9 | 0.00 | 123,024.24 | 35,149.78 | 87,874.45 | 43,959.10 |
| 10 | 0.00 | 125,484.72 | 35,852.78 | 89,631.94 | 41,516.93 |

Year 7 earns 105,000 × 1.02⁶ = 105,000 × 1.126162 = 118,247.05. Up to year 6
nothing changes. The discounted net flows of the last four years are 290,086.15 in
the main table, so their revenue, which is 150/120 of the net flow, is worth
362,607.69. Losing 30% of it takes 108,782.31 off the NPV:

```
NPV = -129,260.55 - 108,782.31 = -238,042.86 EUR
```

## Modified IRR (MIRR)

The IRR silently assumes every interim flow is reinvested at the IRR
itself. The MIRR replaces that assumption with two explicit rates: the
negative flows are discounted to year 0 at a finance rate (what funding
the outlays costs), and the positive flows are compounded to the final
year `N` at a reinvestment rate (what interim cash actually earns). With
each side collapsed into a single number:

```
MIRR = (FV_positive / |PV_negative|)^(1/N) - 1
```

A stream with no negative flow has no investment side, and one with no
positive flow has no return side, so in both cases no MIRR exists and
the function reports none. When both rates equal the IRR, the MIRR is
the IRR again — the tests assert this property.

### Worked example, continued

The sample project with a 6% finance rate and a 4% reinvestment rate.
The only negative flow is the capex at year 0, which needs no
discounting, so |PV_negative| = 1,000,000.00 exactly. Each positive net
flow compounds to year 10 at 4%:

| Year | Net flow | 1.04^(10-t) | Future value |
|-----:|---------:|------------:|-------------:|
| 1 | 120,000.00 | 1.423312 | 170,797.42 |
| 2 | 122,400.00 | 1.368569 | 167,512.85 |
| 3 | 124,848.00 | 1.315932 | 164,291.45 |
| 4 | 127,344.96 | 1.265319 | 161,132.00 |
| 5 | 129,891.86 | 1.216653 | 158,033.31 |
| 6 | 132,489.70 | 1.169859 | 154,994.21 |
| 7 | 135,139.49 | 1.124864 | 152,013.55 |
| 8 | 137,842.28 | 1.081600 | 149,090.21 |
| 9 | 140,599.13 | 1.040000 | 146,223.09 |
| 10 | 143,411.11 | 1.000000 | 143,411.11 |

Summing the unrounded column gives FV_positive = 1,567,499.19 (the
cents-rounded display values sum one cent higher), so

```
MIRR = (1,567,499.19 / 1,000,000.00)^(1/10) - 1
     = 1.567499^0.1 - 1 = 4.5974%
```

Spot check: year-8 net flow 137,842.28 × 1.04² = 137,842.28 × 1.0816 =
149,090.21. The MIRR lands between the 4% reinvestment rate and the
5.1310% IRR, as it must: the interim flows now earn 4% instead of the
IRR, which drags the compound return below 5.1310% without erasing the
project's own margin over 4%. The same function applies unchanged to
equity flows, where the finance rate also discounts the negative
operating years, not just year 0.

## Debt

A loan is drawn in full at year 0 and repaid as an annuity: the same
payment every year, split into interest on the opening balance and
principal. For principal `P`, rate `r`, and tenor `n` years:

```
annuity factor = r / (1 - (1 + r)^-n)
payment        = P * annuity factor
```

For a rate close to zero, `(1 + r)^-n` is so close to 1 that the subtraction
loses the digits that matter. The model therefore computes the same factor as

```
annuity factor = r / -expm1(-n * log1p(r))
```

where `log1p(x)` is `ln(1 + x)` and `expm1(x)` is `e^x - 1`, both accurate for
a small `x`. At a rate of exactly zero the factor is `1 / n`: the loan is repaid
in equal parts.

The final payment retires the remaining balance exactly, absorbing
sub-cent floating-point residue, so the closing balance ends at zero.

### Worked example, continued

The same asset borrows 600,000 EUR at 6% over 5 years.

```
1.06^5         = 1.338226
annuity factor = 0.06 / (1 - 1 / 1.338226) = 0.237396
payment        = 600,000 * 0.237396 = 142,437.84 EUR per year
```

The amortization table, rounded to cents:

| Year | Opening | Interest | Principal | Payment | Closing |
|-----:|--------:|---------:|----------:|--------:|--------:|
| 1 | 600,000.00 | 36,000.00 | 106,437.84 | 142,437.84 | 493,562.16 |
| 2 | 493,562.16 | 29,613.73 | 112,824.11 | 142,437.84 | 380,738.05 |
| 3 | 380,738.05 | 22,844.28 | 119,593.56 | 142,437.84 | 261,144.49 |
| 4 | 261,144.49 | 15,668.67 | 126,769.17 | 142,437.84 | 134,375.32 |
| 5 | 134,375.32 | 8,062.52 | 134,375.32 | 142,437.84 | 0.00 |

Spot check: year-1 interest is 600,000 × 0.06 = 36,000, so the year-1
principal is 142,437.84 − 36,000 = 106,437.84.

### DSCR

CFADS (cash flow available for debt service) is the project cash flow of
a year before any debt service: revenue minus opex, and minus the tax of
the year when there are fiscal rules. The DSCR of a year is CFADS divided
by the debt service. This example has no fiscal rules yet, so its cover
is before tax:

```
DSCR(1) = 120,000.00 / 142,437.84 = 0.8425
DSCR(5) = 129,891.86 / 142,437.84 = 0.9119
```

The minimum is year 1 at 0.8425. Every covered year sits below 1.0, so
this financing does not service itself from operating cash flow — the
model flags exactly that, which is the point of computing it.

### Equity cash flows

Equity puts in capex minus principal at year 0 and receives each year's
project cash flow minus the debt service. The lender is paid first and
equity takes what is left, so this stream is riskier than the project's
and has a discount rate of its own: the loan's cost of equity. It is an
input with no default, and an evaluation with a loan is refused without
it. [The project view and the equity view](#the-project-view-and-the-equity-view)
says what the rate has to stand for.

With a cost of equity of 11%, and every cell rounded to cents:

| Year | Project flow | Loan | Equity flow | 1/1.11^t | Discounted |
|-----:|-------------:|-----:|------------:|---------:|-----------:|
| 0 | -1,000,000.00 | 600,000.00 | -400,000.00 | 1.000000 | -400,000.00 |
| 1 | 120,000.00 | -142,437.84 | -22,437.84 | 0.900901 | -20,214.27 |
| 2 | 122,400.00 | -142,437.84 | -20,037.84 | 0.811622 | -16,263.16 |
| 3 | 124,848.00 | -142,437.84 | -17,589.84 | 0.731191 | -12,861.54 |
| 4 | 127,344.96 | -142,437.84 | -15,092.88 | 0.658731 | -9,942.15 |
| 5 | 129,891.86 | -142,437.84 | -12,545.98 | 0.593451 | -7,445.43 |
| 6 | 132,489.70 | 0.00 | 132,489.70 | 0.534641 | 70,834.40 |
| 7 | 135,139.49 | 0.00 | 135,139.49 | 0.481658 | 65,091.07 |
| 8 | 137,842.28 | 0.00 | 137,842.28 | 0.433926 | 59,813.42 |
| 9 | 140,599.13 | 0.00 | 140,599.13 | 0.390925 | 54,963.68 |
| 10 | 143,411.11 | 0.00 | 143,411.11 | 0.352184 | 50,507.17 |

```
equity NPV = -400,000.00 - 20,214.27 - ... + 50,507.17 = -165,516.81 EUR
```

Spot check by another route. At 11% the project flows alone are worth
-239,081.22. The loan brings in 600,000 at year 0 and costs five payments
worth 142,437.84 × 3.695897 = 526,435.59 today, where 3.695897 is
(1 − 1.11⁻⁵) / 0.11. So the equity NPV is -239,081.22 + 600,000 −
526,435.59 = -165,516.81.

Discounted at the project's 8% the same stream would be worth -97,973.55
EUR, 67,543.26 more, because that rate leaves out the risk of being paid
after the lender.

The stream has exactly one sign change (negative through year 5, positive
from year 6), so a unique equity IRR exists:

```
equity IRR = 4.7013%
```

The IRR does not depend on the cost of equity. It is what the case earns
for its owner, and 4.70% against a required 11% agrees with the negative
NPV. Borrowing at 6% against a project earning 5.13% drags the equity
return below the project return — leverage amplifies in both directions.

Without a loan, the financed evaluation reproduces the unlevered project
numbers exactly, with empty debt tables. Equity then owns the whole
project, so its rate is the project's and there is no cost of equity to
state.

## Levelized cost (LCOE and LCOS)

The levelized cost is the constant price per MWh that, earned on every
MWh over the project life, would exactly repay the discounted costs:

```
LCOE = (capex + PV of opex) / (PV of energy)
```

The energy comes from a profile that degrades from its year-1 amount,
mirroring how costs escalate from theirs:

```
energy(t) = year_one_energy * (1 - degradation)^(t - 1)
```

Both the cost flows and the energy are discounted at the asset's
discount rate. Discounting energy — a physical quantity — is a
convention, not physics, and it is worth being honest about why it is
used: a constant price `p` earns `p × energy(t)` each year, whose
present value is `p × PV(energy)`; setting that equal to the PV of the
costs and solving for `p` gives exactly the formula above. Dividing by
discounted MWh is what makes the levelized cost a break-even price
rather than an average cost. This is the standard formulation used by
IEA, NREL, and Lazard, and this model follows it.

For a generator the profile is produced energy and the result is the
LCOE. For a storage asset the profile is discharged energy and the same
number is called the LCOS. One function computes both — only the
profile changes its meaning. Revenues never enter the calculation.

### Worked example, continued

The sample asset generates 2,000 MWh in year 1, degrading 0.5% per
year. At the same 8% discount rate:

| Year | Opex | Energy (MWh) | Factor | Disc. opex | Disc. energy |
|-----:|-----:|-------------:|-------:|-----------:|-------------:|
| 1 | 30,000.00 | 2,000.00 | 0.925926 | 27,777.78 | 1,851.85 |
| 2 | 30,600.00 | 1,990.00 | 0.857339 | 26,234.57 | 1,706.10 |
| 3 | 31,212.00 | 1,980.05 | 0.793832 | 24,777.09 | 1,571.83 |
| 4 | 31,836.24 | 1,970.15 | 0.735030 | 23,400.59 | 1,448.12 |
| 5 | 32,472.96 | 1,960.30 | 0.680583 | 22,100.55 | 1,334.15 |
| 6 | 33,122.42 | 1,950.50 | 0.630170 | 20,872.75 | 1,229.14 |
| 7 | 33,784.87 | 1,940.75 | 0.583490 | 19,713.15 | 1,132.41 |
| 8 | 34,460.57 | 1,931.04 | 0.540269 | 18,617.97 | 1,043.28 |
| 9 | 35,149.78 | 1,921.39 | 0.500249 | 17,583.64 | 961.17 |
| 10 | 35,852.78 | 1,911.78 | 0.463193 | 16,606.77 | 885.52 |

Spot check: year-4 energy is 2,000 × 0.995³ = 2,000 × 0.985075 =
1,970.15 MWh, and discounted it is 1,970.15 × 0.735030 = 1,448.12.
Summing the unrounded columns (the cents-rounded display values can sum
a cent off):

```
PV of costs  = 1,000,000 + 217,684.86 = 1,217,684.86 EUR
PV of energy = 13,163.58 MWh
LCOE         = 1,217,684.86 / 13,163.58 = 92.50 EUR/MWh
```

Without degradation the discounted energy would be 13,420.16 MWh and
the LCOE 90.74 EUR/MWh: degradation only ever shrinks the denominator,
so it can only raise the levelized cost.

### A revenue with a price per MWh

A revenue stream can state a price per MWh in place of an amount in euros. Each year it
earns the price of that year times the energy of that year:

```
price(t)   = year_one_price * (1 + escalation)^(t - 1)
revenue(t) = price(t) * energy(t)
```

It therefore falls with the degradation, and with a lower yield. A revenue in euros does
neither. A stream with a price needs the energy profile, and can have a first and a last
year like any other.

Suppose that the sample asset sells its energy at 75 EUR/MWh in year 1, and that the
price grows 2% per year. Year 1 earns 75 × 2,000 = 150,000 EUR, as in the main table.
From then on each year earns 1.02 × 0.995 = 1.0149 times the year before it, which is
1.49% more and not 2%:

| Year | Energy (MWh) | Price | Revenue | Opex | Net flow | Discounted |
|-----:|-------------:|------:|--------:|-----:|---------:|-----------:|
| 1 | 2,000.00 | 75.00 | 150,000.00 | 30,000.00 | 120,000.00 | 111,111.11 |
| 2 | 1,990.00 | 76.50 | 152,235.00 | 30,600.00 | 121,635.00 | 104,282.41 |
| 3 | 1,980.05 | 78.03 | 154,503.30 | 31,212.00 | 123,291.30 | 97,872.61 |
| 4 | 1,970.15 | 79.59 | 156,805.40 | 31,836.24 | 124,969.16 | 91,856.06 |
| 5 | 1,960.30 | 81.18 | 159,141.80 | 32,472.96 | 126,668.84 | 86,208.68 |
| 6 | 1,950.50 | 82.81 | 161,513.01 | 33,122.42 | 128,390.59 | 80,907.85 |
| 7 | 1,940.75 | 84.46 | 163,919.56 | 33,784.87 | 130,134.69 | 75,932.34 |
| 8 | 1,931.04 | 86.15 | 166,361.96 | 34,460.57 | 131,901.39 | 71,262.22 |
| 9 | 1,921.39 | 87.87 | 168,840.75 | 35,149.78 | 133,690.97 | 66,878.77 |
| 10 | 1,911.78 | 89.63 | 171,356.48 | 35,852.78 | 135,503.70 | 62,764.43 |

```
NPV = -150,923.52 EUR
```

That is 21,662.96 EUR less than for a revenue in euros that starts at the same amount and
grows 2% per year.

At a flat price equal to the levelized cost the NPV is zero, because that is how the
levelized cost is defined. A test holds the model to it.

### The P90 yield

A yield study gives a range and not one number. The yield that the asset exceeds with even
odds is called P50, and it is the usual base case. The one that it exceeds nine times out
of ten is called P90. It is lower, and lenders usually ask for the case on it as well.

A scenario can state the energy of year 1 at P90 next to the one at P50. The model then
evaluates the whole case a second time, with the same degradation, and gives the NPVs, the
IRRs, the paybacks, the minimum DSCR and the levelized cost on both. It does not derive one
yield from the other: both come from the study.

Suppose that the sample asset sells 2,000 MWh in year 1 at P50 and 1,800 MWh at P90, which
is 10% less in every year. The NPV is the discounted revenue less the discounted costs, so
that revenue is worth -150,923.52 + 1,217,684.86 = 1,066,761.34 EUR at P50.
At P90 a tenth of it is lost:

```
NPV at P90 = -150,923.52 - 10% × 1,066,761.34 = -257,599.65 EUR
```

## Taxes, depreciation, and grants

The fiscal layer sits on top of the financed evaluation. Capex net of an
optional capital grant is depreciated straight-line, and the taxable
result of an operating year is the operating result minus depreciation
minus loan interest when a loan is present — interest is deductible,
principal repayment is not:

```
depreciable base = capex - grant
depreciation(t)  = base / depreciation_years   for t = 1 .. depreciation_years
taxable(t)       = net(t) - depreciation(t) - interest(t)
```

The grant arrives as cash at year 0 and reduces the depreciable base; it
is not taxed as income. A negative taxable result is never refunded:
it becomes a tax loss carried forward without time limit — the standard
unlimited-carryforward treatment — and offsets the next positive taxable
results before any tax is charged. The tax of a year is the rate times
the taxable base left after loss relief, and the same tax reduces both
the project and the equity cash flow of that year: one entity, one tax
bill.

A loan and a grant cannot add up to more than the capex. Year 0 has
nothing else to pay, so the rest would reach equity as if the project had
earned it; the evaluation refuses such a case, to the cent. What the two
leave is what equity pays: in the example below, 1,000,000 − 600,000 −
100,000 = 300,000 EUR.

Inflation deliberately has no knob of its own. The asset already
escalates every revenue stream and the fixed opex independently, so
nominal (inflated) cash flows are expressed there; a global inflation
rate would only duplicate those escalations.

### Worked example, continued

The same asset and the same 600,000 EUR loan, now with a 25% tax rate,
straight-line depreciation over 10 years, and a 100,000 EUR grant.

The depreciable base is 1,000,000 − 100,000 = 900,000 EUR, so
depreciation is 90,000 per year in every operating year. The tax table,
rounded to cents:

| Year | Net flow | Depreciation | Interest | Taxable | Loss used | Taxed base | Tax | Carryforward |
|-----:|---------:|-------------:|---------:|--------:|----------:|-----------:|----:|-------------:|
| 1 | 120,000.00 | 90,000.00 | 36,000.00 | -6,000.00 | 0.00 | 0.00 | 0.00 | 6,000.00 |
| 2 | 122,400.00 | 90,000.00 | 29,613.73 | 2,786.27 | 2,786.27 | 0.00 | 0.00 | 3,213.73 |
| 3 | 124,848.00 | 90,000.00 | 22,844.28 | 12,003.72 | 3,213.73 | 8,789.99 | 2,197.50 | 0.00 |
| 4 | 127,344.96 | 90,000.00 | 15,668.67 | 21,676.29 | 0.00 | 21,676.29 | 5,419.07 | 0.00 |
| 5 | 129,891.86 | 90,000.00 | 8,062.52 | 31,829.34 | 0.00 | 31,829.34 | 7,957.33 | 0.00 |
| 6 | 132,489.70 | 90,000.00 | 0.00 | 42,489.70 | 0.00 | 42,489.70 | 10,622.42 | 0.00 |
| 7 | 135,139.49 | 90,000.00 | 0.00 | 45,139.49 | 0.00 | 45,139.49 | 11,284.87 | 0.00 |
| 8 | 137,842.28 | 90,000.00 | 0.00 | 47,842.28 | 0.00 | 47,842.28 | 11,960.57 | 0.00 |
| 9 | 140,599.13 | 90,000.00 | 0.00 | 50,599.13 | 0.00 | 50,599.13 | 12,649.78 | 0.00 |
| 10 | 143,411.11 | 90,000.00 | 0.00 | 53,411.11 | 0.00 | 53,411.11 | 13,352.78 | 0.00 |

Spot check. Year 3's tax is (12,003.72 − 3,213.73) × 0.25 = 8,789.99 ×
0.25 = 2,197.50. Years 5 and 6 land on a half cent when recomputed from
the rounded columns; at full precision their taxes are 7,957.334985 and
10,622.424096, which the table rounds to cents.

Years 1 and 2 pay no tax. Year 1 runs a taxable loss of 120,000 − 90,000
− 36,000 = −6,000, which carries forward. Year 2 earns 122,400 − 90,000
− 29,613.73 = 2,786.27, absorbed entirely by that loss, leaving 3,213.73
carried forward. Taxes first become payable in year 3: 124,848 − 90,000
− 22,844.28 = 12,003.72, and the remaining 3,213.73 of losses leaves a
taxed base of 8,789.99, so the tax is 8,789.99 × 0.25 = 2,197.50. From
year 6 the loan is repaid and depreciation is the only deduction. The
taxes over the whole life add up to 75,444.33 EUR.

### After-tax NPV

Each after-tax cash flow is the pre-tax flow, plus the grant at year 0,
minus the tax of the year. The after-tax NPV is therefore the pre-tax
NPV plus the grant minus the present value of the tax column. That column
is worth 43,396.68 EUR at the project's 8% and 35,851.19 EUR at the 11%
cost of equity:

```
after-tax NPV        = -129,260.55 + 100,000 - 43,396.68 =  -72,657.23 EUR
after-tax equity NPV = -165,516.81 + 100,000 - 35,851.19 = -101,368.00 EUR
```

The equity view again, year by year:

| Year | Equity flow | Grant or tax | After-tax flow | 1/1.11^t | Discounted |
|-----:|------------:|-------------:|---------------:|---------:|-----------:|
| 0 | -400,000.00 | 100,000.00 | -300,000.00 | 1.000000 | -300,000.00 |
| 1 | -22,437.84 | 0.00 | -22,437.84 | 0.900901 | -20,214.27 |
| 2 | -20,037.84 | 0.00 | -20,037.84 | 0.811622 | -16,263.16 |
| 3 | -17,589.84 | -2,197.50 | -19,787.34 | 0.731191 | -14,468.33 |
| 4 | -15,092.88 | -5,419.07 | -20,511.95 | 0.658731 | -13,511.86 |
| 5 | -12,545.98 | -7,957.33 | -20,503.32 | 0.593451 | -12,167.72 |
| 6 | 132,489.70 | -10,622.42 | 121,867.27 | 0.534641 | 65,155.22 |
| 7 | 135,139.49 | -11,284.87 | 123,854.62 | 0.481658 | 59,655.62 |
| 8 | 137,842.28 | -11,960.57 | 125,881.71 | 0.433926 | 54,623.41 |
| 9 | 140,599.13 | -12,649.78 | 127,949.34 | 0.390925 | 50,018.57 |
| 10 | 143,411.11 | -13,352.78 | 130,058.33 | 0.352184 | 45,804.53 |

Every cell is rounded from full precision. In years 5, 6, and 9 the
after-tax flow is a cent away from the sum of the rounded cells beside
it, and the last column adds up to -101,367.99, a cent above the NPV.

Year 0 improves by the grant (the project now spends 900,000, the equity
300,000), so the after-tax IRR of 6.1952% and equity IRR of 6.3145% both
sit above their pre-tax counterparts, and the simple after-tax payback
shortens to 7.3604 years — though the project still misses its 8% hurdle
and equity its 11%. The discounted payback still never happens.

### DSCR after tax

The tax is paid out of the same cash that repays the loan, so the cover
divides what is left after it. The debt service is the 142,437.84 EUR of
the amortization table:

| Year | Net flow | Tax | CFADS | DSCR |
|-----:|---------:|----:|------:|-----:|
| 1 | 120,000.00 | 0.00 | 120,000.00 | 0.8425 |
| 2 | 122,400.00 | 0.00 | 122,400.00 | 0.8593 |
| 3 | 124,848.00 | 2,197.50 | 122,650.50 | 0.8611 |
| 4 | 127,344.96 | 5,419.07 | 121,925.89 | 0.8560 |
| 5 | 129,891.86 | 7,957.33 | 121,934.52 | 0.8561 |

Year 5's CFADS is 121,934.524 at full precision, one cent less than the
rounded columns give.

The weakest year is still the first, which pays no tax. With another loan
it can move. The interest shrinks as the loan is repaid, so the tax grows,
and a loan that looks covered before tax can fall short in its last years.
The sample scenario with 9,000,000 EUR at 5% over 7 years has a minimum of
1.03 before tax, in year 1, and of 0.91 after it, in year 7.

With a zero tax rate and no grant the fiscal evaluation reproduces every
pre-tax number exactly.

## The project view and the equity view

One evaluation answers two questions. The project view asks what the
asset is worth, whoever pays for it. The equity view asks what is left
for the owner once the lender has been paid. Each discounts its own cash
flows at its own rate, so the two NPVs are not two estimates of the same
thing.

| View | Cash flows | Taxes | Rate |
|:-----|:-----------|:------|:-----|
| Project, pre-tax | Capex at year 0, then revenue minus opex | None | The asset's discount rate |
| Project, after tax | The same, plus the grant at year 0 | The tax of each year | The asset's discount rate |
| Equity, pre-tax | The pre-tax project flows, plus the principal at year 0, minus the debt service | None | The loan's cost of equity |
| Equity, after tax | The same, plus the grant at year 0 | The same tax of each year | The loan's cost of equity |

Without a loan the equity rows are the project rows, at the asset's
discount rate. The discounted payback, the levelized cost, and the MIRR
of the report and the sensitivity table are project figures and use the
asset's discount rate as well.

**Taxes.** There is one tax bill, and both after-tax views pay it. It is
the bill of the financed entity, which deducts loan interest, so the loan
does reach the after-tax project view, through the tax alone. Without the
loan the example would pay 103,491.63 EUR of tax instead of 75,444.33,
and its after-tax project NPV would be -95,968.58 EUR instead of
-72,657.23. That saving is already in the cash flows. The asset's
discount rate should therefore be the return the project requires before
any financing. A weighted average cost of capital built on an after-tax
cost of debt would count the saving twice. With a loan the report gives
the after-tax project NPV without it as well, and the difference is what
the saving is worth.

**What the cost of equity stands for.** It is the yearly return equity
requires with the loan in place, on the same footing as the cash flows it
discounts: nominal when the escalations carry inflation, and after
corporate tax but before the investor's own taxes, because corporate tax
is the only tax the model charges. The model takes the number as given
and does not compare it with the discount rate. With a loan rate below the
discount rate, expect a cost of equity above it. In the simplest setting,
with no tax, Modigliani and Miller's second proposition gives

```
cost of equity = project rate + (project rate - loan rate) * debt / equity
               = 8% + (8% - 6%) * 600,000 / 400,000 = 11%
```

at the year-0 split, which is where the 11% of the example comes from.

**One rate for both equity NPVs.** Since the cost of equity is a return
after corporate tax, the after-tax equity NPV is the one whose cash flows
and rate match. The pre-tax equity NPV keeps the same rate and reads as
the same case with no tax and no grant, so the grant and the taxes
explain all of the difference between the two. A second, pre-tax rate
would add nothing: the pre-tax rate consistent with an after-tax one is
the rate that gives the after-tax value back, and it is generally not the
after-tax rate grossed up by the tax rate (IAS 36, BCZ85 and BC94). When
a case has no fiscal rules, enter the return required on cash flows that
carry no tax.

**One rate for every year.** As the loan is repaid, less debt stands ahead
of equity and the return it requires falls, so strictly the rate changes
from year to year (Esty 1999; Cooper and Nyborg 2018). A single rate is
the usual simplification, and the one this model makes.

References:

- F. Modigliani and M. H. Miller, "The Cost of Capital, Corporation
  Finance and the Theory of Investment", American Economic Review 48(3),
  1958, pp. 261-297.
- B. C. Esty, "Improved Techniques for Valuing Large-Scale Projects",
  Journal of Project Finance 5(1), 1999, pp. 9-25.
- I. A. Cooper and K. G. Nyborg, "Consistent valuation of project finance
  and LBOs using the flows-to-equity method", European Financial
  Management 24(1), 2018, pp. 34-52.
- IASB, IAS 36 Impairment of Assets, Basis for Conclusions, BCZ85 and
  BC94.

## One-at-a-time sensitivities

A sensitivity spec is an ordered list of variants, each changing exactly
one parameter — as a multiplier on the base value or an absolute
replacement — while everything else stays at base. The parameters are
`capex_eur`, `discount_rate`, and `opex_eur`, plus every revenue
stream's year-1 amount or price addressed by the stream's name, plus
`energy_mwh`, the energy of year 1, when a revenue has a price per MWh, plus
`loan_principal_eur` and `loan_rate` when the evaluation has a loan and
`tax_rate` when it has fiscal rules. Base and variants together are
capped at 32 runs, and unknown parameters are rejected with the exact
supported list.

Every run goes through the same evaluation entry points a direct call
would use, so a sensitivity row can never disagree with a direct
evaluation — the tests assert the base row equals one exactly. Each
flat row carries the NPV, IRR, MIRR, both paybacks, and, when levered,
the minimum DSCR, all of them after tax when there are fiscal rules; the
base row is flagged. The MIRR uses the evaluated
asset's discount rate as both the finance and the reinvestment rate —
the documented defaults — so a `discount_rate` variant moves them too.
None of these columns depends on the loan's cost of equity, so it is not
one of the parameters.

### Worked example, continued

Five variants on the sample asset: capex ±20%, the `energy sales`
stream ±20%, and the discount rate set to 6%.

| Variant | NPV | IRR | MIRR | Simple payback |
|:--------|----:|----:|-----:|---------------:|
| base | -129,260.55 | 5.1310% | 6.5154% | 7.7827 |
| capex_eur\*0.8 | 70,739.45 | 9.8601% | 8.9190% | 6.3184 |
| capex_eur\*1.2 | -329,260.55 | 1.6344% | 4.5910% | 9.2053 |
| energy sales\*0.8 | -346,945.42 | -0.2575% | 3.4948% | — |
| energy sales\*1.2 | 88,424.31 | 9.8601% | 8.9190% | 6.3184 |
| discount_rate=0.06 | -42,040.35 | 5.1310% | 5.5457% | 7.7827 |

Every NPV above is recomputable from the earlier tables. Capex enters
at year 0 undiscounted, so ±20% of it moves the NPV by exactly
±200,000: -129,260.55 + 200,000 = 70,739.45. For the revenue variants,
the discounted net flows of the main table sum to 870,739.45 (the NPV
plus the capex), and since revenue is 150/120 of the net flow, its
present value is 1.25 × 870,739.45 = 1,088,424.31. Twenty percent of
that is 217,684.86 — exactly the PV of the opex column from the
levelized-cost section, because opex is itself 20% of revenue — so

```
energy sales +20%: NPV = -129,260.55 + 217,684.86 =   88,424.31
energy sales -20%: NPV = -129,260.55 - 217,684.86 = -346,945.41
```

(the -20% case lands one cent off the full-precision -346,945.42, the
usual cents-rounding residue). Three sanity checks the table makes
visible: the discount-rate variant leaves the IRR untouched, because
the IRR never depended on the discount rate, while its MIRR drops to
5.5457% as the default rates follow the asset; `capex_eur*0.8` and
`energy sales*1.2` share the same IRR, MIRR, and paybacks because
their cash-flow streams are proportional (one is 1.25 times the
other) even though their NPVs differ; and `energy sales*0.8` never
pays back — its IRR turns negative and both paybacks vanish.

## Monte Carlo simulation

Uncertainty enters as dimensionless multipliers on four inputs: the
capex, any revenue stream's year-1 amount or price (picked by name), the
fixed opex, and the energy of year 1. Each uncertain input gets one
distribution from a closed set — `Normal(mean, stddev)` truncated below
at a floor, `Uniform(low, high)`, or `Triangular(low, mode, high)` — and
every run multiplies the deterministic value by a fresh draw, rebuilds
the asset through the same validation as a hand-written one, and
evaluates it through the existing engine, debt, and fiscal layers.
Nothing is recomputed differently.

**The energy.** One draw moves the energy of every year by the same
factor. That is the uncertainty of the yield estimate, which stays with the
asset for its whole life. The weather makes each year differ from the others
as well, and the model does not draw that. An energy that no revenue follows
is refused, both here and in the sensitivities: it would change no result,
and the reader could take that for an answer.

**The collected view.** Every run records the owner's NPV and IRR: the
equity view with a loan, the project view without one, after tax whenever
there are fiscal rules. With a loan the NPV is at the loan's cost of
equity, which stays the same in every run even though a drawn capex
changes how much equity puts in.

**The seed is mandatory.** An unseeded simulation cannot be re-run to
the same numbers, so none of its figures can be checked — and a figure
that cannot be checked has no place in this model. The same seed always
reproduces the same result, number for number; the seed and run count
are embedded in the result so any report can cite them.

**Truncation.** The normal distribution is truncated by redrawing: a
draw at or below the floor (default 0) is thrown away and drawn again.
This yields a true truncated normal — no probability mass piles up on
the floor, as clamping would cause. The floor must sit below the mean,
which keeps over half the distribution acceptable and guarantees the
redraw loop terminates quickly. A floor of 0 simply forbids negative
multipliers, which would turn a cost into a revenue.

**Percentiles.** The 5/25/50/75/95 percentiles use linear interpolation
between closest ranks: the sorted values take ranks 0 through n − 1,
the target rank for level `p` is `p / 100 × (n − 1)`, and a fractional
rank interpolates linearly between its two neighbours. For the sorted
values 10, 20, 30, 40, 50 the 5th percentile has rank 0.2, giving
10 + 0.2 × (20 − 10) = 12, and the 25th has rank 1.0, giving exactly
20 — the tests assert these digits. IRR percentiles cover only the runs
where a unique IRR exists; runs without one are counted and reported
alongside, never silently dropped into the statistics.

**Sanity bound.** With `Uniform(0.9, 1.1)` on revenue as the only
uncertainty, every simulated NPV must lie between the NPVs of the
deterministic −10% and +10% revenue variants, because NPV is monotone
in a revenue multiplier. The test suite asserts that envelope on 500
runs rather than trusting any hand-computed percentile. A degenerate
`Uniform(1, 1)` on every input reproduces the deterministic base
exactly for every run, with zero standard deviation.
