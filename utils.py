import html
from typing import Optional

# Codes ISO → noms français des pays où tournent la plupart des nœuds.
# Un code absent de la liste s'affiche tel quel, avec son drapeau.
PAYS = {
    "AE": "Émirats arabes unis", "AR": "Argentine", "AT": "Autriche", "AU": "Australie",
    "BE": "Belgique", "BG": "Bulgarie", "BR": "Brésil", "CA": "Canada", "CH": "Suisse",
    "CL": "Chili", "CN": "Chine", "CO": "Colombie", "CY": "Chypre", "CZ": "Tchéquie",
    "DE": "Allemagne", "DK": "Danemark", "EE": "Estonie", "ES": "Espagne", "FI": "Finlande",
    "FR": "France", "GB": "Royaume-Uni", "GE": "Géorgie", "GR": "Grèce", "HK": "Hong Kong",
    "HR": "Croatie", "HU": "Hongrie", "ID": "Indonésie", "IE": "Irlande", "IL": "Israël",
    "IN": "Inde", "IS": "Islande", "IT": "Italie", "JP": "Japon", "KR": "Corée du Sud",
    "KZ": "Kazakhstan", "LT": "Lituanie", "LU": "Luxembourg", "LV": "Lettonie",
    "MA": "Maroc", "MD": "Moldavie", "MX": "Mexique", "MY": "Malaisie", "NG": "Nigeria",
    "NL": "Pays-Bas", "NO": "Norvège", "NZ": "Nouvelle-Zélande", "PH": "Philippines",
    "PL": "Pologne", "PT": "Portugal", "RO": "Roumanie", "RS": "Serbie", "RU": "Russie",
    "SE": "Suède", "SG": "Singapour", "SI": "Slovénie", "SK": "Slovaquie", "TH": "Thaïlande",
    "TR": "Turquie", "TW": "Taïwan", "UA": "Ukraine", "US": "États-Unis", "VN": "Viêt Nam",
    "ZA": "Afrique du Sud",
}


class Utils:

    @staticmethod
    def humanFormat(num, round_to=2):
        """257330.5 → '257.33 K'."""
        if not num or num <= 0:
            return "0"

        # From https://stackoverflow.com/questions/579310/formatting-long-numbers-as-strings-in-python
        magnitude = 0
        while abs(num) >= 1000 and magnitude < 5:
            magnitude += 1
            num = round(num / 1000.0, round_to)
        return '{:.{}f} {}'.format(num, round_to, ['', 'K', 'M', 'G', 'T', 'P'][magnitude]).strip()

    @staticmethod
    def flag(code: Optional[str]) -> str:
        """Code pays ISO à 2 lettres ('CA') → drapeau ('🇨🇦') ; chaîne vide sinon."""
        if not code or len(code) != 2 or not code.isascii() or not code.isalpha():
            return ""
        return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in code.upper())

    @staticmethod
    def pays(valeur: Optional[str]) -> str:
        """Pays déclaré par le nœud → '🇩🇪 Allemagne' (HTML échappé). L'opérateur
        peut avoir écrit un code ISO ('DE') ou un nom libre ('Germany')."""
        v = str(valeur or "").strip()
        if not v:
            return ""
        if len(v) == 2 and v.isascii() and v.isalpha():
            code = v.upper()
            return f"{Utils.flag(code)} {PAYS.get(code, code)}"
        return html.escape(v[:40], quote=False)
