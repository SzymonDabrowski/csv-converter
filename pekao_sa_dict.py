import priority
from enum import Enum
from category import Category


class StrEnum(str, Enum):
    @classmethod
    def values(cls):
        return [member.value for member in cls]


class CategoryIgnored(StrEnum):
    PREMIA_NAGRODA = "premia, nagroda"
    SPLATA_KARTY_KREDYTOWEJ = "spłata karty kredytowej"
    WYNAGRODZENIE = "wynagrodzenie"
    SPLATA_KREDYTU_POZYCZKI = "spłata kredytu / pożyczki"
    PRZELEW_WEWN = "przelew wewnętrzny"
    PRZELEW_NA_DRUGIE_KONTO = "przelew na drugie konto"
    ODSETKI_ZWROT_Z_INWESTYCJI = "odsetki, zwrot z inwestycji"
    SPRZEDAZ = "sprzedaż"


class CategoryFood(StrEnum):
    ARTYKULY_SPOZYWCZE = "artykuły spożywcze"


class CategoryHouseholdAppliance(StrEnum):
    WYPOSAZENIE = "wyposażenie"


class CategoryTransportation(StrEnum):
    TRANSPORT_PUBLICZNY = "transport publiczny"
    PALIWO = "paliwo"
    TAXI = "taxi"
    CLEANING = "myjnia, przeglądy i naprawy"


class CategoryHouse(StrEnum):
    CZYNSZ = "czynsz"


class CategoryHealth(StrEnum):
    LEKARSTWA = "lekarstwa"


class CategoryBeauty(StrEnum):
    KOSMETYKI = "kosmetyki"
    URODA_FRYZJER_KOSMETYCZKA = "uroda, fryzjer, kosmetyczka"


class CategorySelfProgress(StrEnum):
    KSIAZKI = "książki"


class CategoryFun(StrEnum):
    RESTAURACJE_KAWIARNIE = "restauracje i kawiarnie"
    FOTOGRAFIA = "fotografia"
    MULTIMEDIA = "multimedia"


class CategoryBills(StrEnum):
    OPLATY_BANKOWE = "opłaty bankowe"
    PODATKI = "podatki"
    INTERNET_TV_TELEFON = "internet, tv, telefon"
    UBEZPIECZENIA = "ubezpieczenia"


class CategoryOthers(StrEnum):
    HOTELE = "hotele"
    ZAKUPY_PRZEZ_INTERNET = "zakupy przez internet"
    INNE = "inne"
    BEZ_KATEGORII = "bez kategorii"
    OGROD = "ogród"


class CategoryClothes(StrEnum):
    UBRANIA = "ubrania"


class CategoryDog(StrEnum):
    ZWIERZETA_DOMOWE = "zwierzęta domowe"


class CategoryKid(StrEnum):
    CHILD_CARE = "opieka nad dzieckiem"
    KINDERGARDEN = "opłaty za przedszkol"
    CLOTHES_AND_ACCESORIES = "ubrania i akcesoria"
    TOYS = "zabawki"
    MONEY = "kieszonkowe"


signature = [
    "Data księgowania",
    "Data waluty",
    "Nadawca / Odbiorca",
    "Adres nadawcy / odbiorcy",
    "Rachunek źródłowy",
    "Rachunek docelowy",
    "Tytułem",
    "Kwota operacji",
    "Waluta",
    "Numer referencyjny",
    "Typ operacji",
    "Kategoria",
]

CATEGORY_CONFIG = {
    Category.AMBIGUOUS: (None, None),  # filled at runtime
    Category.IGNORED: (CategoryIgnored, None),
    Category.FOOD: (CategoryFood, priority.Priority.ESSENTIAL),
    Category.HOUSEHOLD_APPLIANCE: (
        CategoryHouseholdAppliance,
        priority.Priority.ESSENTIAL,
    ),
    Category.TRANSPORTATION: (CategoryTransportation, priority.Priority.HAVE_TO_HAVE),
    Category.HOUSE: (CategoryHouse, priority.Priority.HAVE_TO_HAVE),
    Category.HEALTH: (CategoryHealth, priority.Priority.ESSENTIAL),
    Category.BEAUTY: (CategoryBeauty, priority.Priority.HAVE_TO_HAVE),
    Category.SELF_PROGRESS: (CategorySelfProgress, priority.Priority.NICE_TO_HAVE),
    Category.FUN: (CategoryFun, priority.Priority.NICE_TO_HAVE),
    Category.BILLS: (CategoryBills, priority.Priority.HAVE_TO_HAVE),
    Category.OTHERS: (CategoryOthers, priority.Priority.HAVE_TO_HAVE),
    Category.CLOTHES: (CategoryClothes, priority.Priority.HAVE_TO_HAVE),
    Category.DOG: (CategoryDog, priority.Priority.ESSENTIAL),
    Category.KID: (CategoryKid, priority.Priority.ESSENTIAL),
}

category_groups = {
    category: {
        "categories": enum_cls.values() if enum_cls else [],
        "priority": cat_priority,
    }
    for category, (enum_cls, cat_priority) in CATEGORY_CONFIG.items()
}

expected_categories = sorted(
    {
        value
        for enum_cls, _ in CATEGORY_CONFIG.values()
        if enum_cls
        for value in enum_cls.values()
    }
)
