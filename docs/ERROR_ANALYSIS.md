# Error analysis

The 50 errors per stage below were **sampled and put into categories by code**. They were not reviewed one by one by a
person, so causes are not established.

## Stage 1: clause boundaries
1883 errors in total. In the sample of 50: {'extra': 33, 'missed': 5, 'missed (off by one line)': 6, 'extra (off by one line)': 6}.
By set: {'S-EN': 15, 'S-CUAD': 29, 'S-UR-b': 2, 'S-MIX': 4}. Most are **extra** boundaries, and most come from S-CUAD, whose labels come from rules.

## Stage 2: entities
595 errors found in the sets examined. In the sample of 50: {'spurious': 19, 'wrong type': 6, 'missed': 17, 'wrong span boundary': 8}.
By type: {'ORG': 18, 'PERSON': 9, 'ITEM': 2, 'LOCATION': 8, 'DATE': 8, 'DURATION': 3, 'MONEY': 1, 'ROLE': 1}. By script: {'en': 31, 'ur': 19}.

## Seen when reading outputs on four real files (not counted, no answer key)
- Before the fixes: all 17 PERSON results in the three English forms were roles or form labels; 15 MONEY results had no
  amount; a two-month notice and "8 hours" were missed; one of two Urdu "%50" was missed; Urdu addresses were linked to
  the father. The fixes address these.
- Still present: wrong organisations and locations, a shortened Urdu name, a land unit tagged as an item, split or merged
  clauses on forms, wrong actors in obligations.

# Sampled errors
## segmentation: 1883 errors found, 50 sampled
- by set: {'S-EN': 15, 'S-CUAD': 29, 'S-UR-b': 2, 'S-MIX': 4}
- by error: {'extra': 33, 'missed': 5, 'missed (off by one line)': 6, 'extra (off by one line)': 6}
- by noisy: {'True': 10, 'False': 40}
- by line_kind: {'none': 19, 'num': 13, 'head': 7, 'alpha': 6, 'roman': 3, 'noise': 2}

