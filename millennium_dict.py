from enum import Enum
import priority
from category import Category

# Base enum class with helper
class StrEnum(str, Enum):
    @classmethod
    def values(cls):
        return [member.value for member in cls]


class CategoryIgnored(StrEnum):
    """
    Investments are not expenses, as well as transfers
    between owned accounts and cashbacks
    Paying back the credit card is not counted because
    these expenses are already covered in regular payments
    """

    PRZELEW_WLASNY = "przelew własny"
    PRZELEW_NATYCHMIASTOWY = "przelew natychmiastowy"
    PRZELEW_BLIK = "przelew blik"
    PRZELEW_NA_TELEFON = "przelew na telefon"
    PRZELEW_KRAJOWY = "przelew krajowy"
    PRZELEW_NA_DRUGIE_KONTO = (
        "przelew na drugie konto"  # custom name for my own operations
    )
    MONEYBACK = "moneyback"
    ODSETKI_PREMIOWE = "odsetki premiowe"
    PODATEK_OD_ODSETEK = "podatek od odsetek"
    BANK_MILLENNIUM_SA = "bank millennium sa"
    KAPITALIZACJA = "kapitalizacja ods."
    SPLATA_KARTY = "spłata karty"
    XTB = "www.xtb.com"
    BINANCE = "www.binance"
    BINANCE_COM = "binance.com"
    MILLENNIUM_GOODIE = "millennium goodie spółka"
    CREDIT_CARD_PAYOFF = "wcześn.spł.karty"
    CARD_PAYOFF = "spłata karty"


class CategoryFood(StrEnum):
    ERT_WYPIEKI = "ert wypieki"
    ZABKA = "zabka"
    BIEDRONKA_JMP = "jmp s.a. biedronka"
    BIEDRONKA = "biedronka"
    ZAGRODNICZA_CAFFE = "zagrodnicza caffe"
    PATRYK_PIASNY = "patryk piasny"
    WESOLA_PANI = "wesola pani"
    LIDL = "lidl"
    BIEGUN_ZPM = "zpm biegun"
    BIEGUN_WEDLINY = "biegun wedliny"
    MCDONALDS = "mcdonalds"
    STOKROTKA = "stokrotka"
    CUKIERNIA = "cukiernia"
    ONE_MINUTE = "1-minute"
    TARTALETKA = "tartaletka"
    PHU_ANNA = "phu anna"
    MIRABE = "mirabe"
    TOOGOODTOGO = "toogoodtogo"
    TGTG = "tgtg"
    NATURA_ETC_SWARZEDZ = "natura etc swarzedz"
    MMT_SUPERMARKET_SWARZEDZ = "mmt supermarket oh24 swarzedz"
    KAUFLAND = "kaufland"
    PAKAMERA = "pakamera"
    INTERMARCHE = "intermarche"
    GRZECZKA = "grzeczka"
    CHATA_POLSKA = "chata polska"
    NETTO = "netto"
    KROMKA_SWARZEDZ = "kromka swarzedz"
    ZAHIR = "zahir"
    KEBAB = "kebab"
    MARKET_ZOSIA = "market zosia"
    GLOVO = "glovo"
    FABRYKA_LODOW = "fabryka lodow"
    DELIKATESY_CENTRUM = "delikatesy centrum"
    PIEKARNIA_NATURA = "piekarnia natura"
    ZM_BYSTRY_SWARZEDZ = "zm bystry swarzedz"
    EUROSPAR = "eurospar"
    ZAKLADY_MIESNE_LUKOW = "zaklady miesne lukow"
    DINO_ZALASEWO = "dino zalasewo"
    NIE_SPIMY_LEPIMY = "nie spimy lepimy"
    FOODSI = "www.foodsi.pl"
    TOMEK_BULECZKI = "twoje sniadanie kostrzyn"


class CategoryHouseholdAppliance(StrEnum):
    PEPCO = "pepco"
    ACTION_SA = "action s.a."
    MEDIAEXPERT = "mediaexpert"


class CategoryTransportation(StrEnum):
    UBER_COM = "uber.com"
    UBER = "uber"
    INTERCITY = "intercity.pl"
    JAKDOJADE = "jakdojade.pl"
    BOLT_EU = "bolt.eu"
    FREENOW = "freenow"
    KOLEO_PL = "koleo.pl"
    KOLEJE_WIELKOPOLSKIE = "koleje wielkopolskie"
    KOLEO_BILETY_KOLEJOWE = "koleo bilety kolejowe"
    KASA_BILETOWA_KW = "kasa biletowa kw"
    KOLEO_MAKES_TRAINS = "koleo makes trains gre"
    PRZEWOZY_REGIONALNE = "przewozy regionalne"
    ORLEN = "orlen stacja"
    MOBILET_PL = "www.mobilet.pl"
    AVISTA = "avista sp z o o"
    EC_MPAY_APP = "ec*mpay aplikacja"
    EC_ZASILANIE_KONTA = "ec*zasilenie konta"
    AUTOMAT_SPEC = "automat spec sp zoo"
    INTERCARS_SA = "inter cars sa"
    OSKP = "okregowa stacja kont"
    MYJNIA = "myjnia"
    PARKING = "parking"
    CENTRUM_NAPRAW_MECHANIK = "centrum napraw pa64638 poznan"
    SSPP_SPP_POZNAN = "sspp spp poznan"
    SPK_SWARZEDZ = "spk swarzedz"
    STACJA_PALIW = "stacja paliw"
    MOL = "mol sf743"


class CategoryHouse(StrEnum):
    LEROY_MERLIN = "leroy merlin"
    CASTORAMA = "castorama"
    SKLUM = "sklum"
    BOGART = "sp bogart living"


