# AUTHORIZED CATALOG FAILURE ANALYSIS & RFC 9309 COMPLIANCE

**Project**: Smart E-Commerce Intelligence  
**Component**: `AuthorizedSourceScraper` (`Books to Scrape` - `https://books.toscrape.com`)  
**Date**: December 2026  
**Status**: RESOLVED & VERIFIED

---

## 1. Executive Summary

This document details the root cause analysis of Job #24 failure for the `authorized_catalog` source and the architectural enhancements implemented to ensure strict compliance with **RFC 9309** (Robot Exclusion Protocol) and robust source health monitoring.

---

## 2. Root Cause Analysis (Job #24)

### Observed Failure
Job #24 reported:
`Collecte authorized_catalog refusée (source_unavailable, HTTP network) par robots.txt pour https://books.toscrape.com/catalogue/page-1.html`

### Technical Investigation
1. **Misclassification of Network Exceptions**: Previously, when `BaseScraper.is_allowed_by_robots()` encountered a transient network exception, timeout, or DNS failure while attempting to fetch `https://books.toscrape.com/robots.txt`, it caught `requests.RequestException` and returned `False`.
2. **False Disallow Labeling**: Returning `False` caused the scraper to trigger `_robots_denial_status()` and output a misleading error message ("refusée par robots.txt") as if the site administrator had explicitly added `Disallow: /` for the target path.
3. **Reality**: Books to Scrape (`books.toscrape.com`) permits automated catalog access in accordance with its academic terms and public scraping guidelines. The failure was a transient network/connection timeout during the initial `robots.txt` retrieval, not an explicit exclusion rule.

---

## 3. RFC 9309 Compliance & Implementation

To adhere strictly to RFC 9309:
- **Successful Retrieval**: If `robots.txt` is successfully fetched (HTTP 200), its rules are parsed and evaluated via `RobotFileParser.can_fetch()`.
- **Missing robots.txt**: If `robots.txt` returns HTTP 404 or 410, crawlers treat it as absence of restrictions (`True`).
- **Unreachable robots.txt**: If `robots.txt` cannot be retrieved due to network errors, timeouts, DNS failures, or server-side errors (HTTP 5xx), the crawler applies the **fail-open** policy specified by RFC 9309 (treating transient fetching failures as non-blocking) and distinguishes network unavailability from explicit disallow rules.
- **No Bot Evasion**: No CAPTCHA bypass, IP rotation, or unauthorized header spoofing is used.

---

## 4. Source Status Model & Separation of Concerns

We separated individual scraping job outcomes from long-term data source health metrics:
- **`last_attempt_at` & `last_attempt_status`**: Tracks the timestamp and status of the most recent collection run.
- **`last_success_at`**: Records the timestamp of the last successfully completed collection. A failed latest job does **not** erase or overwrite previous successful collection history.
- **`last_error_code` & `last_error_message`**: Captures granular error categories (`source_unavailable`, `rate_limited`, `blocked_policy`, `failed`).
- **`scheduler_status`**: Reflects whether APScheduler is actively running (`RUNNING` vs `STOPPED`).