```json
{"set": "S-EN", "noisy": true, "error": "extra", "line_kind": "none", "line": "the Issuer and tha the eneficial interest in and title"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "none", "line": "The Repairer reserves its rights to require the Company to modify the above Main Elements maintenance program "}
{"set": "S-CUAD", "noisy": false, "error": "missed", "line_kind": "num", "line": "      6. archival backups of such mirrored computer storage on a weekly             basis;    2          7.  o"}
{"set": "S-EN", "noisy": true, "error": "extra", "line_kind": "head", "line": "GOERNING LAWS AGREEMENT"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "num", "line": "3.1.2 Initial Development Activities. Harpoon shall perform the activities set forth in the Initial Developmen"}
{"set": "S-CUAD", "noisy": false, "error": "missed (off by one line)", "line_kind": "num", "line": "ARTICLE 13 MISCELLANEOUS 68"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "none", "line": "[Exhibit H to Manufacturing Agreement]"}
{"set": "S-CUAD", "noisy": false, "error": "missed (off by one line)", "line_kind": "num", "line": "1.3 Sections and Headings. The division of this Agreement into Articles, Sections, subsections and Exhibits an"}
{"set": "S-EN", "noisy": true, "error": "extra", "line_kind": "alpha", "line": "(a) such provisio sha1l be fully severable, (b) this Agreement"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "head", "line": "Execution version   CONFIDENTIAL TREATMENT REQUESTED   [*****]"}
{"set": "S-EN", "noisy": false, "error": "extra (off by one line)", "line_kind": "head", "line": "ARTICLE I. The headings and captions used in this Consent are for convenience"}
{"set": "S-EN", "noisy": false, "error": "extra", "line_kind": "roman", "line": "(i) the date upon which all of the Series A Preferred Units have been exchanged for"}
{"set": "S-UR-b", "noisy": false, "error": "extra", "line_kind": "none", "line": "اگر کسی عدالت نے اس معاہدے یا اس کے اطلاق کی کسی بھی"}
{"set": "S-EN", "noisy": true, "error": "missed (off by one line)", "line_kind": "noise", "line": "GOVERNING LAWS AGREEMENT"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "none", "line": "Execution version   CONFIDENTIAL TREATMENT REQUESTED     [*****]   DESCRIPTION   [*****] [*****]   RESISTOR-HO"}
{"set": "S-EN", "noisy": true, "error": "extra", "line_kind": "none", "line": "Upon Landlord's reqest, Tenant shall provide Landlord with"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "alpha", "line": "(a) the dissolution or bankruptcy of Operator;"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "none", "line": "\"Confidential Information\" means all information in relation to this Agreement in"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "head", "line": "MISCELLANEOUS"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "none", "line": "Execution version   CONFIDENTIAL TREATMENT REQUESTED     [*****]   DESCRIPTION   [*****] [*****]   TRIM ACTUAT"}
{"set": "S-CUAD", "noisy": false, "error": "extra (off by one line)", "line_kind": "none", "line": "[***] INDICATES MATERIAL THAT HAS BEEN OMITTED AND FOR WHICH CONFIDENTIAL TREATMENT HAS BEEN REQUESTED. ALL SU"}
{"set": "S-CUAD", "noisy": false, "error": "extra (off by one line)", "line_kind": "num", "line": "                                        2           Confidential Materials omitted and filed separately with t"}
{"set": "S-EN", "noisy": true, "error": "extra", "line_kind": "head", "line": "NO CONFLICTS AGREEMENT"}
{"set": "S-EN", "noisy": false, "error": "extra", "line_kind": "none", "line": "insurance deductions (or similar taxes, deductions"}
{"set": "S-CUAD", "noisy": false, "error": "missed", "line_kind": "num", "line": "      11. access to the Hosted Site via the ftp protocol to an administrative              account designated "}
{"set": "S-EN", "noisy": false, "error": "extra", "line_kind": "none", "line": "expenses which the Executive may incur as a result of the"}
{"set": "S-CUAD", "noisy": false, "error": "missed (off by one line)", "line_kind": "num", "line": "7.7 [***]."}
{"set": "S-EN", "noisy": false, "error": "extra (off by one line)", "line_kind": "alpha", "line": "(a) The Company and its Subsidiaries are insured by insurers of recognized"}
{"set": "S-EN", "noisy": true, "error": "extra", "line_kind": "none", "line": "required by applicable law. If the exstence or terms of this"}
{"set": "S-EN", "noisy": true, "error": "extra", "line_kind": "none", "line": "The word “including” and words of smilar import when"}
{"set": "S-CUAD", "noisy": false, "error": "missed (off by one line)", "line_kind": "num", "line": "3.2    Owner Default. Operator may terminate this Agreement at any time upon the occurrence of any of the foll"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "none", "line": "[Exhibit B to Manufacturing Agreement]"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "roman", "line": "(i) at any time between the date of this Agreement and the date that is thirty (30) days prior to the expirati"}
{"set": "S-EN", "noisy": false, "error": "extra", "line_kind": "num", "line": "8.05(e) upon such determination that any term or other"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "num", "line": "3.2.3 License Option Exercise Notice. Upon the Effective Date, Harpoon hereby grants to AbbVie the exclusive r"}
{"set": "S-MIX", "noisy": false, "error": "extra (off by one line)", "line_kind": "none", "line": "This Agreement constitutes the entire agreement among the parties and supersedes"}
{"set": "S-UR-b", "noisy": true, "error": "extra", "line_kind": "none", "line": "کسے بھی ختم ہونے سے زندہ رہیں گی اور کسی بھی"}
{"set": "S-CUAD", "noisy": false, "error": "missed", "line_kind": "num", "line": "5.1.4   Party A owned copyright or license of the Intellectual Property."}
{"set": "S-MIX", "noisy": false, "error": "extra (off by one line)", "line_kind": "alpha", "line": "(a) Unless otherwise defined or provided herein,"}
{"set": "S-MIX", "noisy": false, "error": "extra", "line_kind": "none", "line": "عذالتی یل کی برطرفی گے نوٹس نوٹس نمبر: ATT-0082024 کمپنی: اصا مرکز کے انٹرپائزز"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "none", "line": "[***] INDICATES MATERIAL THAT HAS BEEN OMITTED AND FOR WHICH CONFIDENTIAL TREATMENT HAS BEEN REQUESTED. ALL SU"}
{"set": "S-EN", "noisy": true, "error": "extra", "line_kind": "alpha", "line": "(a) all of the Obligations have Paid i Full, the"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "alpha", "line": "(b) Operator fails to pay when due any amount due and payable hereunder, including, without limitation, any in"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "head", "line": "Schedule 13.7.3"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "roman", "line": "(ii) AMAG and Antares acknowledge and agree that any minor difference between the quantity of ordered and deli"}
{"set": "S-CUAD", "noisy": false, "error": "missed", "line_kind": "num", "line": "12.2 Assignment. Except as otherwise provided in this Section 12.2, neither this Agreement nor any interest he"}
{"set": "S-MIX", "noisy": false, "error": "missed (off by one line)", "line_kind": "noise", "line": "AUTHORIZATIONS AGREEMENT"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "head", "line": "Schedule 1.84"}
{"set": "S-CUAD", "noisy": false, "error": "extra", "line_kind": "none", "line": "Execution version   CONFIDENTIAL TREATMENT REQUESTED     [*****]   DESCRIPTION   [*****] [*****]   CORE AVIONI"}
{"set": "S-CUAD", "noisy": false, "error": "missed", "line_kind": "num", "line": "Section 11 — Intellectual Property"}
```

