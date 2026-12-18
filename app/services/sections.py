"""The thebell list sections a clipping run reads.

Kept out of crawler.py so pages can show them without importing Selenium.
"""

# Target sections: (display_label, section_code)
# URL pattern: /front/NewsList.asp?Code={code}
# Code mapping: 01xx=Deal, 02xx=Finance, 03xx=Invest, 04xx=Industry
# Deal, Finance (banks, 2nd-tier lenders, credit) and Invest are read whole.
# Industry is read section by section for UAMCO's portfolio industries —
# chips and displays (테크), shipbuilding equipment, auto parts and machinery
# (제조), batteries and solar (에너지), shipbuilding and aerospace (운송),
# cosmetics and food (리테일), pharma, construction and PF, and smaller
# companies — leaving out only 문화콘텐츠 (0409).
SECTION_CODES = [
    ("Deal",                "0100"),  # Deal 전체
    ("Finance",             "0200"),  # Finance 전체
    ("Invest",              "0300"),  # Invest 전체
    ("Industry - 테크",      "0401"),
    ("Industry - 제조",      "0402"),
    ("Industry - 에너지",    "0403"),
    ("Industry - 운송",      "0404"),
    ("Industry - 리테일",    "0405"),
    ("Industry - 헬스바이오",  "0406"),
    ("Industry - 건설부동산",  "0407"),
    ("Industry - 중소기업",    "0408"),
]