class CategoryHealth(StrEnum):
    APTEKA = "apteka"
    STOMATOLOG = "stomatolog"
    RENTGEN = "rentgen"
    SYNTAK_SPOLKA = "syntak spółka"
    TOALETA = "toaleta"
    PORADNIA_ENDORFINA = "poradnia endorfina swarzedz"
    DIAGNOSTYKA_SWARZEDZ = "diagnostyka s.a. swarzedz pol"
    DIAG_PL = "diag.pl"
    LUXMED = "lux med sp. z o.o."
    SWAMED = "swamed sp. z o.o."
    SWAMED_ZALASEWO = "swamed zalasewo"
    CENTRUM_MEDYCZNE = "centrum medyczne"
    MEDFEMINA = "medfemina"


class CategoryBeauty(StrEnum):
    ROSSMANN = "rossmann"
    DROGERI_NATURA = "drogeria natura"
    MADEINLAB = "www.madeinlab.pl"
    FRYZJER = "fryzjer"
    HEBE_PL = "www.hebe.pl"
    HEBE_SP_ZOO = "jmdif sp.z.o.o. hebe"
    CZTERY_SZPAKI = "4szpaki"
    EZEBRA = "www.ezebra.pl"
    FLOWERPERFUMES = "www.flowperfumes.com"
    SALON_URODY_MARIUSZ = "salon urody mariusz"
    JASKOLKA = "jaskolka.eco"
    NENESS = "neness.pl"


class CategorySelfProgress(StrEnum):
    JOANNA_PAWELCZYK_TERAPIA = "joanna pawełczyk-dudka terapia"
    HEALTY_OMNOMNOM = "healthyomnomnom.pl"
    MAMA_I_PRAWO = "mamaiprawo.pl"
    DIALOG_SZKOLA_PSYCHOTERAPII = "dialog szkola psychoterap"
    DECATHLON = "decathlon"


class CategoryFun(StrEnum):
    RESTAURACJA = "restauracja"
    EMPIK_COM = "empik.com"
    EMPIK_SA = "empik s.a."
    GOOGLE_PLAY = "google play apps"
    HBO_MAX = "hbo max"
    LEGIMI = "legimi s.a."
    TVN = "tvn s.a."
    LODY_BOSKO = "lody bosko"
    CACAO_REPUBLIKA = "cacao republica"
    ROZLEWNIA_CK_WINA = "rozlewnia ck wina"
    ZDOLNI = "zdolni spolka zoo"
    THE_TABLE = "the table sp. z o.o."
    BOARDGAMEARENA = "boardgamearena"
    CHMELI_SUNELI = "chemeli suneli"
    PYSZNE_PL = "pyszne.pl"
    LEGO = "lego"
    MUU_BURGER = "muuburger"
    KUPBILECIK = "www.kupbilecik.pl"
    PPH_ANDRZEJ_MACKO = "pph andrzej macko"
    KAHAWA = "kahawa kawa i ksiazka"
    KAHAWA_PL = "kahawa.pl"
    FAJRANT_POZNAN = "fajrant poznan"
    MUZEUM = "muzeum"
    STEAM_STORE = "www.store.steampowered.com"
    PANDORA = "pandora"
    OLIO_POZNAN = "olio poznan"
    KAWIARNIA_KOCIAK = "kawiarnia kociak"
    BEZA_KROWKA = "beza krowka"
    KROFEL_AND_GOFER = "krofel & gofer"
    ROMIK_ZHAMGARYAN_SWARZEDZ = "romik zhamgaryan swarzedz"
    SWIATKSIAZKI_PL = "www.swiatksiazki.pl"
    MEKSYK_SWARZEDZ = "meksyk swarzedz"
    BOOKING_COM = "booking.com"


class CategoryBills(StrEnum):
    INEA_SA = "inea sa"
    INEA_PL = "www.inea.pl"
    ENEA = "ebok.enea.pl"
    OPLATA_MIESIECZNA = "opłata miesięczna"
    OPL_MIES = "opł. mies."
    OPLATA_ZA = "opłata za"
    ORANGE_PL = "orange.pl"
    PREMIUM_MOBILE = "klient.premiummobile.pl"
    TYGRYS_NA_JEZYCACH = "tygrys na jezycach"


class CategoryOthers(StrEnum):
    BGK = "bgk"
    PRZELEW_BLIK = "przelew blik"
    BANK_MILLENNIUM = "bank millennium sa"


class CategoryClothes(StrEnum):
    CCC = "ccc"
    LPP_CROPP = "lpp cropp"
    LPP_MOHITO = "lpp mohito"
    LPP_RESERVED = "lpp reserved"
    WIZAKI = "wizaki"
    SALON_NIPPLEX = "salon nipplex"
    CIUSZKI = "ciuszki"
    CALZEDONIA = "calzedonia"
    RESERVED = "www.reserved.com"
    BIELIZNA = "bielizna"


class CategoryDog(StrEnum):
    MAXI_ZOO = "maxi zoo"
    GABINET_WETERYNARYJNY = "gabinet weterynaryjny"
    PRZYCHODNIA_WETERYNARYJNA = "przychodnia weterynaryj"


class CategoryKid(StrEnum):
    SMYK = "smyk spolka akcyjna"


signature = [
    "Numer rachunku/karty",
    "Data transakcji",
    "Data rozliczenia",
    "Rodzaj transakcji",
    "Na konto/Z konta",
    "Odbiorca/Zleceniodawca",
    "Opis",
    "Obciążenia",
    "Uznania",
    "Saldo",
    "Waluta",
]

"""Each entry: Category -> (EnumClass, priority)"""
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