## ner: 595 errors found, 50 sampled
- by set: {'InLegalNER test': 16, 'WikiANN-ur test (machine-labelled)': 13, 'N7 held-out (unseen values)': 21}
- by error: {'spurious': 19, 'wrong type': 6, 'missed': 17, 'wrong span boundary': 8}
- by type: {'ORG': 18, 'PERSON': 9, 'ITEM': 2, 'LOCATION': 8, 'DATE': 8, 'DURATION': 3, 'MONEY': 1, 'ROLE': 1}
- by script: {'en': 31, 'ur': 19}

```json
{"set": "InLegalNER test", "script": "en", "type": "ORG", "error": "spurious", "span": "Ltd.,"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "PERSON", "error": "wrong type", "span": "لارا دتا"}
{"set": "N7 held-out (unseen values)", "script": "ur", "type": "ITEM", "error": "missed", "span": "کمپنیز آرڈیننس 1984"}
{"set": "InLegalNER test", "script": "en", "type": "ORG", "error": "missed", "span": "Constitution Bench,"}
{"set": "InLegalNER test", "script": "en", "type": "ORG", "error": "wrong span boundary", "span": "Police Station Tajganj,"}
{"set": "InLegalNER test", "script": "en", "type": "LOCATION", "error": "wrong span boundary", "span": "Krushnanagar"}
{"set": "InLegalNER test", "script": "en", "type": "PERSON", "error": "spurious", "span": "Association"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "DATE", "error": "spurious", "span": "18.09.2018"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "ORG", "error": "wrong type", "span": "تفسیر ابن کثیر"}
{"set": "N7 held-out (unseen values)", "script": "ur", "type": "DURATION", "error": "spurious", "span": "پانچ تاریخ"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "ORG", "error": "wrong span boundary", "span": "دی ریور ( فلک بوس عمارت )"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "ORG", "error": "wrong type", "span": "اسلامی مرکز واشنگٹن"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "LOCATION", "error": "wrong span boundary", "span": "چولوتیکا ,"}
{"set": "InLegalNER test", "script": "en", "type": "DATE", "error": "spurious", "span": "21.12.1999"}
{"set": "InLegalNER test", "script": "en", "type": "ORG", "error": "missed", "span": "State of Punjab"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "ORG", "error": "spurious", "span": "Special Additional Sessions Court( Maradu Cases), Kozhikode"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "PERSON", "error": "wrong span boundary", "span": "ہارون راشد ( گلو کار )"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "DURATION", "error": "spurious", "span": "72 years,"}
{"set": "InLegalNER test", "script": "en", "type": "DATE", "error": "spurious", "span": "12.02.2021,"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "PERSON", "error": "missed", "span": "Jeyakothaiammal)"}
{"set": "InLegalNER test", "script": "en", "type": "LOCATION", "error": "missed", "span": "Herohalli"}
{"set": "N7 held-out (unseen values)", "script": "ur", "type": "PERSON", "error": "wrong span boundary", "span": "سٹیو سمتھ ( کرکٹ کھلاڑی، پیدائش 1989ء )"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "PERSON", "error": "wrong type", "span": "Skol Breweries."}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "ORG", "error": "missed", "span": "ریاضی کے ہزار سالہ انعامی مسائل"}
{"set": "InLegalNER test", "script": "en", "type": "DATE", "error": "spurious", "span": "02/07/2021"}
{"set": "N7 held-out (unseen values)", "script": "ur", "type": "ITEM", "error": "spurious", "span": "10         O کنال"}
{"set": "InLegalNER test", "script": "en", "type": "LOCATION", "error": "spurious", "span": "Madurai,"}
{"set": "InLegalNER test", "script": "en", "type": "DATE", "error": "spurious", "span": "21St Magha, 1942"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "ORG", "error": "missed", "span": "State Wakf Board"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "LOCATION", "error": "wrong type", "span": "105 مائل ہاؤس"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "LOCATION", "error": "wrong span boundary", "span": "Gokarna"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "ORG", "error": "missed", "span": "بون ( مذہب )"}
{"set": "N7 held-out (unseen values)", "script": "ur", "type": "ORG", "error": "spurious", "span": "ڈکیتی دستخط"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "ORG", "error": "missed", "span": "Ministry of Defence, Government of India,"}
{"set": "InLegalNER test", "script": "en", "type": "DATE", "error": "spurious", "span": "Dated:07-02-2018"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "PERSON", "error": "wrong type", "span": "نواب بہادر یار جنگ"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "ORG", "error": "missed", "span": "partnerships,"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "PERSON", "error": "missed", "span": "Declarant"}
{"set": "InLegalNER test", "script": "en", "type": "ORG", "error": "missed", "span": "Hindon Forge Pvt."}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "DURATION", "error": "spurious", "span": "35 Years,"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "LOCATION", "error": "missed", "span": "لا کونکوردیا کینٹون"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "PERSON", "error": "wrong span boundary", "span": "Grantee"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "DATE", "error": "spurious", "span": "8-11-254"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "ORG", "error": "missed", "span": "Primary Health Centre, Narayanakhed, Sanga Reddy District,"}
{"set": "N7 held-out (unseen values)", "script": "en", "type": "MONEY", "error": "spurious", "span": "Rs. 1,90,000/-"}
{"set": "InLegalNER test", "script": "en", "type": "ORG", "error": "missed", "span": "Mahendra Company"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "LOCATION", "error": "missed", "span": "اینکیسٹر ہائیٹس آبشار"}
{"set": "WikiANN-ur test (machine-labelled)", "script": "ur", "type": "ORG", "error": "missed", "span": "صحرائے وادی سندھ"}
{"set": "InLegalNER test", "script": "en", "type": "DATE", "error": "spurious", "span": "20.09.2019"}
{"set": "N7 held-out (unseen values)", "script": "ur", "type": "ROLE", "error": "spurious", "span": "کمپنی"}
```
