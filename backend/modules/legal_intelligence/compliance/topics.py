"""Clause-topic map: which law sections usually govern a kind of contract clause.

Why this exists: a contract clause and the statute that governs it rarely share words ("shall not work for any competitor"
vs. "restrained from exercising a lawful profession, trade or business"), so vector and keyword search often miss the
right section entirely (scripts/eval_clause_retrieval.py: for ~40% of clauses the expected section is not in the top 100).
This map adds the sections a reviewer would check first for a recognised clause topic. It is a RECALL aid only:
- the sections are added next to the searched ones and ranked with them (retrieval.clause_search); nothing is removed;
- the judge still reads the section text and decides; a mapped section that does not apply yields no finding;
- detection is plain regular expressions on the clause text, so it is fast, offline and explainable.

Each entry was chosen from the Act's section headings in the corpus. Written by the assistant from general knowledge of
Pakistani contract and labour law; NOT reviewed by a lawyer. Section keys that are missing from the database are skipped
by fetch_sections(), so a wrong key cannot break a search (tests/test_topic_map.py checks every key against the DB).
"""
import re
from dataclasses import dataclass

CA = "CONTRACT_ACT_1872"
SRA = "SPECIFIC_RELIEF_ACT_1877"
SOGA = "SALE_OF_GOODS_ACT_1930"
TPA = "TRANSFER_OF_PROPERTY_ACT_1882"
REG = "REGISTRATION_ACT_1908"
STAMP = "STAMP_ACT_1899"
ARB = "ARBITRATION_ACT_1940"
PART = "PARTNERSHIP_ACT_1932"
ETO = "THE_ELECTRONIC_TRANSACTIONS_ORDINANCE_2002"
PWA = "THE_PAYMENT_OF_WAGES_ACT_1936"
MWO = "THE_MINIMUM_WAGES_ORDINANCE_1961"
SHOPS = "THE_WEST_PAKISTAN_SHOPS_AND_ESTABLISHMENTS_ORDINANCE"
SO = "THE_INDUSTRIAL_AND_COMMERCIAL_EMPLOYMENT"      # Standing Orders Ordinance 1968; the orders themselves are its Schedule
FACT = "THE_FACTORIES_ACT_1934"
RENT = "ISLAMABAD_RENT_RESTRICTION_ORDINANCE"

MAX_SECTIONS = 6        # per clause; the judge shows top_n (6) candidates in total


@dataclass(frozen=True)
class Topic:
    name: str
    match: str              # regex that must match the clause (case-insensitive)
    sections: tuple         # "ACT:Sn" keys, most relevant first
    context: str = ""       # optional second regex that must ALSO match (keeps a broad word like "notice" on topic)


def _k(act: str, *nos: str) -> tuple:
    return tuple(f"{act}:{n}" for n in nos)


_EMPLOY = r"employ|staff|worker|service|job|salary|wages?\b|probation"
_LEASE = r"\blease|lessee|lessor|tenan|landlord|premises|\brent\b|rental"
_GOODS = r"goods|product|item|merchandise|equipment|machine|vehicle|seller|buyer|purchaser|sold|\bsale\b"

