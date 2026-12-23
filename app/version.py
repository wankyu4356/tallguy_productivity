"""The version of the app: what the updater compares and the installer shows.

Raise VERSION for every release (MAJOR.MINOR.PATCH) and say in CHANGES what is
new. When both are pushed and the checks on Windows pass, the release is
published (.github/workflows/windows.yml) and the installed copies offer it.
"""
VERSION = "1.0.1"

# A line each, for the people who use it: the app shows them with the update.
CHANGES = (
    "앱에 들어 있는 오픈소스 프로그램과 글꼴의 라이선스를 설정 → 업데이트에서 볼 수 있어요",
)
