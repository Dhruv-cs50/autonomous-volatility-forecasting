# Can the raw vendor payloads sit in a public repository?

**Status: research for Dhruv's decision, 2026-12-15. This is not legal advice.**

`data/vendor_payloads/` holds raw files exactly as each vendor served them, about 1.7 MB in total.
This repository is public, so committing those files redistributes them. Below is what each
source's terms say about that.

| Source | What is committed | What the terms say | Reading |
|---|---|---|---|
| Nasdaq (`api.nasdaq.com`): SPY, QQQ and IWM daily bars and dividends | raw JSON | nasdaq.com's terms grant a revocable licence to use the site's services for **personal, non-commercial purposes**. Nasdaq's data agreements put redistribution under licence. | **No redistribution right.** This is the most exposed source. |
| Cboe (`cdn.cboe.com`): VIX, VIX1D, VIX9D and VVIX history CSVs | raw CSV | The CSVs are free to download. No redistribution licence was found for them, and Cboe's licensed index feeds prohibit external redistribution. | **No right found.** Treat it as not granted. |
| FRED: `DGS10`, `T10Y2Y` | raw CSV | U.S. Treasury yields. FRED marks such series public domain unless the series notes carry a copyright line. | Probably fine. Not checked on the live series pages. |
| FRED: `BAA10Y` | raw CSV | The series notes carry a **Moody's copyright**: the information may not be copied, redistributed or stored for later use without Moody's written consent. | **Prohibited.** |

**What "removing" them means.**
- Dropping the files from `main` stops future redistribution. **It does not remove them from git
  history**, which anyone can still clone.
- Removing them from history means a history rewrite and a force-push. That rewrites every
  commit's sha, including the ones this project's records cite, such as `fed9bca` and the
  registering commit.

**Options, smallest first:**

1. **Make the repository private.**
   - Nothing in git changes, and every recorded sha stays valid.
   - The cost: the public "show your work" value is gone.
2. **Stop committing raw payloads from now on, and keep a manifest instead.**
   - The manifest records each file's source URL, fetch time and SHA-256, so a reader can
     re-fetch and verify.
   - History still holds the old files, so this only limits further exposure.
   - It also weakens the reveal's "reads a committed archive" property: the archive would no longer
     be in the public tree.
3. **Option 2, plus a history rewrite to purge the files.**
   - Destructive, and it breaks every recorded sha.
   - Only worth it if a provider asks.
4. **Leave it as is.** Low practical risk for a personal research repository of this size, but the
   Moody's and Nasdaq terms are explicit.

**My pick:** option 1 if the repository's public visibility is not essential. Otherwise option 2
for Nasdaq and `BAA10Y` at least, so the remaining exposure is the history alone.

## Sources

- Nasdaq legal page (website terms): <https://www.nasdaq.com/legal>
- Nasdaq Global Data Agreement: <https://www.nasdaq.com/docs/2020/02/20/Nasdaq_GlobalDataAgreement.pdf>
- Cboe VIX historical data page: <https://www.cboe.com/tradable-products/vix/vix-historical-data/>
- Cboe market data policies: <https://cdn.cboe.com/resources/membership/Market_Data_Policies_Redlined.pdf>
- FRED legal notices and terms: <https://fred.stlouisfed.org/legal/terms/>
- FRED `BAA10Y` series (Moody's notice in its notes): <https://fred.stlouisfed.org/series/BAA10Y>

**Not checked:**
- The live text of each page. These readings came from search excerpts, and the network fetch to
  FRED failed from this machine.
- Whether FRED marks `DGS10` and `T10Y2Y` public domain on their own pages.
