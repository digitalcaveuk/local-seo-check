"""HTML and JSON-LD parsing. Standard library only."""

import html
import json
import re
from html.parser import HTMLParser

# schema.org LocalBusiness and every subtype listed under it on schema.org
# (https://schema.org/LocalBusiness, "More specific Types"), including subtypes of subtypes.
LOCAL_BUSINESS_TYPES = frozenset("""
LocalBusiness AnimalShelter ArchiveOrganization AutomotiveBusiness AutoBodyShop AutoDealer
AutoPartsStore AutoRental AutoRepair AutoWash GasStation MotorcycleDealer MotorcycleRepair
ChildCare Dentist DryCleaningOrLaundry EmergencyService FireStation Hospital PoliceStation
EmploymentAgency EntertainmentBusiness AdultEntertainment AmusementPark ArtGallery Casino
ComedyClub MovieTheater NightClub FinancialService AccountingService AutomatedTeller
BankOrCreditUnion InsuranceAgency FoodEstablishment Bakery BarOrPub Brewery CafeOrCoffeeShop
Distillery FastFoodRestaurant IceCreamShop Restaurant Winery GovernmentOffice PostOffice
HealthAndBeautyBusiness BeautySalon DaySpa HairSalon HealthClub NailSalon TattooParlor
HomeAndConstructionBusiness Electrician GeneralContractor HVACBusiness HousePainter Locksmith
MovingCompany Plumber RoofingContractor InternetCafe LegalService Attorney Notary Library
LodgingBusiness BedAndBreakfast Campground Hostel Hotel Motel Resort SkiResort VacationRental
MedicalBusiness CommunityHealth Dermatology DietNutrition Emergency Geriatric Gynecologic
MedicalClinic CovidTestingFacility Midwifery Nursing Obstetric Oncologic Optician Optometric
Otolaryngologic Pediatric Pharmacy Physician IndividualPhysician PhysiciansOffice Physiotherapy
PlasticSurgery Podiatric PrimaryCare Psychiatric PublicHealth ProfessionalService RadioStation
RealEstateAgent RecyclingCenter SelfStorage ShoppingCenter SportsActivityLocation BowlingAlley
ExerciseGym GolfCourse PublicSwimmingPool SportsClub StadiumOrArena TennisComplex Store
BikeStore BookStore ClothingStore ComputerStore ConvenienceStore DepartmentStore
ElectronicsStore Florist FurnitureStore GardenStore GroceryStore HardwareStore HobbyShop
HomeGoodsStore JewelryStore LiquorStore MensClothingStore MobilePhoneStore MovieRentalStore
MusicStore OfficeEquipmentStore OutletStore PawnShop PetStore ShoeStore SportingGoodsStore
TireShop ToyStore WholesaleStore TelevisionStation TouristInformationCenter TravelAgency
""".split())

# Organisation types that are not LocalBusiness but often carry the same contact details.
ORGANIZATION_TYPES = frozenset("""
Organization Corporation OnlineBusiness OnlineStore NGO EducationalOrganization
MedicalOrganization SportsOrganization PerformingGroup NewsMediaOrganization
""".split())

_SCHEMA_PREFIX = re.compile(r"^https?://(www\.)?schema\.org/", re.I)
_MAP_HOSTS = re.compile(
    r"^https?://(?:(?:www|maps)\.google\.[a-z.]+/maps|maps\.google\.[a-z.]+|google\.[a-z.]+/maps"
    r"|maps\.app\.goo\.gl|goo\.gl/maps|g\.page|g\.co/kgs"
    r"|(?:www\.)?bing\.com/maps|maps\.apple\.com|(?:www\.)?openstreetmap\.org)",
    re.I,
)