TOPICS: tuple[Topic, ...] = (
    # --- validity of the agreement itself ---------------------------------------------------------------------------
    Topic("restraint of trade / non-compete",
          r"non[- ]?compet|compet(?:itor|ing|itive)\b|rival|similar (?:business|trade|work)|restrain\w*.{0,40}(?:trade|business|profession)"
          r"|not (?:to )?(?:work|join|engage|be employed|carry on|start)\b.{0,80}(?:business|company|firm|trade|anywhere|elsewhere)|non[- ]?solicit",
          _k(CA, "S27") + _k(PART, "S54", "S36") + _k(SRA, "S57")),
    Topic("restraint of legal proceedings / limitation of claims",
          r"waive\w*.{0,40}(?:right|claim).{0,30}(?:court|sue|suit|legal)|(?:shall|will|may) not (?:sue|approach|file|go to)|no (?:suit|claim|legal proceeding)"
          r"|(?:claims?|suit|action).{0,60}within \w+ (?:days?|weeks?|months?)|jurisdiction|no court|courts? (?:of|at|in) [A-Z]?\w+ (?:alone|only|shall)"
          r"|(?:neither|no) (?:party|one|side) (?:may|shall|can|will) (?:sue|approach|file|go to)|right to (?:sue|go to court)",
          _k(CA, "S28") + _k(ARB, "S34")),
    Topic("arbitration",
          r"arbitrat",
          _k(ARB, "S34", "S8", "S20", "S30") + _k(CA, "S28")),
    Topic("capacity: minors and unsound mind",
          r"\bminors?\b|under (?:the age of )?(?:18|eighteen)|age of majority|(?:is|being) (?:a )?(?:child|underage)|unsound mind|insan|mentally"
          r"|\b(?:1[0-7]|[1-9]) ?(?:years?|yrs?)(?: old| of age)|\baged? (?:1[0-7]|[1-9])\b",
          _k(CA, "S11", "S12", "S68") + _k(PART, "S30")),
    Topic("consideration",
          r"without (?:any )?(?:consideration|payment|price|charge|compensation)|free of (?:cost|charge)|gratuitous|for no (?:consideration|money|payment)"
          r"|nominal (?:sum|consideration)|natural love and affection|as a gift",
          _k(CA, "S25", "S10", "S2")),
    Topic("coercion / threat",
          r"coerc|duress|threat|under pressure|force[sd]? (?:him|her|them|the \w+) to|by force|blackmail"
          r"|(?:told|warned|informed)\b.{0,60}(?:would|will|shall) be (?:dismissed|fired|punished|harmed|arrested|reported|jailed)"
          r"|if (?:he|she|they|the \w+) (?:refused|refuses|did not sign|does not sign)|report\w* (?:him|her|them)? ?to the police",
          _k(CA, "S15", "S19", "S14")),
    Topic("undue influence",
          r"undue influence|dominat|position to (?:dominate|influence)|unconscionable|fiduciary|in (?:his|her) power",
          _k(CA, "S16", "S19A", "S14")),
    Topic("fraud / misrepresentation / mistake",
          r"fraud|misrepresent|false (?:statement|representation|information)|conceal|mistake|misled",
          _k(CA, "S17", "S18", "S19", "S20", "S22")),
    Topic("uncertainty",
          r"to be (?:mutually )?(?:agreed|decided|determined|fixed) (?:later|afterwards|in (?:the )?future|subsequently|from time to time)"
          r"|(?:amount|price|rent|salary) (?:will|shall) be (?:decided|fixed) later",
          _k(CA, "S29")),
    Topic("wagering",
          r"\bwager|\bbet\b|betting|gambl",
          _k(CA, "S30")),

    # --- performance, breach and remedies -----------------------------------------------------------------------------
    Topic("penalty / liquidated damages",
          r"liquidated damages|penalt|forfeit|pre-?estimate|(?:pay|liable).{0,40}(?:damages|compensation)|damages|compensat\w* for (?:any )?(?:loss|breach)",
          _k(CA, "S74", "S73") + _k(SRA, "S20")),
    Topic("time of performance / delay",
          r"time (?:is|shall be|being) (?:of )?the essence|essence of (?:the|this) (?:contract|agreement)|delay\w* in (?:delivery|performance|completion|payment)"
          r"|late (?:delivery|completion|payment)|deadline|(?:on|by) (?:or before )?the (?:agreed|due|fixed) date",
          _k(CA, "S55", "S46", "S47")),
    Topic("impossibility / force majeure",
          r"force majeure|act of god|beyond (?:the |its |their |his )?(?:reasonable )?control|impossib|frustrat|pandemic|epidemic|natural disaster"
          r"|earthquake|flood|war\b|riot|government (?:ban|order|restriction)",
          _k(CA, "S56", "S32", "S65")),
    Topic("specific performance / injunction",
          r"specific performance|(?:compel|force|require)\w*.{0,30}(?:to )?(?:perform|complete|transfer|execute)|injunction|restrain\w* (?:by|through) (?:the )?court",
          _k(SRA, "S12", "S21", "S22", "S54", "S57")),
    Topic("indemnity",
          r"indemnif|hold (?:\w+ )?harmless|keep (?:\w+ )?indemnified",
          _k(CA, "S124", "S125")),
    Topic("guarantee / surety",
          r"guarant(?:ee|or|y)|surety",
          _k(CA, "S126", "S128", "S133", "S135", "S139")),
    Topic("agency / commission",
          r"\bagent\b|on (?:his|her|its|their) behalf|commission (?:agent|of|at)|authori[sz]ed representative",
          _k(CA, "S182", "S188", "S211", "S219")),
    Topic("rescission / termination for breach",
          r"rescind|rescission|cancel\w* (?:the|this) (?:contract|agreement)|terminat\w*.{0,40}(?:breach|default|fail)",
          _k(CA, "S39", "S64", "S75") + _k(SRA, "S35")),

    # --- form, signature, stamp and registration --------------------------------------------------------------------
    Topic("electronic contracts and signatures",
          r"electronic|e-?mail|digital(?:ly)? sign|whats ?app|sms|online|scanned (?:copy|signature)|click",
          _k(ETO, "S3", "S4", "S7", "S13", "S15")),
    Topic("stamp duty",
          r"stamp",
          _k(STAMP, "S3", "S35", "S17", "S40") + _k(ETO, "S10")),
    Topic("registration of documents",
          r"regist(?:er|ered|ration)\b.{0,40}(?:deed|document|lease|agreement|sub-?registrar)|sub-?registrar|unregistered",
          _k(REG, "S17", "S49", "S23") + _k(TPA, "S107")),

    # --- tenancy / lease ---------------------------------------------------------------------------------------------
    Topic("lease: form and duration",
          r"(?:year|month)\w*|term|period|writing|written|oral|verbal|regist",
          _k(TPA, "S107", "S106", "S105") + _k(REG, "S17", "S49"), context=_LEASE),
    Topic("lease: notice, termination and eviction",
          r"notice|terminat|vacate|evict|quit|end the (?:lease|tenancy)|possession",
          _k(TPA, "S106", "S111", "S116") + _k(RENT, "S17", "S6"), context=_LEASE),
    Topic("lease: rent increase",
          r"(?:increase|enhance|revis|raise)\w*.{0,30}rent|rent.{0,30}(?:increase|enhance|revis)",
          _k(RENT, "S9", "S10", "S8", "S11")),
    Topic("lease: deposit, advance and premium",
          r"(?:security )?deposit|advance|premium|pagri|goodwill money|key money",
          _k(RENT, "S12", "S13") + _k(TPA, "S108"), context=_LEASE),
    Topic("lease: repairs, use and amenities",
          r"repair|maint|amenit|electricity|water|gas|sub-?let|alteration|damage",
          _k(TPA, "S108") + _k(RENT, "S14", "S15"), context=_LEASE),

    # --- sale of goods -------------------------------------------------------------------------------------------------
    Topic("sale: quality, warranty and 'as is'",
          r"as is|as-is|warrant|quality|defect|fit(?:ness)? for|merchantable|condition of the|no (?:guarantee|liability) (?:for|as to)|implied",
          _k(SOGA, "S16", "S62", "S12", "S15", "S16A"), context=_GOODS),
    Topic("sale: delivery, risk and ownership",
          r"deliver|risk|title|ownership|property (?:in|of) the goods|pass(?:es)? to the buyer|reject",
          _k(SOGA, "S33", "S26", "S19", "S37", "S41"), context=_GOODS),
    Topic("sale: payment and unpaid seller",
          r"pay|price|instal+ment|lien|withhold",
          _k(SOGA, "S32", "S45", "S47", "S55"), context=_GOODS),

    # --- employment ----------------------------------------------------------------------------------------------------
    Topic("wages: period and time of payment",
          r"(?:salary|wages?|pay|remuneration).{0,60}(?:paid|payable|month|week|date|day|delay|withh|arrears|each)"
          r"|(?:paid|payable|pay).{0,40}(?:salary|wages?)",
          _k(PWA, "S4", "S5", "S3") + _k(SHOPS, "S11"), context=_EMPLOY),
    Topic("wages: deductions and fines",
          r"(?:deduct|fine|cut|withh\w*|recover\w*|adjust)\w*.{0,60}(?:salary|wages?|pay)|(?:salary|wages?|pay).{0,60}(?:deduct|fine|cut|withh|recover)",
          _k(PWA, "S7", "S8", "S9", "S10", "S12"), context=_EMPLOY),
    Topic("minimum wage",
          r"minimum wage|below (?:the )?minimum",
          _k(MWO, "S9", "S6")),
    Topic("working hours and overtime",
          r"working hours|hours (?:of work|per (?:day|week)|a (?:day|week))|over-?time|\b(?:8|9|10|11|12|eight|nine|ten|twelve) hours|shift|weekly (?:off|holiday)|sunday",
          _k(SHOPS, "S8", "S9", "S6") + _k(FACT, "S34", "S47")),
    Topic("leave and holidays",
          r"annual leave|casual leave|sick leave|medical leave|earned leave|paid leave|leaves?\b.{0,20}(?:per|a|each|in a) (?:year|month)|holiday|vacation",
          _k(SHOPS, "S14", "S15", "S16", "S17") + _k(FACT, "S49B")),
    Topic("termination of employment, notice and probation",
          r"terminat|dismiss|resign|notice|probation|retrench|lay-?off|discharge",
          _k(SO, "SCH1") + _k(SHOPS, "S19") + _k(CA, "S73"), context=_EMPLOY),
    Topic("contracting out of employee rights",
          r"waive\w*|forgo|give up|not (?:be )?entitled|no (?:claim|right) to",
          _k(PWA, "S23") + _k(SHOPS, "S21") + _k(SO, "S9"), context=_EMPLOY),
    Topic("confidentiality",
          r"confidential|non-?disclos|trade secret|proprietary information",
          _k(SRA, "S54", "S57") + _k(CA, "S73", "S27")),

    # --- partnership ---------------------------------------------------------------------------------------------------
    Topic("partnership: admission, expulsion and retirement",
          r"(?:expel|expulsion|remov|retire|admit|introduc|new)\w*.{0,40}partner|partner.{0,40}(?:expel|remov|retire|admit)",
          _k(PART, "S33", "S32", "S31", "S11")),
    Topic("partnership: dissolution",
          r"dissol|wind(?:ing)? up",
          _k(PART, "S39", "S40", "S43", "S44", "S46", "S48"), context=r"partner|firm"),
)

_COMPILED = tuple((t, re.compile(t.match, re.I), re.compile(t.context, re.I) if t.context else None) for t in TOPICS)


def detect(text: str, contract_type: str = "") -> list[Topic]:
    """Topics whose pattern matches the clause, in map order. A topic with a context needs that context in the clause OR
    in the document type the user picked (e.g. "employment" satisfies the employment context, "tenancy" the lease one),
    so "Either party may end this contract with one month's notice" counts as employment notice in an employment letter."""
    text = text or ""
    kind = contract_type or ""
    return [t for t, rx, ctx in _COMPILED if rx.search(text) and (ctx is None or ctx.search(text) or ctx.search(kind))]


def sections_for(text: str, limit: int = MAX_SECTIONS, contract_type: str = "") -> list[str]:
    """Section keys for the clause's topics: each topic's first section before any topic's second, so a clause that
    touches several topics gets the lead section of each before the limit cuts. Duplicates dropped, order kept."""
    topics = detect(text, contract_type)
    out: list[str] = []
    depth = max((len(t.sections) for t in topics), default=0)
    for level in range(depth):
        for topic in topics:
            if level < len(topic.sections) and topic.sections[level] not in out:
                out.append(topic.sections[level])
    return out[:limit]
