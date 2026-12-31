# Credits

## Historical word list and sign table: chinuk-pipa

Historical word list and sign table: **chinuk-pipa contributors, https://github.com/gradyhnichols/gradyhnichols-chinuk-pipa** (Grady
Nichols and contributors, "chinuk-pipa: open tools and data toward reading Chinuk Pipa (Duployan shorthand for Chinuk Wawa)", version
0.4.0, commit 2ef3568c), licensed under CC BY 4.0, https://creativecommons.org/licenses/by/4.0/.

**Where it is:** `third_party/chinuk-pipa/`. Copied unchanged: `lexicon.tsv`, `lexicon_merged.tsv`, `sources.yaml`, `brief_forms.tsv`
(one experimental row, kept for completeness and not used), `signs.yaml`, `tokens.yaml`, `brief_forms.yaml`, and their `DATA_LICENSE.md`,
`CITATION.cff` and `LICENSE` (Apache-2.0, for their code). Made by us from them: `sources.json`, `signs.json` and `brief_forms.json`
(plain JSON copies of the YAML files), `SHA256SUMS`, and the folder's `README.md`. The web edition ships only the sign table
(`signs.json`, `brief_forms.json`) with `DATA_LICENSE.md`, `CITATION.cff`, `LICENSE` and this file, as plain, unencrypted files
beside its sealed data in `open/`. The word list is not part of the web edition. Nothing from chinuk-pipa, or made from it, is ever put
inside the sealed data.

**What we changed:** we converted their YAML files to JSON, match their rows to our entries, show only grades A and B unless asked, and
keep their glosses away from learner screens and games. We map their sign table onto our own letters to get Duployan code points
(`cpw/recognition/duployan.py`); that map is data only and changes no spelling rule. No code from the chinuk-pipa repository
(Apache-2.0) is copied; where an idea of theirs is used, we wrote it again from a description and our code says so.

**Not checked by a person:** their word list, grades and sign table were made with AI help and have not been checked by a person.
Nothing from them counts in the Workbench until someone proposes it and it is approved under Changes. Glosses are quoted as printed in
1863-1924; some use words now considered offensive. This credit does not mean the authors endorse the Workbench.

Each record taken from the list keeps its own credit line, for example: "From chinuk-pipa contributors (CC BY 4.0): Gibbs 1863, p. 12,
grade A. AI-assisted, not checked by a person; waits for approval under Changes."

**The books behind it:** the original books (Le Jeune 1886, 1892, 1898 and 1924; Gibbs 1863; and the others listed in their sources) are
in the US public domain, and Le Jeune's are also in the public domain in Canada. Scans come from the Internet Archive: Canadiana.org
microfilm sponsored by University of Alberta Libraries (cihm_15465, cihm_15474), and The Newberry Library, Ayer collection (Ayer PM848
.L4 1892, Ayer PM843 .L45 1924). We do not ship their page scans or page readings (see `docs/09_OPEN_DATA.md`).

**Other people's work quoted in their data:** sign sound values follow Robertson, David D. (2011), *Kamloops Chinuk Wawa, Chinuk pipa,
and the vitality of pidgins* (PhD dissertation, University of Victoria), which remains his work and is not covered by their licence.
Unicode character names quoted in their sign files are from the Unicode Standard, © Unicode, Inc.; some of their name fields also carry
their own notes, which the Workbench shows apart from the Unicode name. Fields they measured with the Rawnd Musmus Duployan font (SIL OFL
1.1) are not shown by the Workbench.

**What the licence covers:** CC BY 4.0 covers only the files in `third_party/chinuk-pipa/` (and their copy in the web edition's `open/`
folder). It does not cover the Workbench's own code or Kevin's dictionary.

More: `third_party/chinuk-pipa/README.md`, `docs/08_REFERENCE_WORDLIST.md` and `docs/09_OPEN_DATA.md`. In the Workbench, the credit is on
the Sources screen.

## Robertson (2011)

The letters of Chinuk Pipa and their descriptions in `cpw/recognition/pipa_tokens.py` follow Robertson, David D. (2011), Table 2 and
examples (2)-(27).