class PageParser(HTMLParser):
    """Collects what the checks need from one HTML page in a single pass."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = None
        self._in_title = False
        self._title_parts = []
        self.meta = {}            # name or property (lower case) -> content, first one wins
        self.lang = None
        self.links = []           # (href, anchor text)
        self.tel_links = []       # raw tel: hrefs
        self.iframes = []         # iframe src values
        self.hreflang = []        # (hreflang, href)
        self.jsonld_raw = []      # contents of <script type="application/ld+json">
        self.microdata_types = []  # itemtype values
        self.text_parts = []
        self._skip = 0
        self._in_jsonld = False
        self._jsonld_parts = []
        self._anchor = None       # [href, [text parts]] while inside <a>

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if a.get("itemtype"):
            self.microdata_types.extend(a["itemtype"].split())
        if tag == "html" and a.get("lang"):
            self.lang = a["lang"].strip()
        elif tag == "title" and self.title is None:
            self._in_title = True
        elif tag == "meta":
            name = (a.get("name") or a.get("property") or "").strip().lower()
            if name and name not in self.meta:
                self.meta[name] = a.get("content", "").strip()
        elif tag == "a":
            href = a.get("href", "").strip()
            if href.lower().startswith("tel:"):
                self.tel_links.append(href)
            self._anchor = [href, []]
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "alternate" in rel and a.get("hreflang"):
                self.hreflang.append((a["hreflang"].strip(), a.get("href", "").strip()))
        elif tag == "iframe":
            src = a.get("src") or a.get("data-src") or ""
            if src:
                self.iframes.append(src.strip())
        elif tag == "script":
            self._skip += 1
            if a.get("type", "").strip().lower() == "application/ld+json":
                self._in_jsonld = True
                self._jsonld_parts = []
        elif tag in ("style", "noscript", "template"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag == "title" and self._in_title:
            self._in_title = False
            self.title = " ".join("".join(self._title_parts).split())
        elif tag == "a" and self._anchor is not None:
            self.links.append((self._anchor[0], " ".join("".join(self._anchor[1]).split())))
            self._anchor = None
        elif tag == "script":
            if self._in_jsonld:
                self.jsonld_raw.append("".join(self._jsonld_parts))
                self._in_jsonld = False
            if self._skip:
                self._skip -= 1
        elif tag in ("style", "noscript", "template") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._in_jsonld:
            self._jsonld_parts.append(data)
            return
        if self._in_title:
            self._title_parts.append(data)
            return
        if self._skip:
            return
        self.text_parts.append(data)
        if self._anchor is not None:
            self._anchor[1].append(data)

    @property
    def text(self):
        """Visible text of the page (script, style, noscript and template removed)."""
        return " ".join(" ".join(self.text_parts).replace(" ", " ").split())

    def map_links(self):
        hrefs = [h for h, _ in self.links] + self.iframes
        return [h for h in hrefs if _MAP_HOSTS.match(h)]


def parse_html(text):
    p = PageParser()
    try:
        p.feed(text)
        p.close()
    except Exception:
        pass
    if p._in_title and p.title is None:
        p.title = " ".join("".join(p._title_parts).split())
    if p._in_jsonld:
        p.jsonld_raw.append("".join(p._jsonld_parts))
    return p


# --------------------------------------------------------------------------
# JSON-LD
# --------------------------------------------------------------------------

def _clean_jsonld(raw):
    s = raw.strip()
    # Some CMSs wrap the block in HTML comments or CDATA markers.
    s = re.sub(r"^\s*(?:<!--|/\*\s*<!\[CDATA\[\s*\*/|<!\[CDATA\[)", "", s)
    s = re.sub(r"(?:-->|/\*\s*\]\]>\s*\*/|\]\]>)\s*$", "", s)
    return s.strip()


def load_jsonld(raw_blocks):
    """Parse each block. Returns (list of parsed values, list of (index, error) for bad blocks)."""
    parsed, errors = [], []
    for i, raw in enumerate(raw_blocks, 1):
        s = _clean_jsonld(raw)
        if not s:
            errors.append((i, "empty block"))
            continue
        try:
            parsed.append(json.loads(s, strict=False))
        except ValueError as e:
            errors.append((i, str(e)))
    return parsed, errors


def type_names(node):
    t = node.get("@type") if isinstance(node, dict) else None
    if t is None:
        return []
    if not isinstance(t, list):
        t = [t]
    return [_SCHEMA_PREFIX.sub("", x).strip() for x in t if isinstance(x, str)]


def walk_nodes(value):
    """Yield every dict with an @type anywhere inside a parsed JSON-LD value."""
    stack = [value]
    while stack:
        v = stack.pop()
        if isinstance(v, list):
            stack.extend(reversed(v))
        elif isinstance(v, dict):
            if "@type" in v:
                yield v
            for k, child in v.items():
                if isinstance(child, (dict, list)):
                    stack.append(child)


class Graph:
    """All JSON-LD nodes on a page, with @id references resolvable."""

    def __init__(self, parsed_blocks):
        self.nodes = []
        for block in parsed_blocks:
            self.nodes.extend(walk_nodes(block))
        self.by_id = {}
        for n in self.nodes:
            nid = n.get("@id")
            if isinstance(nid, str) and nid not in self.by_id:
                self.by_id[nid] = n

    def resolve(self, value):
        """Follow an {"@id": ...} reference to the full node, if the page defines it."""
        if isinstance(value, dict) and "@id" in value and len(value) <= 2 and "@type" not in value:
            return self.by_id.get(value["@id"], value)
        return value

    def of_types(self, names):
        return [n for n in self.nodes if any(t in names for t in type_names(n))]


def first(value):
    """First item of a list, or the value itself."""
    if isinstance(value, list):
        return value[0] if value else None
    return value


def as_text(value):
    """A schema value as a plain string ("" if it is not text-like)."""
    value = first(value)
    if isinstance(value, dict):
        value = value.get("name") or value.get("@value") or ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return ""
    return " ".join(html.unescape(value).split())
