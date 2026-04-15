# Case Study Brief

This is the source text for a case-study handout that can also be exported to PDF.

## Client

A mid-sized wealth management platform wanted to improve pipeline quality without
adding manual work for the sales team. Their marketing team had contacts in HubSpot,
campaign metrics in ad platforms, and a library of PDFs, notes, and website content
spread across different folders.

## Problem

The team could not easily answer three questions:

- Which leads matched the ideal customer profile?
- Which campaigns actually produced the best downstream meetings?
- Which content should sales use for follow-up based on the buyer's stage?

## Demo solution

The prototype combines:

- CRM exports for contacts and deals
- Email and campaign analytics exports
- A small set of public market-intelligence sources
- A case-study / content brief for retrieval
- A scoring loop that ranks leads and explains the score in one sentence

## Outcome to discuss

The useful part of the demo is not the model itself. It is the workflow around it:

- Normalize data from each source into a shared shape
- Ingest and embed the source material
- Retrieve context for each scoring task
- Log inputs, outputs, and feedback for later review
- Present the result in a dashboard that a marketing team could actually use

## Interview angle

If asked how this scales, talk about source connectors, schema normalization, chunking,
embedding, retrieval, evaluation, and activation in CRM or campaign tools.
