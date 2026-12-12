from typing import Optional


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
