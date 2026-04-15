# Qualification Framework

This document describes the internal logic the demo should use when ranking leads.

## Ideal fit

An ideal lead is usually a decision-maker or influential operator at a wealth management,
financial services, or fintech company that is large enough to have a real budget but
small enough to move quickly. Strong titles include CEO, COO, CRO, Head of Growth,
VP Sales, Head of Partnerships, and Head of Client Experience.

## Positive signals

- Company size between 50 and 1,000 employees
- Recent activity in the CRM
- Industry aligned to financial services, wealth management, fintech, or investment management
- Public interest in automation, personalization, or analytics
- Existing campaign engagement or content downloads

## Negative signals

- Junior or non-decision-making titles
- Very small companies with low purchase power
- Unrelated industries such as general consulting or insurance brokerage
- Old or inactive records
- Sparse context with no useful company or role information

## Scoring heuristic

Start with company fit, then add title seniority, then apply recency, then subtract if the
industry is clearly off-target. The score should be explainable in one sentence so a human
reviewer can understand why the model chose it.
