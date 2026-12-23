"""The version of the app: what the updater compares and the installer shows.

Raise VERSION for every release (MAJOR.MINOR.PATCH) and say in CHANGES what is
new. When both are merged into main and the checks on Windows pass, the release
is published (.github/workflows/windows.yml) and the installed copies offer it.
"""
VERSION = "1.0.2"

# A line each, for the people who use it: the app shows them with the update, and
# so does the public release page, which leaves the newspaper's name out.
CHANGES = (
    "설치 파일의 이름이 뉴스클리핑(NewsClipping)으로 바뀌었어요. 업데이트하는 방법은 그대로예요",
)
