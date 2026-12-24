"""The version of the app: what the updater compares and the installer shows.

Raise VERSION for every release (MAJOR.MINOR.PATCH) and say in CHANGES what is
new. When both are merged into main and the checks on Windows pass, the release
is published (.github/workflows/windows.yml) and the installed copies offer it.
"""
VERSION = "1.1.0"

# A line each, for the people who use it: the app shows them with the update, and
# so does the public release page, which leaves the newspaper's name out.
CHANGES = (
    "Clawd가 바탕화면에 나와요. 클리핑하는 동안 신문을 읽고 기사를 고르며 돌아다니다가, 다 되면 뿅 하고 사라져요",
    "마우스로 집어서 옮기고, 던지고, 열어 둔 창 위에 올려놓을 수 있어요. 오른쪽 클릭하면 간식·놀이·모자 메뉴가 나와요",
    "앱 안의 Clawd도 들고 옮길 수 있어요. 오른쪽 클릭하면 숨바꼭질, 가위바위보, 공 던지기가 든 상자가 열려요",
    "비밀 24개를 숨겨 뒀어요. 찾으면 Clawd의 수첩에 적히고 새 모자가 생겨요",
    "첫 화면의 하늘이 시간과 계절을 따라 바뀌어요",
    "조용히 일하고 싶을 때는 설정의 자동화 칸에서 바탕화면 Clawd를 끄거나 말수를 줄일 수 있어요",
)
